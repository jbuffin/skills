#!/usr/bin/env python3
"""usage: launch.py <team-dir> <name> <workdir> <model> <prompt-file> <read-only: 0|1>   (see ../CONTRACT.md)"""

import glob
import os
import re
import shlex
import shutil
import time
import uuid
from pathlib import Path

from copilot_lib import (
    SCRIPTS,
    Team,
    alive,
    main,
    prompt_for,
    python_command,
    session_files,
    start,
    state_get,
    state_path,
    usage,
)
from supervisor import NoBreakaway

ARGS = 6
BAD_CALL = 5
UNLINK_TRIES = 50
EFFORT = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")


def discard(state):
    for leftover in [state, *glob.glob(glob.escape(state) + ".*")]:
        # On Windows the turn's supervisor holds its log files until it exits, which is a moment after it writes .rc.
        for _ in range(UNLINK_TRIES - 1):
            try:
                os.unlink(leftover)
                break
            except PermissionError:
                time.sleep(0.1)
        else:
            os.unlink(leftover)


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    name, workdir, chosen, prompt_file = argv[1:5]
    read_only = argv[5] == "1"
    if not shutil.which("copilot"):
        print("copilot is not on PATH")
        return 1
    # shape only: a newline would add keys to the state file and a dash would read as a flag; Copilot checks the rest
    effort = os.environ.get("TEAMMATE_EFFORT", "")
    if effort and not EFFORT.fullmatch(effort):
        print(
            f"effort {shlex.quote(effort)} has the wrong shape: use letters, digits, . _ - only, not starting with -;"
            " 'copilot --help' lists the values; fix EFFORT_<ROLE> in team.env"
        )
        return BAD_CALL
    for path in session_files(team.dir):
        if state_get(path, "name") == name and alive(path):
            print(
                f"a copilot session is already running as {name} ({os.path.basename(path)});"
                " close it first or pick another name"
            )
            return BAD_CALL
    session_id = str(uuid.uuid4())
    state = state_path(team.dir, session_id)
    # TEAMMATE_EFFORT is the role's EFFORT_<ROLE> (empty: pass none); recorded so `send` reuses it on every resume.
    keys = (("name", name), ("workdir", os.path.realpath(workdir)), ("model", chosen), ("effort", effort))
    Path(state).write_text("".join(f"{k}={v}\n" for k, v in (*keys, ("ro", int(read_only)))), encoding="utf-8")
    # A read-only teammate can't write files; the driver writes its report from its final message.
    try:
        started = start(team, session_id, prompt_for(name, prompt_file, read_only))
    except NoBreakaway:
        discard(state)
        raise
    if not started:
        discard(state)
        return 1
    print(f"{session_id} -")
    watch = python_command([os.path.join(SCRIPTS, "teammate-tail.py"), str(team.dir), name])
    print(f"  watch: {watch}  |  output: {state}.out")
    return 0


if __name__ == "__main__":
    main(run)
