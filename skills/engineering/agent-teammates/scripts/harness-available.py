#!/usr/bin/env python3
"""usage: harness-available.py <team-dir> <harness>
Whether <harness> can start a teammate here, from its driver's `available` operation (the admiral driver's inside a
ship).
Exit 0: available, maybe with a WARN line; 1: not available, with one line of reason; 5: a bad call or harness name.
"""

import os

import drv
from team_env import Team, driver_value, main, usage

ARGS = 2


def run(argv):
    if len(argv) != ARGS or not os.path.isdir(argv[0]) or not argv[1]:
        return usage(__doc__)
    os.environ["TEAMMATE_HARNESS"] = argv[1]
    team = Team(argv[0])
    driver = team.driver
    # A lead can only re-task a SEND=tool teammate (Claude's SendMessage) from the same harness, or from inside Admiral.
    if driver.th != team.harness and not driver.is_admiral and driver_value(driver.path, "SEND") == "tool":
        print(f"a {team.harness} lead can't message a {driver.th} teammate outside Admiral")
        return 1
    rc, _ = team.drv(driver, "available", team.dir)
    if rc == drv.MISSING:
        print(f"WARN  harness {driver.th} has no available operation")
        return 0
    return rc


if __name__ == "__main__":
    main(run)
