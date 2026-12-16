#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

import os
import re
import signal
import time

from copilot_lib import Team, alive, job_of, main, signal_group, state_num, state_path, state_put, supervisor, usage

ARGS = 2
POLLS = 10
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    state = state_path(team.dir, argv[1])
    # the job's name comes from the id alone, so only this team's own session may name one
    if supervisor.WINDOWS and not (SESSION_ID.fullmatch(argv[1]) and os.path.isfile(state)):
        print(f"no copilot session {argv[1]!r} in {team.dir}")
        return 1
    if not alive(state):
        return 1
    if supervisor.WINDOWS:
        if not supervisor.stop(job_of(state)):
            print(f"couldn't stop the turn of session {argv[1]}")
            return 1
        state_put(state, "stopped", 1)
        return 0
    pgid = state_num(state, "pgid")
    state_put(state, "stopped", 1)
    signal_group(pgid, signal.SIGTERM)
    for _ in range(POLLS):
        if not alive(state):
            break
        time.sleep(0.3)
    if alive(state):
        signal_group(pgid, signal.SIGKILL)
    return 0


if __name__ == "__main__":
    main(run)
