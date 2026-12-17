#!/usr/bin/env python3
"""usage: send.py <team-dir> <session-id> <message-file>   (see ../CONTRACT.md)"""

import os
import subprocess
import sys

from admiral_lib import Team, exe, main, on_path, ship_arg, usage
from boat_report import restart_job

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
    # before the send, so the message it gives counts as the new job
    restart_job(team, ident)
    sys.stdout.flush()
    done = subprocess.run(
        [exe("admiral"), "crew", "send", ident, *ship_arg(team)],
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
