#!/usr/bin/env python3
"""usage: launch.py <team-dir> <name> <workdir> <model> <prompt-file> <read-only: 0|1>   (see ../CONTRACT.md)"""

import contextlib
import json
import os
import re
import signal
import sys
import time

from codex_lib import (
    Session,
    Team,
    codex_home,
    codex_on_path,
    live_named,
    main,
    read_only_refusal,
    secret_args,
    start_turn,
    toml_str,
    turn_command,
    usage,
)
from supervisor import WINDOWS, NoBreakaway, stop

ARGS = 6
THREAD_ID = re.compile(r"[0-9a-f-]{36}")
POLLS = 100
POLL = 0.2
SHOWN = 5


def thread_of(events):
    """The thread id of the first thread.started event, or ""."""
    try:
        with open(events, encoding="utf-8", errors="replace") as log:
            for line in log:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("type") == "thread.started":
                    found = event.get("thread_id")
                    return found if isinstance(found, str) and THREAD_ID.fullmatch(found) else ""
    except OSError:
        pass
    return ""


def failed(session, proc):
    """codex never printed a thread: stop it and show why."""
    if proc is not None:
        if proc.poll() is None and WINDOWS:
            stop({"name": session.job_object})
        elif proc.poll() is None:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
    print(
        f"codex printed no thread.started for {session.name}; it was stopped. Its stderr is kept in {session.errlog}:"
    )
    try:
        with open(session.errlog, encoding="utf-8", errors="replace") as log:
            print("".join([ln for ln in log if "ERROR rmcp" not in ln][:SHOWN]), end="")
    except OSError:
        pass
    if not os.path.exists(session.events) or os.path.getsize(session.events) == 0:
        with contextlib.suppress(OSError):
            os.unlink(session.events)
    return 1


def refused(team, name, ro):
    """(exit code, why) when the launch can't go ahead, or None."""
    if not codex_on_path():
        return 1, "codex is not on PATH"
    if live_named(team, name):
        return 5, f"a live Codex session is already named {name}; close it first or pick another name"
    why = read_only_refusal(team) if ro and sys.platform == "win32" else None
    return (1, why) if why else None


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    name, workdir, model, prompt = argv[1:5]
    ro = argv[5] == "1"
    refusal = refused(team, name, ro)
    if refusal:
        code, why = refusal
        print(why)
        return code
    pid = os.getpid()
    session = Session(
        name=name,
        thread="",
        pid=0,
        pgid=0,
        model=model,
        # TEAMMATE_EFFORT is the role's EFFORT_<ROLE> (empty: pass none).
        effort=os.environ.get("TEAMMATE_EFFORT", ""),
        ro=ro,
        workdir=workdir,
        events=str(team.dir / f"codex-{name}.{pid}.events"),
        errlog=str(team.dir / f"codex-{name}.{pid}.err"),
        cxhome=codex_home(team),
        stopped=False,
    )
    for path in (session.events, session.errlog):
        open(path, "wb").close()
    args = ["exec", "--json", "--skip-git-repo-check", "-C", workdir, *session.sandbox_args(team, resume=False)]
    args += ["-m", model] if model else []
    args += secret_args(team)
    args += ["-c", f"model_reasoning_effort={toml_str(session.effort)}"] if session.effort else []
    text = f"You are teammate {name}. Read {prompt} and do exactly what it says."
    # A read-only role can't write its report: the driver saves its final message as the report (-o).
    if session.ro:
        text += (
            " Your sandbox is read-only: you can't write files, so don't try to write a report or marker;"
            " your final message is your report."
        )
    try:
        proc = start_turn(session, team, turn_command(session, team, [*args, text]), os.devnull)
    except NoBreakaway:
        for path in (session.events, session.errlog):
            os.unlink(path)
        raise
    if proc is None:
        return failed(session, None)
    session.pid = session.pgid = proc.pid
    # Wait for thread.started, never for the turn.
    for _ in range(POLLS):
        session.thread = thread_of(session.events)
        if session.thread:
            break
        if proc.poll() is not None:
            session.thread = thread_of(session.events)
            break
        time.sleep(POLL)
    if not session.thread:
        return failed(session, proc)
    session.save(team)
    print(f"{session.thread} -")
    return 0


if __name__ == "__main__":
    main(run)
