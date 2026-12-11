#!/usr/bin/env python3
"""usage: available.py <team-dir>   (see ../CONTRACT.md)"""

import shutil
import sys

if len(sys.argv) != 2:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
if not shutil.which("copilot"):
    print("copilot is not on PATH")
    sys.exit(1)
