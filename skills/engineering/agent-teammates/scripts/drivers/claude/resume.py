#!/usr/bin/env python3
"""usage: resume.py <team-dir> <session-id> <workdir> <message-file>   (see ../CONTRACT.md)"""

import json
import os
import shutil
import time

from claude_lib import (
    TOKEN,
    Team,
    bg_id,
    credential,
    list_agents,
    load_json,
    main,
    run_claude,
    session_flags,
    state_path,
    strip_ansi,
    usage,
)

ARGS = 4
SHOWN = 5


def rows_with_id(team, short_id, *extra):
    """The `claude agents --json` rows whose id is `short_id`, or None when the listing fails."""
    try:
        rows = json.loads(list_agents(team, *extra) or "")
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    return [r for r in rows if isinstance(r, dict) and str(r.get("id") or "") == short_id]


def is_live(team, short_id, name):
    rows = rows_with_id(team, short_id)
    return any(r.get("name") == name for r in rows or ())


def wait_live(team, short_id, name):
    """Poll the live listing until the session is back under its name, for at most RESUME_WAIT seconds."""
    try:
        wait, poll = float(team.get("RESUME_WAIT", "30")), float(team.get("RESUME_POLL", "2"))
    except ValueError:
        wait, poll = 30.0, 2.0
    deadline = time.monotonic() + wait
    while True:
        if is_live(team, short_id, name):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(max(poll, 0))


def stop_stray(team, out, token, original):
    """Stop the session a resume started instead of the original; says so when no id parses."""
    stray = bg_id(strip_ansi(out))
    if not stray:
        print("the resume printed no session id, so nothing was stopped; check claude agents")
        return
    if stray == original:
        print(f"the resume printed the original id {original}, so nothing was stopped; check claude agents")
        return
    run_claude(team, ["stop", stray], token=token)
    print(f"stopped {stray}")


def full_session(team, short_id):
    """(full sessionId, name) of the one `--all` row for `short_id`; prints why and returns None otherwise."""
    matches = rows_with_id(team, short_id, "--all")
    if matches is None:
        print(f"couldn't list sessions (claude agents --json --all failed); retry before resuming {short_id}")
        return None
    if len(matches) != 1 or not matches[0].get("sessionId"):
        print(f"claude agents --json --all lists {len(matches)} usable rows for {short_id}; not resuming")
        return None
    return str(matches[0]["sessionId"]), matches[0].get("name")


def launch_state(team, session_id):
    """The launch's recorded state when a resume can proceed; prints why and returns None otherwise."""
    state = load_json(state_path(team, session_id))
    if not isinstance(state, dict):
        print(f"{session_id} was launched without resume state ({state_path(team, session_id)}); close it and relaunch")
        return None
    # fail closed: only an explicit false lets the resumed session edit
    if state.get("read_only") is not False and state.get("read_only") is not True:
        print(f"the resume state of {session_id} doesn't say whether it is read-only; close it and relaunch")
        return None
    if not shutil.which("claude"):
        print("claude is not on PATH")
        return None
    return state


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team, session_id, workdir, message = Team(argv[0]), argv[1], argv[2], os.path.abspath(argv[3])
    state = launch_state(team, session_id)
    if state is None:
        return 1
    found = full_session(team, session_id)
    if found is None:
        return 1
    full_id, name = found
    flags = session_flags(team, workdir, state.get("model") or "", state.get("advisor") or "", state["read_only"])
    prompt = f"Read {message} and do exactly what it says."
    token = credential(team) == TOKEN
    rc, out = run_claude(team, ["--bg", "--resume", full_id, *flags, prompt], cwd=workdir, token=token)
    if rc != 0:
        print("\n".join(strip_ansi(out).rstrip("\n").splitlines()[:SHOWN]))
        print(f"claude --bg --resume {session_id} failed with exit {rc}")
        # 4 and 9 mean something to retask.py, which must not pass them on
        return 1
    if wait_live(team, session_id, name):
        return 0
    print(f"claude --bg --resume {full_id} exited 0 but {session_id} is not live as {name}")
    stop_stray(team, out, token, session_id)
    return 1


if __name__ == "__main__":
    main(run)
