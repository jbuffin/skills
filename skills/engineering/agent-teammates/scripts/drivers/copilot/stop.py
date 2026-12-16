#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

import signal
import time

from copilot_lib import Team, alive, job_of, main, signal_group, state_num, state_path, state_put, usage
from supervisor import WINDOWS
from supervisor import stop as stop_job

ARGS = 2
POLLS = 10


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    state = state_path(team.dir, argv[1])
    if not alive(state):
        return 1
    if WINDOWS:
        stop_job(job_of(state))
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
