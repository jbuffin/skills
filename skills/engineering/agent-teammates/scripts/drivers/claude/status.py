#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import json
import os

from claude_lib import Team, column, list_agents, main, transcript_of, usage

UNLISTED = 3


def listed(team, *extra):
    """The sessions `claude agents --json` lists, or None when it fails or isn't a list."""
    listing = list_agents(team, *extra)
    try:
        sessions = json.loads(listing) if listing is not None else None
    except ValueError:
        return None
    return sessions if isinstance(sessions, list) else None


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    sessions, live = listed(team, "--all"), listed(team)
    # without both listings a retired session can't be told from a live one
    if sessions is None or live is None:
        return UNLISTED
    running = {str(r.get("id") or "") for r in live if isinstance(r, dict)}
    registered = {column(f, 2) for f in team.rows()}
    for row in sessions:
        session_id = str(row.get("id") or "") if isinstance(row, dict) else ""
        if not session_id:
            continue
        transcript = transcript_of(team, session_id) if session_id in registered else ""
        activity = str(int(os.path.getmtime(transcript))) if transcript else "-"
        state = row.get("state") or "-"
        # the plain listing holds only active sessions; one finished (`done`) and gone from it was retired
        if session_id not in running and state == "done":
            state = "retired"
        print(session_id, row.get("status") or "-", state, activity)
    return 0


if __name__ == "__main__":
    main(run)
