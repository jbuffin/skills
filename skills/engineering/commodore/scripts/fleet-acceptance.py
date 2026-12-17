#!/usr/bin/env python3
"""usage: fleet-acceptance.py <harness>"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from host_os import utf8_stdio, which

ACCEPTED = 0
NOT_ACCEPTED = 1
UNKNOWN = 2
USAGE = 5
# Admiral's platform names; it keeps risk lists for these two only.
PLATFORMS = {"darwin": "darwin", "win32": "windows"}
TIMEOUT = 60
RISK_ID = re.compile(r"[a-z0-9-]+")


def admiral(*args):
    """The stdout of one `admiral` call, or None when it can't be run or fails."""
    binary = which("admiral")
    if not binary:
        return None
    try:
        done = subprocess.run(
            [binary, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        sys.stderr.write(done.stderr)
        return None
    return done.stdout


def fleet_key(ship):
    crew = Path(os.environ.get("ADMIRAL_CREW_DIR", ""))
    if crew.match("fleets/*/crew"):
        return crew.parent.name
    columns = None
    for line in (admiral("ships") or "").splitlines():
        # Split on tabs: crew rows leave SESSION and FLEET empty.
        cells = line.split("\t")
        if columns is None:
            if "SESSION" in cells and "FLEET" in cells:
                columns = cells.index("SESSION"), cells.index("FLEET")
        elif len(cells) > max(columns) and cells[columns[0]] == ship:
            return cells[columns[1]]
    return None


def verdict(harness):
    """The line to print and the exit code."""
    ship = os.environ.get("ADMIRAL_SHIP")
    if not ship:
        return "not in a ship", UNKNOWN
    platform = PLATFORMS.get(sys.platform)
    if not platform:
        return f"no list: Admiral keeps none for {sys.platform}", UNKNOWN
    fleet = fleet_key(ship)
    if not fleet:
        return "not accepted: can't tell which fleet this ship is in", NOT_ACCEPTED
    return recorded(harness, platform, fleet)


def named(ids):
    """The ids as one list; one that could forge output makes the record unreadable."""
    if not all(RISK_ID.fullmatch(i) for i in ids):
        raise ValueError("risk id")
    return ", ".join(ids)


def recorded(harness, platform, fleet):
    """The verdict from the fleet's own record; an unreadable one is not accepted."""
    try:
        entries = json.loads(admiral("risks", "--fleet", fleet, "--json") or "")["entries"]
        wanted = (fleet, harness, platform)
        entry = next((e for e in entries if (e["fleet"], e["harness"], e["platform"]) == wanted), None)
        if entry is None:
            return f"no list: none for {harness} on {platform}", UNKNOWN
        if entry.get("counts") is True:
            return "accepted: " + named([r["id"] for r in entry["risks"]]), ACCEPTED
        return "not accepted: " + named(entry["new"]), NOT_ACCEPTED
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"not accepted: `admiral risks` gave no readable record for fleet {fleet}", NOT_ACCEPTED


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return USAGE
    line, code = verdict(argv[0])
    print(line)
    return code


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main(sys.argv[1:]))
