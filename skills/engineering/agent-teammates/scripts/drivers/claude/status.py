#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import json
import os
import sys

from claude_lib import Team, column, list_agents, transcript_of

UNLISTED = 3

if len(sys.argv) != 2:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
team = Team(sys.argv[1])
listing = list_agents("--all")
try:
    sessions = json.loads(listing) if listing is not None else None
except ValueError:
    sessions = None
if not isinstance(sessions, list):
    sys.exit(UNLISTED)
registered = {column(f, 2) for f in team.rows()}
for row in sessions:
    session_id = str(row.get("id") or "") if isinstance(row, dict) else ""
    if not session_id:
        continue
    transcript = transcript_of(team, session_id) if session_id in registered else ""
    activity = str(int(os.path.getmtime(transcript))) if transcript else "-"
    print(session_id, row.get("status") or "-", row.get("state") or "-", activity)
