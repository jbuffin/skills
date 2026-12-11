#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

import sys

from claude_lib import quiet

if len(sys.argv) != 3:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
sys.exit(1 if quiet(["claude", "stop", sys.argv[2]]) else 0)
