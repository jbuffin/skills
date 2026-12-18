#!/usr/bin/env python3
"""usage: evidence.py <team-dir> <name> <label>                  run the proof command the coordinator declared
       evidence.py <team-dir> <name> <label> -- <command...>  run an extra command of your own
Proof commands are declared one per line as "<label> <command>" in <team-dir>/prompts/<name>.proof, written by
the coordinator; the declared form runs that command with `<shell> -c` in the current directory, where <shell> is the
first of zsh, bash and sh on PATH. On Windows, when `git` on PATH is Git for Windows' own (in its `cmd` or
`mingw64\\bin` folder), that install's bash or sh comes first.
Saves the output as <team-dir>/reports/<name>-evidence/<label>.log: a header
("$ <command>", dir, head SHA, uncommitted file count, start time), the output, and a last line "exit: <code>". The
log is written to a temp file and moved into place only once the command has finished, so a killed run leaves no log.
Prints the last 40 lines and exits with the command's code. verify-report.py checks these logs, not the report's prose.
Commands from every teammate on the team run one at a time: each takes <team-dir>/reports/run.lock first, so two
test suites or builds never share the machine's memory. The log header records how long it waited.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from team_env import Refusal, Team, find_program, main, rows_of, usage, valid_name

try:
    import fcntl
except ImportError:
    fcntl = None

ARGS = 3
EXTRA_AT = 4
SHOWN_LINES = 40
NOT_FOUND = 127
NOT_EXECUTABLE = 126
SIGNALED = 128
SHELLS = ("zsh", "bash", "sh")
# the folders of git.exe under a Git for Windows install root
GIT_DIRS = (("cmd",), ("mingw64", "bin"), ("clangarm64", "bin"), ("clang64", "bin"), ("mingw32", "bin"))
NO_SHELL = "no shell to run the proof: install Git for Windows with its cmd folder on PATH, or put a bash.exe on PATH"


def declared_command(proof, label):
    """The declared command for `label`: the first line whose first field is the label, minus that field."""
    try:
        lines = proof.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in lines:
        fields = line.split()
        if fields and fields[0] == label:
            return re.sub(r"^[^ ]+ +", "", line, count=1)
    return ""


def git_root(git):
    """The install root when `git` sits in Git's own layout under it, else None."""
    folder = Path(os.path.realpath(git)).parent
    for layout in GIT_DIRS:
        if tuple(part.lower() for part in folder.parts[-len(layout) :]) == layout:
            root = folder.parents[len(layout) - 1]
            # any user can create folders in a drive root
            return root if root != root.parent else None
    return None


def windows_shell():
    """Git's own bash or sh, else one on PATH, else ""."""
    path = os.environ.get("PATH", "")
    git = find_program("git", path, ".exe")
    # a shim's parents can be folders any user can write, so only Git's own layout names a root
    if git and (root := git_root(git)):
        for relative in ("bin/bash.exe", "usr/bin/sh.exe"):
            if (root / relative).is_file():
                return str(root / relative)
    # never Windows' own search, which tries the current directory first
    return next((found for name in SHELLS if (found := find_program(name, path, ".exe"))), "")


def shell():
    if sys.platform == "win32":
        return windows_shell()
    return next((found for name in SHELLS if (found := shutil.which(name))), "/bin/sh")


def lock(handle):
    """Take the team-wide lock on the open file `handle`, saying so when another teammate's command holds it."""
    if fcntl is None:
        return
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"waiting for another teammate's command to finish (lock {handle.name})", flush=True)
        fcntl.flock(handle, fcntl.LOCK_EX)


def bad_call(argv):
    if len(argv) < ARGS or not all(argv[:ARGS]):
        return True
    if any(argv[ARGS:]):
        return argv[ARGS] != "--" or len(argv) <= EXTRA_AT or not argv[EXTRA_AT]
    return False


def git(*args):
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout
    except OSError:
        return ""


def command_of(proof, label, argv):
    """(argv to run, the command as the log shows it) for the declared form or the `--` form."""
    if len(argv) > ARGS and argv[ARGS]:
        command = argv[EXTRA_AT:]
        if proof.is_file() and any(f and f[0] == label for f in rows_of(proof)):
            raise Refusal(f"label {label} is a declared proof; run it without -- so the declared command runs")
        return command, shlex.join(command)
    shown = declared_command(proof, label)
    if not shown:
        raise Refusal(f"no proof '{label}' declared in {proof}")
    return [shell(), "-c", shown], shown


def execute(command, out):
    if not command[0]:
        out.write(f"{NO_SHELL}\n")
        return NOT_FOUND
    out.flush()
    try:
        rc = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, check=False).returncode
    except FileNotFoundError:
        out.write(f"command not found: {command[0]}\n")
        rc = NOT_FOUND
    except PermissionError:
        out.write(f"permission denied: {command[0]}\n")
        rc = NOT_EXECUTABLE
    return SIGNALED - rc if rc < 0 else rc


def run(argv):
    if bad_call(argv):
        return usage(__doc__)
    team = Team(argv[0])
    name, label = argv[1], argv[2]
    valid_name(name)
    valid_name(label)
    command, shown = command_of(team.dir / "prompts" / f"{name}.proof", label, argv)
    evidence = team.dir / "reports" / f"{name}-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    log = evidence / f"{label}.log"
    partial = Path(f"{log}.partial")
    lock_path = team.dir / "reports" / "run.lock"
    started = time.monotonic()
    try:
        held = open(lock_path, "a")  # noqa: SIM115
    except OSError:
        raise Refusal(f"can't create {lock_path}") from None
    with held:
        lock(held)
        with open(partial, "w", encoding="utf-8") as out:
            out.write(f"$ {shown}\n")
            out.write(f"dir: {os.getcwd()}\n")
            out.write(f"head: {git('rev-parse', 'HEAD').strip()}\n")
            out.write(f"dirty: {len(git('status', '--porcelain').splitlines())}\n")
            out.write(f"start: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}\n")
            out.write(f"waited: {int(time.monotonic() - started)}s\n")
            out.write("---\n")
            rc = execute(command, out)
            out.write(f"exit: {rc}\n")
        os.replace(partial, log)
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    sys.stdout.write("".join(line + "\n" for line in lines[-SHOWN_LINES:]))
    return rc


if __name__ == "__main__":
    main(run)
