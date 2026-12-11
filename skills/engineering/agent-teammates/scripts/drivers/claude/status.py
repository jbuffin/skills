#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import json
import os

from claude_lib import Team, column, list_agents, main, transcript_of, usage

UNLISTED = 3


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    listing = list_agents(team, "--all")
    try:
        sessions = json.loads(listing) if listing is not None else None
    except ValueError:
        sessions = None
    if not isinstance(sessions, list):
        return UNLISTED
    registered = {column(f, 2) for f in team.rows()}
    for row in sessions:
        session_id = str(row.get("id") or "") if isinstance(row, dict) else ""
        if not session_id:
            continue
        transcript = transcript_of(team, session_id) if session_id in registered else ""
        activity = str(int(os.path.getmtime(transcript))) if transcript else "-"
        print(session_id, row.get("status") or "-", row.get("state") or "-", activity)
    return 0


if __name__ == "__main__":
    main(run)
