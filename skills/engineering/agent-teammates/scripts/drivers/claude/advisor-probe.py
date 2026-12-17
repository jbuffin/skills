#!/usr/bin/env python3
"""usage: advisor-probe.py <team-dir> <model>   (see ../CONTRACT.md)
Prints `ADVISOR ON <model>`, `ADVISOR OFF <model>: <reason>` or `ADVISOR SAME-FAMILY <model>` and exits 0 on all three
(5 on bad arguments). SAME-FAMILY: <model> is in the same family as ADVISOR, so it has no advisor by design.
"""

import contextlib
import os
import re
import signal
import sys
import time

from claude_lib import (
    Team,
    advisor_same_family,
    bg_id,
    claude_env,
    column,
    exe,
    git_toplevel,
    list_agents,
    live_named,
    main,
    quiet,
    rows_of,
    run_claude,
    strip_ansi,
    transcript_of,
    usage,
)
from platform_paths import real

ARGS = 2
ATTEMPTS = 2
INTERRUPTED = 143
BG_WARNING = "warning: --bg manages the session id"
UNAVAILABLE = re.compile(r"Advisor unavailable \(|advisor_tool_result_error")
ERROR_CODE = re.compile(r'Advisor unavailable \(([A-Za-z0-9_]+)\)|"error_code": *"([A-Za-z0-9_]+)"')
SERVER_TOOL = re.compile(r'"type": *"server_tool_use"')
ADVISOR_NAME = re.compile(r'"name": *"advisor"')
ADVISOR_RESULT = re.compile(r'"type": *"advisor_tool_result"')
# Cheap, checkable causes of a silent OFF: (variable, why it matters).
HINTS = (
    ("CLAUDE_CODE_DISABLE_ADVISOR_TOOL", ""),
    ("DISABLE_TELEMETRY", " (the advisor needs feature-flag fetching)"),
    ("CLAUDE_CODE_USE_BEDROCK", " (the advisor needs the Anthropic API)"),
    ("CLAUDE_CODE_USE_VERTEX", " (the advisor needs the Anthropic API)"),
    ("ANTHROPIC_BASE_URL", " (the gateway must forward the advisor tool)"),
)


class Done(Exception):
    """The probe's verdict line, printed once cleanup has run."""


def seconds(value, default):
    try:
        return float(value)
    except ValueError:
        return default


class Probe:
    """One probe run. Team() creates teammates.tsv and reports/; cleanup removes them again if it made them."""

    def __init__(self, team_dir, model):
        self.had_reg = os.path.exists(os.path.join(team_dir, "teammates.tsv"))
        self.had_reports = os.path.isdir(os.path.join(team_dir, "reports"))
        self.team = Team(team_dir)
        self.model = model
        self.advisor = self.team.get("ADVISOR")
        self.name = "advisor-probe-" + re.sub(r"[^A-Za-z0-9._-]", "-", model)  # sonnet[1m] -> advisor-probe-sonnet-1m-
        self.mark = self.team.dir / f"{self.name}.marker"
        self.timeout = seconds(self.team.get("ADVISOR_PROBE_TIMEOUT"), 150)
        self.poll = seconds(self.team.get("ADVISOR_PROBE_POLL"), 2)
        self.session = ""

    def stop_session(self):
        if self.session:
            quiet([exe("claude"), "stop", self.session], env=claude_env(self.team))
        self.session = ""

    def cleanup(self):
        self.stop_session()
        self.mark.unlink(missing_ok=True)
        reg = self.team.reg
        if not self.had_reg and (not reg.exists() or reg.stat().st_size == 0):
            reg.unlink(missing_ok=True)
        if not self.had_reports:
            with contextlib.suppress(OSError):
                self.team.reports.rmdir()

    def hints(self):
        found = [f"{var} is set{why}" for var, why in HINTS if self.team.get(var)]
        if self.advisor == "fable":
            found.append("ADVISOR=fable may need the one-time usage-credits consent (/model fable)")
        return f" (check: {'; '.join(found)})" if found else ""

    def off(self, reason):
        raise Done(f"ADVISOR OFF {self.model}: {reason}{self.hints()}")

    def workdir(self):
        """A directory to start in: trusted, and not the engineer's own checkout."""
        repo = self.team.get("REPO")
        repo_top = real(repo) if repo else ""

        def usable(path):
            if not path or not os.path.isdir(path):
                return False
            return not repo_top or os.path.realpath(git_toplevel(path) or path) != repo_top

        listed = [column(f, 3) for f in rows_of(self.team.dir / "worktrees.tsv")]
        found = next((os.path.realpath(p) for p in listed if usable(p)), "")
        given = self.team.get("WORKTREES_DIR")
        if not found and usable(given):
            found = os.path.realpath(given)
        if not found:
            self.off(
                f"probe session couldn't start (no trusted directory outside {repo}: add a worktree to worktrees.tsv"
                " or set WORKTREES_DIR)"
            )
        return found

    def verdict(self, text):
        """ON, OFF <reason>, UNAVAILABLE <code> or None from a transcript so far."""
        if UNAVAILABLE.search(text):
            match = ERROR_CODE.search(text)
            code = (match.group(1) or match.group(2)) if match else ""
            return f"UNAVAILABLE {code or 'unknown error'}"
        lines = text.splitlines()
        called = any(SERVER_TOOL.search(ln) and ADVISOR_NAME.search(ln) for ln in lines)
        if "Advisor declined to advise" in text or (called and ADVISOR_RESULT.search(text)):
            return "ON"
        return None

    def attempt(self, workdir, prompt):
        """Starts one probe session and watches its transcript; stops the session before returning."""
        self.mark.unlink(missing_ok=True)
        adv = ["--advisor", self.advisor] if self.advisor != "none" else []
        args = ["--bg", "-n", self.name, "--model", self.model, *adv]
        args += ["--permission-mode", self.team.get("PERMISSION_MODE"), prompt]
        _, out = run_claude(self.team, args, cwd=workdir)
        clean = strip_ansi(out).rstrip("\n")
        self.session = bg_id(clean)
        if not self.session:
            first = next((ln for ln in clean.splitlines() if not ln.startswith(BG_WARNING)), "")
            return f"OFF probe session couldn't start ({first})"
        start = time.monotonic()
        result = None
        while result is None and time.monotonic() - start < self.timeout:
            path = transcript_of(self.team, self.session)
            if path and os.path.isfile(path):
                with open(path, encoding="utf-8", errors="replace") as transcript:
                    result = self.verdict(transcript.read())
            if result is None:
                time.sleep(self.poll)
        self.stop_session()
        return result

    def run(self):
        # same family has no advisor by design, which is not OFF, so this comes before every check that can print OFF
        if advisor_same_family(self.model, self.advisor):
            raise Done(f"ADVISOR SAME-FAMILY {self.model}")
        workdir = self.workdir()
        live = list_agents(self.team)
        if live is None:
            self.off("probe session couldn't start (claude agents --json failed)")
        if live_named(live, self.name):
            self.off(f"a live session is already named {self.name}; stop it with claude stop, then rerun")
        # The prompt avoids the strings matched in verdict, so it can't match itself.
        prompt = (
            "You are a probe. Consult your advisor exactly once, on this question: is 17 a prime number? Then write"
            f" the word done to {self.mark} and stop. Do nothing else."
        )
        for _ in range(ATTEMPTS):
            result = self.attempt(workdir, prompt)
            if result == "ON":
                raise Done(f"ADVISOR ON {self.model}")
            if result and result.startswith("OFF "):
                self.off(result[len("OFF ") :])
            if result:
                self.off(f"advisor unavailable ({result[len('UNAVAILABLE ') :]})")
        self.off("no advisor call seen")


def run(argv):
    if len(argv) != ARGS or not argv[0] or not argv[1] or not os.path.isdir(argv[0]):
        return usage(__doc__)
    probe = Probe(argv[0], argv[1])

    def interrupted(*_):
        probe.cleanup()
        sys.exit(INTERRUPTED)

    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGHUP", None)):
        if sig is not None:
            signal.signal(sig, interrupted)
    try:
        probe.run()
    except Done as done:
        probe.cleanup()
        print(done)
        return 0
    finally:
        probe.cleanup()
    return 0


if __name__ == "__main__":
    main(run)
