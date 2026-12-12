#!/usr/bin/env python3
"""usage: retask.py <team-dir> <name> <message-file>
Sends a registered teammate its next job through its driver's `send` and resets its watchdog clock (SEND=script
harnesses).
Exit 0: sent; 4: the harness declares SEND=tool (use its own tool, then retasked.py); 5: refused; else send's own code.
"""

import os

import drv
from team_env import Refusal, Team, driver_value, main, usage

ARGS = 3
SEND_IS_A_TOOL = 4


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
        print(
            f"harness {driver.th} declares SEND=tool: send {name} its work through the harness's own tool"
            f" (see references/harness-{driver.th}.md), then run retasked.py {team.dir} {name}"
        )
        return SEND_IS_A_TOOL
    if send != "script":
        raise Refusal(f"{denv} has no SEND=script or SEND=tool line")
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
