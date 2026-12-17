#!/usr/bin/env python3
"""usage: turn.py <events> <out> <marker> <report> codex <codex args...>"""

import contextlib
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from supervisor import command as runnable
from team_env import utf8_stdio

MIN_ARGS = 6
COMPLETED = b'"type":"turn.completed"'


def completed_since(events, size):
    """Did the events written after `size` bytes include a completed turn?"""
    with open(events, "rb") as log:
        log.seek(size)
        return COMPLETED in log.read()


def remove(path):
    with contextlib.suppress(OSError):
        os.unlink(path)


def main(argv):
    utf8_stdio()
    if len(argv) < MIN_ARGS:
        print(__doc__)
        return 5
    events, out, marker, report, *command = argv
    size = os.path.getsize(events)
    remove(marker)
    remove(out)
    try:
        code = subprocess.run(runnable(command, os.getcwd()), check=False).returncode
    except OSError as err:
        print(err, file=sys.stderr)
        code = 127
    kept = os.path.isfile(out) and not os.path.islink(out) and os.path.getsize(out) > 0
    if code == 0 and kept and completed_since(events, size):
        # rename(2) replaces a symlink a writer planted at <report> or <marker> instead of following it
        try:
            os.replace(out, report)
            open(out + ".marker", "wb").close()
            os.replace(out + ".marker", marker)
        except OSError:
            pass
    remove(out)
    remove(out + ".marker")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
