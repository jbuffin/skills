#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import os

from copilot_lib import (
    Team,
    alive,
    events_path,
    main,
    session_files,
    state_get,
    state_num,
    transcript_activity,
    usage,
)


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    for path in session_files(team.dir):
        session_id = os.path.basename(path)[len("copilot-") :]
        # A live process is working, whether or not its lock exists yet; an exited one is done, never stopped or failed.
        state = "working" if alive(path) else "done"
        if state_get(path, "stopped"):
            state = "stopped"
        activity = state_num(path, "started")
        events = events_path(session_id)
        if os.path.isfile(events):
            activity = transcript_activity(f"{path}.activity", events)
        # A resume's fresh start counts as activity until the new turn writes an event.
        resumed = state_num(path, "resumed")
        if resumed is not None and (activity is None or resumed > activity):
            activity = resumed
        print(f"{session_id} - {state} {'-' if activity is None else activity}")
    return 0


if __name__ == "__main__":
    main(run)
