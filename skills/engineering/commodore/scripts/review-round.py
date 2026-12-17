#!/usr/bin/env python3
"""usage: review-round.py <run> <unit>
Starts <unit>'s next review round and prints its number and rules. Run it before launching a round's reviewers.
Round 1 is the full review: the reviewer and the security reviewer on the unit's diff. Round 2 is the last and is a
fix check: one fix checker on the fix range, where only a HIGH the fixes introduced blocks. A third round is refused
(exit 1): what's left goes to a human.
Rounds are counted in <run>/rounds.tsv, one `<unit> <round>` line per round started.
"""

import os
import re
import sys
from pathlib import Path

from host_os import utf8_stdio

USAGE = 5
CAP = 2
MIN_ARGS = 2
UNIT = re.compile(r"[A-Za-z0-9._-]+")


def started(path, unit):
    """The highest round recorded for `unit` in rounds.tsv, or 0."""
    top = 0
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= MIN_ARGS and fields[0] == unit and fields[1].isdecimal():
            top = max(top, int(fields[1]))
    return top


def run(argv):
    if len(argv) < MIN_ARGS or not argv[0] or not argv[1] or not Path(argv[0], "team.env").is_file():
        print(__doc__.strip())
        return USAGE
    run_dir, unit = Path(os.path.realpath(argv[0])), argv[1]
    if not UNIT.fullmatch(unit):
        print(f"invalid unit name '{unit}'")
        return USAGE
    rounds = run_dir / "rounds.tsv"
    n = started(rounds, unit)
    if n >= CAP:
        print(
            f"CAP {unit}: {CAP} review rounds done; launch no more reviewers. Hand what's left to a human "
            "(the round-cap PR comment, none for seen-in-passing notes alone)"
        )
        return 1
    n += 1
    with open(rounds, "a", encoding="utf-8", newline="\n") as out:
        out.write(f"{unit} {n}\n")
    if n == 1:
        print(
            f"round 1 of {CAP} for {unit}: full review. Launch {unit}-reviewer-1, and {unit}-security-reviewer-1 "
            "when the run has a security reviewer, on the unit's diff"
        )
    else:
        print(
            f"round {n} of {CAP} for {unit}, the last, a fix check: launch {unit}-fix-checker alone, on the fix range. "
            "Record fix-job items not fixed or partly fixed, and everything the fixes introduced, HIGH first, as "
            "status=human; only a HIGH the fixes introduced is new blocking work. Record seen-in-passing notes as "
            "status=open. Don't re-task anyone for a fix-check result"
        )
    return 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
