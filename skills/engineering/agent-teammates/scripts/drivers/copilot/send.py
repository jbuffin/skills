#!/usr/bin/env python3
"""usage: send.py <team-dir> <session-id> <message-file>   (see ../CONTRACT.md)"""

import os
import shutil
import time

from copilot_lib import Team, alive, main, prompt_for, start, state_get, state_path, usage

ARGS = 3
DEFAULT_WAIT = 60


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    session_id, message = argv[1], os.path.realpath(argv[2])
    state = state_path(team.dir, session_id)
    if not os.path.isfile(state):
        print(f"no copilot session state for {session_id} in {team.dir}")
        return 1
    if not shutil.which("copilot"):
        print("copilot is not on PATH")
        return 1
    # Give a turn that is just ending time to exit (COPILOT_SEND_WAIT seconds, default 60) before refusing.
    wait = os.environ.get("COPILOT_SEND_WAIT") or str(DEFAULT_WAIT)
    for _ in range(max(int(wait) if wait.isascii() and wait.isdigit() else DEFAULT_WAIT, 1) * 2):
        if not alive(state):
            break
        time.sleep(0.5)
    if alive(state):
        print(f"session {session_id} is still running its turn; wait for it to end before re-tasking")
        return 1
    prompt = prompt_for(state_get(state, "name"), message, state_get(state, "ro") != "0")
    return 0 if start(team, session_id, prompt, resume=True) else 1


if __name__ == "__main__":
    main(run)
