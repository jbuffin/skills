#!/usr/bin/env python3
"""usage: context.py    prints fenced, teammate, ship, autopilot and top as key: value lines"""

import os
import subprocess
import sys


def repo_top():
    try:
        done = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return done.stdout.rstrip("\n") if done.returncode == 0 else ""


def main(argv):
    if argv:
        print(__doc__.strip())
        return 5
    top = repo_top()
    ship = bool(os.environ.get("ADMIRAL_SHIP"))
    autopilot = os.environ.get("ADMIRAL_AUTOPILOT") == "1"
    teammate = autopilot and not ship
    # exists() misses a dangling symlink; islink() catches it. No repo fails closed.
    marker = os.path.join(top, ".admiral", "untrusted")
    fenced = not top or os.path.exists(marker) or os.path.islink(marker)
    for key, value in (("fenced", fenced), ("teammate", teammate), ("ship", ship), ("autopilot", autopilot)):
        print(f"{key}: {'yes' if value else 'no'}")
    print(f"top: {top}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
