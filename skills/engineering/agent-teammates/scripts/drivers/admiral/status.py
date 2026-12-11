#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import calendar
import json
import os
import re
import time

from admiral_lib import Refusal, Team, column, crew_list, delegated, hop, main, usage

UNLISTED = 3
STATES = {"underway": "working", "needs_you": "blocked", "idle": "blocked", "anchored": "stopped"}
RFC3339 = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)")
HARNESS_COLUMN = 6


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


def held_by_harness(team, held):
    """The delegated ids grouped by their harness, column 6 of the registry; a bad one is left out."""
    groups = {}
    for i in held:
        raw = ""
        for fields in team.rows():
            if column(fields, 2) == i:
                raw = column(fields, HARNESS_COLUMN)
        try:
            th = team.select(raw or team.harness).th
        except Refusal:
            continue
        groups.setdefault(th, []).append(i)
    return groups


def run(argv):
    if len(argv) != 1:
        return usage(__doc__)
    team = Team(argv[0])
    ids = open_ids(team)
    listing = crew_list(team)
    if listing is None:
        return UNLISTED
    # the listing is passed on so `delegated` doesn't ask Admiral again
    held = [i for i in ids if delegated(team, i, listing)]
    try:
        rows = boat_rows(listing, [i for i in ids if i not in held])
    except Exception:
        return UNLISTED
    if rows:
        print("\n".join(rows))
    for th, wanted in held_by_harness(team, held).items():
        env = dict(os.environ, TEAMMATE_HARNESS=th)
        code, out = hop(team.select(th).own, "status", [team.dir], capture=True, env=env)
        if code != 0:
            return UNLISTED
        for line in out.rstrip("\n").split("\n"):
            if column(line.split(), 1) in wanted:
                print(line)
    return 0


if __name__ == "__main__":
    main(run)
