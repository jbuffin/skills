#!/usr/bin/env python3
"""usage: retask.py <team-dir> <name> <message-file>
Sends a registered teammate its next job through its driver's `send` and resets its watchdog clock (SEND=script
harnesses). For a SEND=tool teammate whose session status is `retired`, it resumes the session through the driver's
`resume` instead.
Exit 0: sent or resumed; 2: NO_BG, the caller's sandbox won't let a turn outlive it;
4: the harness declares SEND=tool (use its own tool, then retasked.py); 5: refused; else send's or resume's own code.
"""

import os

import caller_sandbox
import drv
from team_env import Refusal, Team, column, driver_value, main, usage

ARGS = 3
SEND_IS_A_TOOL = 4


def retired(team, mate):
    """Does the driver's `status` call this teammate's session retired? Never for one it can't list."""
    rc, out = team.drv(mate.driver, "status", team.dir, capture=True)
    if rc != 0:
        return False
    return any(column(f, 1) == mate.id and column(f, 3) == "retired" for f in (ln.split() for ln in out.splitlines()))


def resume(team, mate, message):
    """Resumes a retired teammate: its exit code, or None when the driver can't resume."""
    caller_sandbox.refuse_if_sandboxed(team)
    team.secret_backend()
    rc, _ = team.drv(mate.driver, "resume", team.dir, mate.id, mate.workdir, message)
    if rc == drv.MISSING:
        return None
    if rc:
        print(f"resume of {mate.name} (session {mate.id}) failed with exit {rc}; nothing recorded")
        return rc
    team.retasked(mate)
    return 0


def run(argv):
    if len(argv) != ARGS or not all(argv):
        return usage(__doc__)
    name, message = argv[1], os.path.abspath(argv[2])
    team = Team(argv[0])
    mate = team.open(name)
    if not os.path.isfile(message) or os.path.getsize(message) == 0:
        raise Refusal(f"message file {message} is missing or empty")
    driver = mate.driver
    denv = driver.path / "driver.env"
    if not denv.is_file():
        raise Refusal(f"{denv} not found; cannot tell whether harness {driver.th} sends by script or by tool")
    send = driver_value(driver.path, "SEND")
    if send == "tool":
        done = resume(team, mate, message) if retired(team, mate) else None
        if done is not None:
            return done
        print(
            f"harness {driver.th} declares SEND=tool: send {name} its work through the harness's own tool"
            f" (see references/harness-{driver.th}.md), then run retasked.py {team.dir} {name}"
        )
        return SEND_IS_A_TOOL
    if send != "script":
        raise Refusal(f"{denv} has no SEND=script or SEND=tool line")
    caller_sandbox.refuse_if_sandboxed(team)
    team.secret_backend()
    rc, _ = team.drv(driver, "send", team.dir, mate.id, message)
    if rc == drv.MISSING:
        return 5
    if rc:
        print(f"send to {name} (session {mate.id}) failed with exit {rc}; nothing recorded")
        return rc
    team.retasked(mate)
    return 0


if __name__ == "__main__":
    main(run)
