#!/usr/bin/env python3
"""usage: available.py <team-dir>   (see ../CONTRACT.md)"""

import json
import os
import subprocess

from admiral_lib import Team, autopilot_refusal, exe, main, on_path, usage

FLEET_COLUMNS = 3


def codex_dock(ship):
    """A line when the ship's fleet has no codex dock, None when it has one; a WARN line when that can't be told."""
    try:
        ships = subprocess.run([exe("admiral"), "ships"], capture_output=True, text=True, check=True).stdout
        # tab-separated NAME SESSION FLEET ...; the ship is matched by its name or its session name
        fleet = next(
            (
                c[2]
                for c in (row.split("\t") for row in ships.splitlines())
                if len(c) >= FLEET_COLUMNS and ship in (c[0], c[1])
            ),
            None,
        )
        with open(os.path.join(os.path.expanduser("~"), ".admiral", "config.json")) as config:
            fleets = json.load(config)["fleets"]
        if fleet is None:
            raise ValueError("no fleet")
        has_dock = "codex" in fleets[fleet]
    except Exception:
        return 0, f"WARN  can't confirm a codex dock for ship {ship}"
    if has_dock:
        return 0, None
    return 1, f"fleet {fleet} of ship {ship} has no codex dock (fleets.{fleet}.codex in ~/.admiral/config.json)"


def run(argv):
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        return usage(__doc__)
    team = Team(argv[0])
    refusal = autopilot_refusal(team)
    if refusal:
        print(refusal)
        return 1
    if not on_path():
        print("admiral is not on PATH")
        return 1
    # a copilot dock has no key to check, and an unreadable fleet is only a WARN: the launch would fail loudly
    if team.driver.th == "codex":
        code, message = codex_dock(team.ship)
        if message:
            print(message)
        return code
    if team.driver.th == "copilot":
        print(f"WARN  can't confirm a copilot dock for ship {team.ship}")
    return 0


if __name__ == "__main__":
    main(run)
