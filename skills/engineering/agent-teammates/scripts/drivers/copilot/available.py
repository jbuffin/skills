#!/usr/bin/env python3
"""usage: available.py <team-dir>   (see ../CONTRACT.md)"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from team_env import utf8_stdio

utf8_stdio()

if len(sys.argv) != 2:  # noqa: PLR2004
    print(__doc__)
    sys.exit(5)
if not shutil.which("copilot"):
    print("copilot is not on PATH")
    sys.exit(1)
