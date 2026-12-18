#!/usr/bin/env python3
"""usage: list-skills.py <team-dir>   (see ../CONTRACT.md)"""

import sys

from copilot_lib import SKILL_NAME, Team, run_repo, skill_list, utf8_stdio

utf8_stdio()

if len(sys.argv) != 2:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
# team.env is read, never prepared, so the run dir is untouched
team = Team(sys.argv[1], prepare=False)
first = {}
for name, path in skill_list(team, run_repo(team)):
    if SKILL_NAME.fullmatch(name):
        first.setdefault(name, path)
for name in sorted(first, key=lambda n: n.encode()):
    print(f"{name}\t{first[name]}")
