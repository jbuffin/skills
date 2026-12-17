#!/usr/bin/env python3
"""usage: context.py    prints fenced, teammate, ship, autopilot and top as key: value lines"""

import os
import subprocess
import sys


def git_exe():
    """git from an absolute PATH entry: a bare name or shutil.which searches the current folder on Windows."""
    suffixes = os.environ.get("PATHEXT", "").lower().split(";") if sys.platform == "win32" else [""]
    for folder in os.environ.get("PATH", os.defpath).split(os.pathsep):
        for suffix in suffixes:
            path = os.path.join(folder, "git" + suffix)
            if os.path.isabs(folder) and os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def repo_top():
    git = git_exe()
    if not git:
        return ""
    try:
        done = subprocess.run([git, "rev-parse", "--show-toplevel"], capture_output=True, encoding="utf-8", check=False)
    except OSError:
        return ""
    return os.path.normpath(done.stdout.rstrip("\n")) if done.returncode == 0 else ""


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors=stream.errors)
    if argv:
        print(__doc__.strip())
        return 5
    top = repo_top()
    ship = bool(os.environ.get("ADMIRAL_SHIP"))
    autopilot = os.environ.get("ADMIRAL_AUTOPILOT") == "1"
    teammate = autopilot and not ship
    # lexists also sees a dangling link or junction. No repo fails closed.
    marker = os.path.join(top, ".admiral", "untrusted")
    fenced = not top or os.path.lexists(marker)
    for key, value in (("fenced", fenced), ("teammate", teammate), ("ship", ship), ("autopilot", autopilot)):
        print(f"{key}: {'yes' if value else 'no'}")
    print(f"top: {top}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
