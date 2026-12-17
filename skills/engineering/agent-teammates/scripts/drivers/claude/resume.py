#!/usr/bin/env python3
"""usage: resume.py <team-dir> <session-id> <workdir> <message-file>   (see ../CONTRACT.md)"""

import os
import shutil

from claude_lib import (
    TOKEN,
    Team,
    credential,
    load_json,
    main,
    run_claude,
    session_flags,
    state_path,
    strip_ansi,
    usage,
)

ARGS = 4
SHOWN = 5


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team, session_id, workdir, message = Team(argv[0]), argv[1], argv[2], os.path.abspath(argv[3])
    state = load_json(state_path(team, session_id))
    if not isinstance(state, dict):
        print(f"no launch state for session {session_id}; nothing to resume it with")
        return 1
    if not shutil.which("claude"):
        print("claude is not on PATH")
        return 1
    flags = session_flags(
        team, workdir, state.get("model") or "", state.get("advisor") or "", bool(state.get("read_only"))
    )
    prompt = f"Read {message} and do exactly what it says."
    token = credential(team) == TOKEN
    rc, out = run_claude(team, ["--bg", "--resume", session_id, *flags, prompt], cwd=workdir, token=token)
    if rc != 0:
        print("\n".join(strip_ansi(out).rstrip("\n").splitlines()[:SHOWN]))
        print(f"claude --bg --resume {session_id} failed with exit {rc}")
        return rc
    return 0


if __name__ == "__main__":
    main(run)
