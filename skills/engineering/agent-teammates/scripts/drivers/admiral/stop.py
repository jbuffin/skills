#!/usr/bin/env python3
"""usage: stop.py <team-dir> <session-id>   (see ../CONTRACT.md)"""

import subprocess

from admiral_lib import Team, boats_named, crew_list, delegate_if, main, ship_arg, usage

ARGS = 2


def run(argv):
    # Closes the crew boat when `crew list` shows it; exits 0 unless it was anchored (still closed, exits 1). A
    # delegated teammate is no crew boat: its harness driver's stop runs instead.
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    ident = argv[1]
    delegate_if(team, "stop", ident, argv)
    # a delegated teammate can't be told from a planted id while the listing is down, so nothing is stopped
    listing = crew_list(team)
    if listing is None:
        print("can't list crew boats; nothing stopped")
        return 1
    try:
        states = [str(b.get("state") or "") for b in boats_named(listing, ident)]
    except ValueError:
        print("can't read the crew list; nothing stopped")
        return 1
    state = "\n".join(states).rstrip("\n")
    if not state:
        return 1
    closed = subprocess.run(
        ["admiral", "crew", "close", ident, *ship_arg(team)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if closed.returncode != 0:
        return 1
    return 0 if state != "anchored" else 1


if __name__ == "__main__":
    main(run)
