#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import glob
import os

from codex_lib import Session, Team, main, rollout_of, transcript_activity, turn_alive, usage


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    for path in sorted(glob.glob(os.path.join(glob.escape(str(team.dir)), "codex-*.state"))):
        session = Session.read(path)
        if session is None:
            continue
        thread = os.path.basename(path)[len("codex-") : -len(".state")]
        # A turn that has exited is `done`, however it ended: codex exits when its turn does. Only `stop` stops it.
        state = "stopped" if session.stopped else "working" if turn_alive(session) else "done"
        target = rollout_of(session) or session.events
        activity = transcript_activity(team.dir / f"codex-{thread}.activity", target) if target else None
        print(thread, "-", state, "-" if activity is None else activity)
    return 0


if __name__ == "__main__":
    main(run)
