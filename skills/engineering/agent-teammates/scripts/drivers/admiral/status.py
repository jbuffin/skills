#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import calendar
import json
import re
import time

from admiral_lib import Team, column, crew_list, main, usage

UNLISTED = 3
STATES = {"underway": "working", "needs_you": "blocked", "idle": "blocked", "anchored": "stopped"}
RFC3339 = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)")


def epoch(stamp):
    """An RFC 3339 time as epoch seconds, or "-". 3.9's fromisoformat takes neither Z nor Go's fractions."""
    found = RFC3339.fullmatch(stamp or "")
    if not found:
        return "-"
    base = calendar.timegm(time.strptime(found.group(1), "%Y-%m-%dT%H:%M:%S"))
    zone = found.group(2)
    offset = 0 if zone == "Z" else (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return str(base - offset)


def open_ids(team):
    """The ids of the registered teammates whose latest row isn't closed: boats the run didn't register are left out."""
    last = {}
    for fields in team.rows():
        if fields:
            last[fields[0]] = fields
    return sorted({column(f, 2) for f in last.values() if column(f, 3) != "closed"} - {""})


def boat_rows(listing, ids):
    boats = {b["name"]: b for b in json.loads(listing)}
    rows = []
    for i in ids:
        b = boats.get(i)
        state = STATES.get(b.get("state"), b.get("state") or "-") if b else "missing"
        rows.append(f"{i} - {state} {epoch(b.get('last_activity')) if b else '-'}")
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
        rows = boat_rows(listing, ids)
    except Exception:
        return UNLISTED
    if rows:
        print("\n".join(rows))
    return 0


if __name__ == "__main__":
    main(run)
