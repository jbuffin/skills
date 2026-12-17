#!/usr/bin/env python3
"""usage: crew-access.py <run>"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

from host_os import utf8_stdio, which
from team_env import Team, column

OK = 0
ERROR = 1
FLAGGED = 4
USAGE = 5
ARGS = 2
REGISTRY_COLUMNS = 3
TIMEOUT = 60
WORD = re.compile(r"[a-z0-9-]+")
READING_ROLES = {"reviewer", "security-reviewer", "brief-checker", "triager", "fix-checker"}
READ_ONLY = {"readonly-sandbox", "readonly-tools"}
ACCESS = {
    "readonly-sandbox": ("Read-only", "OS sandbox"),
    "readonly-tools": ("Read-only", "tool list only"),
    "writer": ("Writes", "can edit files and run commands"),
    "unknown": ("Unknown", "Admiral can\u2019t tell from its flags"),
}


class CrewListError(Exception):
    pass


def safe(value):
    return value if isinstance(value, str) and WORD.fullmatch(value) else "?"


def open_teammates(team):
    """(name, harness) for each teammate whose last registry row isn't closed, in first-seen order."""
    last = {}
    for fields in team.rows():
        if len(fields) >= REGISTRY_COLUMNS:
            last[fields[0]] = fields
    return [(name, column(f, 6) or team.harness) for name, f in last.items() if f[2] != "closed"]


def ship_args(team):
    if team.ship and (os.environ.get("ADMIRAL_SHIP") or team.get("ADMIRAL_AUTOPILOT") != "1"):
        return ["--ship", team.ship]
    return []


def crew_list(team):
    binary = which("admiral")
    if not binary:
        raise CrewListError("admiral not found on PATH")
    try:
        done = subprocess.run(
            [binary, "crew", "list", "--json", *ship_args(team)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise CrewListError(f"admiral crew list did not run: {e}") from e
    if done.returncode != 0:
        raise CrewListError(f"admiral crew list exited {done.returncode}")
    try:
        boats = json.loads(done.stdout)
    except ValueError as e:
        raise CrewListError("admiral crew list did not print JSON") from e
    if not isinstance(boats, list):
        raise CrewListError("admiral crew list did not print a list")
    if not all(b is None or isinstance(b, dict) for b in boats):
        raise CrewListError("admiral crew list has an entry that is not an object")
    return [b for b in boats if b is not None]


def boat_of(boats, name):
    if safe(name) == "?":
        return None
    return next((b for b in boats if b.get("name") == name), None)


def report_ship(mates, boats):
    lines, flags, counts = [], [], {"read": 0, "unknown": 0}
    for name, registry_harness in mates:
        boat = boat_of(boats, name) or {}
        harness = boat.get("harness")
        harness = safe(registry_harness) if harness is None else safe(harness)
        raw_access = boat.get("access")
        access = raw_access if isinstance(raw_access, str) and raw_access in ACCESS else "unknown"
        raw_role = boat.get("role")
        role = "-" if raw_role is None else safe(raw_role)
        word, how = ACCESS[access]
        if access == "writer" and role in READING_ROLES:
            how = f"a {role} launched as a writer"
            flags.append(
                f"FLAG {safe(name)} role={role} access=writer  "
                f"Can write: launched without read-only flags, though its role is {role}."
            )
        lines.append(f"CREW {safe(name)} harness={harness} access={access} role={role}  {word} · {how}")
        counts["read"] += access in READ_ONLY
        counts["unknown"] += access == "unknown"
    n = len(mates)
    parts = [f"{n} crew {'boat' if n == 1 else 'boats'}", f"{counts['read']} read-only"]
    parts.append(f"{n - counts['read'] - counts['unknown']} can write")
    if counts["unknown"]:
        parts.append(f"{counts['unknown']} unknown")
    return lines + flags + ["SUMMARY " + " · ".join(parts)], bool(flags)


def main():
    utf8_stdio()
    if len(sys.argv) != ARGS:
        print(__doc__.strip(), file=sys.stderr)
        return USAGE
    run = Path(sys.argv[1])
    if not (run / "teammates.tsv").is_file():
        print(f"ERROR no teammates.tsv in {run}", file=sys.stderr)
        return USAGE
    team = Team(run, prepare=False)
    mates = open_teammates(team)
    if not team.ship:
        for name, harness in mates:
            print(f"CREW {safe(name)} harness={safe(harness)}")
        return OK
    try:
        boats = crew_list(team)
    except CrewListError as e:
        print(f"ERROR {e}")
        return ERROR
    lines, flagged = report_ship(mates, boats)
    print("\n".join(lines))
    return FLAGGED if flagged else OK


if __name__ == "__main__":
    sys.exit(main())
