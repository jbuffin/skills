#!/usr/bin/env python3
"""usage: close-teammate.py <team-dir> <name>...
Stops each teammate's background session (its harness driver's stop operation), closes its viewer pane if it has one,
and marks it closed in the registry. Uses stop, never remove, so worktrees the run created are left alone.
"""

import drv
from team_env import Team, main, quiet, usage

MIN_ARGS = 2


def close_viewer(team, viewer):
    if viewer.startswith("surface:"):
        workspace = team.get("CMUX_WORKSPACE")
        quiet([team.cmux, "close-surface", *(["--workspace", workspace] if workspace else []), "--surface", viewer])
    elif viewer.startswith("%"):
        quiet(["tmux", "kill-pane", "-t", viewer])


def run(argv):
    if len(argv) < MIN_ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    for name in argv[1:]:
        session_id, viewer, workdir = team.field(name, 2), team.field(name, 4), team.field(name, 5)
        if not session_id:
            print(f"{name} not registered; skipping")
            continue
        h, _, driver = team.reg_harness(name)
        if driver is None:
            print(f"{name}: bad harness '{h}' in the registry; skipping")
            continue
        rc, _ = team.drv(driver, "stop", team.dir, session_id)
        if rc == drv.MISSING:
            return 5
        print(f"stopped {name} ({session_id})" if rc == 0 else f"{name} ({session_id}) was not running", flush=True)
        close_viewer(team, viewer)
        team.append(name, session_id, "closed", "-", workdir, h)
    return 0


if __name__ == "__main__":
    main(run)
