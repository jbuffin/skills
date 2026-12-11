#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

from codex_lib import Session, Team, kill_group, main, usage

ARGS = 2


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    session = Session.load(team, argv[1])
    # Only the recorded process group, and only while its leader still is this session's codex; the rollout stays.
    if session is None or not kill_group(session):
        return 1
    session.stopped = True
    session.save(team)
    return 0


if __name__ == "__main__":
    main(run)
