#!/usr/bin/env python3
"""usage: has-skill.py <team-dir> <name>   (see ../CONTRACT.md)"""

import re
import sys

from claude_lib import Team, run_repo, skill_list, utf8_stdio

utf8_stdio()

if len(sys.argv) != 3:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
# team.env is read, never prepared, so the run dir is untouched
team = Team(sys.argv[1], prepare=False)
name = sys.argv[2]
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", name):
    sys.exit(1)
plugin, _, skill = name.partition(":") if ":" in name else ("", "", name)
sys.exit(0 if any(n == skill for n, _ in skill_list(team, run_repo(team), plugin)) else 1)
