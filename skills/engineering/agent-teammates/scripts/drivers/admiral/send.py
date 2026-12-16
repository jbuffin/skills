#!/usr/bin/env python3
"""usage: send.py <team-dir> <session-id> <message-file>   (see ../CONTRACT.md)"""

import os
import subprocess
import sys

from admiral_lib import Team, main, note_tasking, on_path, read_tasking, ship_arg, usage

ARGS = 3
ANCHORED = 4
NO_SUCH_OP = 9


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    ident, message = argv[1], os.path.realpath(argv[2])
    if not on_path():
        print("admiral is not on PATH")
        return 1
    tasking = read_tasking(team, ident)
    if tasking:
        # before the send, so the turn it starts counts and the one before it doesn't
        note_tasking(team, ident, tasking[0])
    sys.stdout.flush()
    done = subprocess.run(
        ["admiral", "crew", "send", ident, *ship_arg(team)],
        input=f"You are teammate {ident}. Read {message} and do exactly what it says.\n",
        text=True,
        check=False,
    )
    code = done.returncode
    if code == ANCHORED:
        print(f"crew boat {ident} is anchored; close it and launch a new teammate")
        code = 1
    # a driver never exits 9: that means a missing operation to the caller
    return 1 if code == NO_SUCH_OP else code


if __name__ == "__main__":
    main(run)
