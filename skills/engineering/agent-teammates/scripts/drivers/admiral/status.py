#!/usr/bin/env python3
"""usage: status.py <team-dir>   (see ../CONTRACT.md)"""

import calendar
import json
import re
import time
from pathlib import Path

from admiral_lib import Team, column, crew_list, main, read_tasking, replace_file, usage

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


def closing_text(harness, entry):
    """The text of a transcript line that closes a turn, else None."""
    kind, body = entry.get("type"), entry.get("payload" if harness == "codex" else "data")
    if not isinstance(body, dict):
        return None
    if harness == "codex":
        return body.get("last_agent_message") if kind == "event_msg" and body.get("type") == "task_complete" else None
    if kind != "assistant.message" or body.get("toolRequests") or body.get("agentId"):
        return None
    return body.get("content")


def final_message(harness, transcript, since):
    """The last closing message written at or after `since`, else ""."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return ""
    message = ""
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        text = closing_text(harness, entry) if isinstance(entry, dict) else None
        stamp = epoch(str(entry.get("timestamp"))) if text else "-"
        if isinstance(text, str) and stamp != "-" and int(stamp) >= since:
            message = text
    return message


def save_report(team, name, boat):
    """A read-only Codex or Copilot boat can't write, so its finished turn's last message becomes its report."""
    tasking = read_tasking(team, name)
    if not tasking:
        return
    harness, since = tasking
    # an idle Codex boat can read as underway again; a Copilot message doesn't say its turn is over, so that one waits
    if harness != "codex" and boat.get("state") != "idle":
        return
    reports = team.dir / "reports"
    marker = reports / f"{name}.done"
    if marker.is_file() and marker.stat().st_mtime >= since:
        return
    message = final_message(harness, str(boat.get("transcript") or ""), since)
    if message:
        reports.mkdir(exist_ok=True)
        replace_file(reports / f"{name}.md", message.rstrip("\n") + "\n")
        replace_file(marker, "")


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
        rows = boat_rows(team, listing, ids)
    except Exception:
        return UNLISTED
    if rows:
        print("\n".join(rows))
    return 0


if __name__ == "__main__":
    main(run)
