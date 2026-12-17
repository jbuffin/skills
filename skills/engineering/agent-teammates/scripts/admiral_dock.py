"""A harness's environment in a ship's dock: `fleets.<fleet>.<harness>.env` in Admiral's config."""

import json
import os
import subprocess

from platform_paths import exe

FLEET_COLUMNS = 3


def ship_fleet(ship):
    """The fleet of `ship`, by its name or its session name in `admiral ships`; None when it can't be read."""
    try:
        ships = subprocess.run(
            [exe("admiral"), "ships"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return None
    # tab-separated NAME SESSION FLEET ...
    for row in ships.splitlines():
        cols = row.split("\t")
        if len(cols) >= FLEET_COLUMNS and ship in (cols[0], cols[1]):
            return cols[2]
    return None


def dock_env(ship, harness, key):
    """(value, fleet) of `key` in the dock's env for `harness`; (None, fleet or None) when it has none."""
    if not ship:
        return None, None
    fleet = ship_fleet(ship)
    if fleet is None:
        return None, None
    try:
        with open(os.path.join(os.path.expanduser("~"), ".admiral", "config.json"), encoding="utf-8") as config:
            value = json.load(config)["fleets"][fleet][harness]["env"][key]
    except (OSError, ValueError, KeyError, TypeError):
        return None, fleet
    if not isinstance(value, str) or not value:
        return None, fleet
    # Admiral stores a ~ as typed
    return os.path.expanduser(value), fleet
