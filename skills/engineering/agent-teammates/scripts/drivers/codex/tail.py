#!/usr/bin/env python3
"""usage: tail.py <team-dir> <label> <session-id> <n>   (see ../CONTRACT.md)"""

import json
import os
import re
import time

from codex_lib import Session, Team, main, mtime_of, rollout_of, usage

ARGS = 4
NOT_FOUND = 3
TOOL_WIDTH = 160
SAID_WIDTH = 240
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
SKIPPED = ("reasoning", "error")
DETAIL_KEYS = ("command", "tool", "text", "query")


def text_of(value):
    """jq's tostring: a string as it is, anything else as compact JSON."""
    return value if isinstance(value, str) else json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def flat(value, width):
    return CONTROL.sub(" ", value)[:width]


def line_of(item):
    """The TOOL or SAID line of a completed item, or None for one that isn't shown."""
    kind = item.get("type") if isinstance(item, dict) else None
    if kind == "agent_message":
        text = item.get("text")
        return f"SAID  {flat(text, SAID_WIDTH)}" if isinstance(text, str) else None
    if kind in SKIPPED:
        return None
    given = item if isinstance(item, dict) else {}
    detail = next((given[k] for k in DETAIL_KEYS if given.get(k) is not None and given.get(k) is not False), "")
    return f"TOOL  {text_of(kind)}: {flat(text_of(detail), TOOL_WIDTH)}"


def lines_of(path):
    """TOOL and SAID lines, oldest first; a tool call is logged at its start and its end, and only the end counts."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as events:
        for raw in events:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "item.completed":
                shown = line_of(event.get("item"))
                if shown:
                    out.append(shown)
    return out


def has_events(session):
    return bool(session.events) and os.path.isfile(session.events) and os.path.getsize(session.events) > 0


def run(argv):
    if len(argv) != ARGS or not (argv[3].isascii() and argv[3].isdigit()):
        return usage(__doc__)
    team = Team(argv[0])
    label, thread, count = argv[1], argv[2], int(argv[3])
    session = Session.load(team, thread)
    if session is None or not has_events(session):
        print(f"no Codex events for {label} ({thread}) under {team.dir}")
        return NOT_FOUND
    transcript = rollout_of(session) or session.events
    age = int((int(time.time()) - (mtime_of(transcript) or 0)) / 60)
    print(f"transcript: {transcript}  (last write {age} min ago)")
    lines = lines_of(session.events)
    tools = [line for line in lines if line.startswith("TOOL")]
    said = [line for line in lines if line.startswith("SAID")]
    for line in (tools[-count:] if count else []) + said[-1:]:
        print(line)
    return 0


if __name__ == "__main__":
    main(run)
