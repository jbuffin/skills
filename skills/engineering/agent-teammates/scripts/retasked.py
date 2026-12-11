#!/usr/bin/env python3
"""usage: retasked.py <team-dir> <name>
Call right after sending a live teammate new work (SendMessage to its session name). Resets its watchdog clock so
the previous .done marker stops counting as reported.
"""

from team_env import Team, main, usage

ARGS = 2


def run(argv):
    if len(argv) < ARGS or not all(argv[:ARGS]):
        return usage(__doc__)
    team = Team(argv[0])
    team.retasked(team.open(argv[1]))
    return 0


if __name__ == "__main__":
    main(run)
