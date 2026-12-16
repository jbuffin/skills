#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import json

from admiral_lib import Team, column, crew_list, epoch, main, usage
from boat_report import save_report

UNLISTED = 3
STATES = {"underway": "working", "needs_you": "blocked", "idle": "blocked", "anchored": "stopped"}


def open_ids(team):
    """The ids of the registered teammates whose latest row isn't closed: boats the run didn't register are left out."""
    last = {}
    for fields in team.rows():
        if fields:
            last[fields[0]] = fields
    return sorted({column(f, 2) for f in last.values() if column(f, 3) != "closed"} - {""})


def boat_rows(team, listing, ids):
    boats = {b["name"]: b for b in json.loads(listing)}
    rows = []
    for i in ids:
        b = boats.get(i)
        if b:
            save_report(team, i, b)
        state = STATES.get(b.get("state"), b.get("state") or "-") if b else "missing"
        active = epoch(b.get("last_activity")) if b else None
        rows.append(f"{i} - {state} {'-' if active is None else int(active)}")
    return rows


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    ids = open_ids(team)
    listing = crew_list(team)
    if listing is None:
        return UNLISTED
    try:
        rows = boat_rows(team, listing, ids)
    except Exception:
        return UNLISTED
    if rows:
        print("\n".join(rows))
    return 0


if __name__ == "__main__":
    main(run)
