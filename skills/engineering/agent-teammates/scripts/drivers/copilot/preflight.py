#!/usr/bin/env python3
"""usage: preflight.py <run-dir>   (see ../CONTRACT.md)"""

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from copilot_lib import (
    MISSING,
    SCRIPTS,
    TOKEN_ITEM,
    TOKEN_VAR,
    Team,
    copilot_env,
    exit_code,
    extra_dirs,
    flags,
    setting,
    shell_command,
    supervisor,
    token_state,
    with_token,
)

ARGS = 2
TURN_SECONDS = 120


def turn(team, argv, cwd, files, token):
    """One headless turn: "ok", "timeout" or its exit code; its own process group, so a timeout kills the children."""
    out, err = files
    with open(out, "wb") as stdout, open(err, "wb") as stderr:
        try:
            # no workdir guard: "." may be the profile copilot is installed under, and no teammate has written yet
            proc = subprocess.Popen(
                with_token(supervisor.command(["copilot", *argv]), token),
                cwd=cwd,
                env=copilot_env(team),
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                start_new_session=True,
            )
        except OSError as problem:
            stderr.write(f"{problem}\n".encode())
            return 127
        deadline = time.monotonic() + TURN_SECONDS
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if proc.poll() is None:
            if supervisor.WINDOWS:
                # no process groups there, and copilot may be a child of secret-run.py
                # resolved over PATH alone: Windows' own search would try the current directory first
                taskkill = supervisor.find_program("taskkill", os.environ.get("PATH", ""), ".exe")
                if taskkill:
                    subprocess.run([taskkill, "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
                else:
                    proc.kill()
            else:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return "timeout"
    return exit_code(proc.returncode) or "ok"


def last_lines(path):
    """The file's last two lines that aren't blank; none when it can't be read."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.split("\n") if line.strip()][-2:]


class Preflight:
    def __init__(self, run_dir):
        self.run_dir = run_dir
        self.team = Team(run_dir, prepare=False)
        self.failed = False
        self.token = ""

    def line(self, kind, text):
        self.failed = self.failed or kind == "FAIL"
        print(f"{kind.ljust(5)} {text}")

    def verdict(self, what, result, err):
        """Says why a turn didn't end ok; True when it did."""
        hint = ""
        if self.token == MISSING:
            hint = (
                "; this session can't reach Credential Manager: store a token with secret-store as"
                f" {TOKEN_ITEM}, or set {TOKEN_VAR}"
            )
        if result == "timeout":
            self.line("FAIL", f"copilot {what} turn didn't finish within {TURN_SECONDS} s{hint}")
        elif result != "ok":
            first = Path(err).read_text(encoding="utf-8", errors="replace").split("\n")[0]
            if hint:
                first = first.rstrip().removesuffix(".")
            self.line("FAIL", f"copilot {what} turn exited {result}: {first}{hint}")
        return result == "ok"

    def read_only_turn(self, model, files):
        """Too many MCP tool definitions overflow the context, and `copilot -p` then exits 0 with no output."""
        argv = [*flags("1", str(uuid.uuid4()), model), "-p", "Reply with the single word OK."]
        if not self.verdict("headless", turn(self.team, argv, ".", files, self.token), files[1]):
            return
        if os.path.getsize(files[0]):
            self.line("OK", "copilot headless turn returned output")
        else:
            self.line(
                "FAIL",
                "copilot headless turn printed nothing: the tool definitions probably overflow the context;"
                " trim your MCP servers",
            )

    def writer_turn(self, model, files):
        # Copilot refuses a command touching a path outside the cwd and the added dirs, even with --allow-all-tools
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                ["git", "-C", work, "init", "-q"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
            )
            os.makedirs(os.path.join(tmp, "prompts"))
            Path(tmp, "prompts", "pf.proof").write_text("clean true\n", encoding="utf-8")
            dirs = [tmp, *extra_dirs(os.path.join(self.run_dir, "team.env"))]
            argv = flags("0", str(uuid.uuid4()), model, "", dirs)
            # not "python3": on Windows that name is the Microsoft Store stub
            command = shell_command([sys.executable, os.path.join(SCRIPTS, "evidence.py"), tmp, "pf", "clean"])
            prompt = f"Run exactly this command and then reply with the single word DONE: {command}"
            if not self.verdict("writer", turn(self.team, [*argv, "-p", prompt], work, files, self.token), files[1]):
                return
            log = last_lines(os.path.join(tmp, "reports", "pf-evidence", "clean.log"))
            if log[-1:] == ["exit: 0"]:
                self.line("OK", "copilot writer turn ran evidence.py from the scripts dir")
            elif log:
                self.line("FAIL", f"copilot writer turn ran evidence.py, but its proof failed: {' | '.join(log)}")
            else:
                said = (last_lines(files[0]) or last_lines(files[1]) or ["nothing"])[-1]
                self.line(
                    "FAIL",
                    f"copilot writer turn left no proof log from evidence.py; copilot said: {said[:200]}"
                    " (one possible cause: Copilot's path guard refused the script, a dir missing from --add-dir)",
                )

    def run(self):
        if not shutil.which("copilot"):
            self.line("FAIL", "copilot not on PATH")
            return 1
        self.line("OK", "copilot found")
        self.token = token_state(self.team)
        reviewer, implementer, model = (setting(self.team, k) for k in ("MODEL_REVIEWER", "MODEL_IMPLEMENTER", "MODEL"))
        chosen = reviewer or implementer or model or "-"
        with tempfile.TemporaryDirectory() as scratch:
            files = (os.path.join(scratch, "out"), os.path.join(scratch, "err"))
            self.read_only_turn(chosen, files)
            if not self.failed:
                self.writer_turn(implementer or chosen, files)
        return 1 if self.failed else 0


def main():
    if len(sys.argv) != ARGS or not os.path.isfile(os.path.join(sys.argv[1], "team.env")):
        print(__doc__)
        return 5
    return Preflight(sys.argv[1]).run()


if __name__ == "__main__":
    sys.exit(main())
