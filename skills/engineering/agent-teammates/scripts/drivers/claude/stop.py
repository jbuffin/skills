#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

import sys

from claude_lib import Team, claude_env, exe, quiet, utf8_stdio

utf8_stdio()

if len(sys.argv) != 3:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
team = Team(sys.argv[1], prepare=False)
sys.exit(1 if quiet([exe("claude"), "stop", sys.argv[2]], env=claude_env(team)) else 0)
