#!/usr/bin/env python3
"""usage: available.py <team-dir>   (see ../CONTRACT.md)"""

import sys

from codex_lib import codex_on_path, utf8_stdio

utf8_stdio()

if len(sys.argv) != 2:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
if not codex_on_path():
    print("codex is not on PATH")
    sys.exit(1)
