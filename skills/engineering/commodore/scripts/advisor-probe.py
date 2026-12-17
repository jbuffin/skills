#!/usr/bin/env python3
"""usage: advisor-probe.py <team-dir> <model>     runs the advisor-probe of the run's harness driver
Prints `ADVISOR ON <model>`, `ADVISOR OFF <model>: <reason>`, `ADVISOR SAME-FAMILY <model>` (same family as ADVISOR:
no probe) or `ADVISOR n/a (<harness>)`, and exits 0 (5 on bad arguments).
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

import drv
from host_os import utf8_stdio
from team_env import read_env_file

TEAMMATES = Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"
USAGE = 5
ARGS = 2
HARNESS_NAME = re.compile(r"[a-z0-9-]+")


def run(argv):
    if len(argv) != ARGS or not argv[0] or not argv[1] or not os.path.isdir(argv[0]):
        print(__doc__.strip())
        return USAGE
    team_dir = os.path.realpath(argv[0])
    # HARNESS comes from team.env alone, never from the caller's environment.
    harness = read_env_file(os.path.join(team_dir, "team.env")).get("HARNESS") or "claude"
    if not HARNESS_NAME.fullmatch(harness):
        print(f"invalid HARNESS '{harness}' in {team_dir}/team.env: use lowercase letters, digits and '-'")
        return USAGE
    driver = TEAMMATES / "drivers" / harness
    if drv.command(driver, "advisor-probe") is None:
        print(f"ADVISOR n/a ({harness})")
        return 0
    return drv.run(driver, harness, "advisor-probe", argv)[0]


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
