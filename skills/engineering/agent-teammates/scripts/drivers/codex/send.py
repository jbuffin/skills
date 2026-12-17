#!/usr/bin/env python3
"""usage: send.py <team-dir> <session-id> <message-file>   (see ../CONTRACT.md)"""

import os
import shutil
import sys

from codex_lib import (
    Session,
    Team,
    codex_on_path,
    main,
    read_only_refusal,
    secret_args,
    start_turn,
    toml_str,
    turn_alive,
    turn_command,
    usage,
)

ARGS = 3


def keep(team, session, message):
    """Copies the message first: the caller may delete its file as soon as this returns."""
    saved = team.dir / f"codex-{session.thread}.msg"
    tmp = f"{saved}.tmp.{os.getpid()}"
    shutil.copyfile(message, tmp)
    os.replace(tmp, saved)
    return saved


def refused(team, session, argv):
    """Why the send can't go ahead, or None."""
    if not codex_on_path():
        return "codex is not on PATH"
    if session is None:
        return f"no Codex session {argv[1]} under {team.dir}"
    message = os.path.realpath(argv[2])
    if not (os.path.exists(message) and os.path.getsize(message) > 0):
        return f"message file {message} is missing or empty"
    if turn_alive(session):
        return f"session {argv[1]} ({session.name}) is still running its turn; send again when it has finished"
    return None


def run(argv):
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    session = Session.load(team, argv[1])
    why = refused(team, session, argv)
    if not why and session.ro and sys.platform == "win32":
        why = read_only_refusal(team)
    if why:
        print(why)
        return 1
    saved = keep(team, session, os.path.realpath(argv[2]))
    args = ["exec", "resume", "--json", "--skip-git-repo-check", *session.sandbox_args(team, resume=True)]
    args += ["-m", session.model] if session.model else []
    args += secret_args(team)
    args += ["-c", f"model_reasoning_effort={toml_str(session.effort)}"] if session.effort else []
    proc = start_turn(session, team, turn_command(session, team, [*args, session.thread, "-"]), saved)
    if proc is None:
        print(f"couldn't start codex for {session.name} in {session.workdir}; see {session.errlog}")
        return 1
    session.pid = session.pgid = proc.pid
    session.stopped = False
    session.save(team)
    return 0


if __name__ == "__main__":
    main(run)
