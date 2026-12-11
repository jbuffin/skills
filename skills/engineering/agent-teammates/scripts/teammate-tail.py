#!/usr/bin/env python3
"""usage: teammate-tail.py <team-dir> <name|id> [n]
Plain-text view of a teammate's last n (default 8) tool calls and its latest message, read from the session
transcript. Use it instead of the harness's own log view, whose output is raw terminal frames.
"""

import drv
from team_env import Team, main, usage

ARGS = 2
MAX_ARGS = 3


def run(argv):
    count = argv[2] if len(argv) > ARGS and argv[2] else "8"
    if not ARGS <= len(argv) <= MAX_ARGS or not all(argv[:ARGS]) or not (count.isascii() and count.isdigit()):
        return usage(__doc__)
    who = argv[1]
    team = Team(argv[0])
    session_id = team.field(who, 2) or who
    h, _, driver = team.reg_harness(who)
    if driver is None:
        print(f"bad harness '{h}' for {who} in the registry {team.reg}")
        return 5
    rc, _ = team.drv(driver, "tail", team.dir, who, session_id, count)
    return 5 if rc == drv.MISSING else rc


if __name__ == "__main__":
    main(run)
