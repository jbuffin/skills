#!/usr/bin/env python3
"""usage: tail.py <team-dir> <label> <session-id> <n>   (see ../CONTRACT.md)"""

import json
import time

from copilot_lib import Team, events_path, home_dir, main, mtime, usage

ARGS = 4
NOT_FOUND = 3
TOOL_WIDTH = 160
SAID_WIDTH = 240
ARGUMENT_KEYS = ("description", "command", "path", "pattern")


def text_of(value):
    """jq's tostring: a string as it is, anything else as compact JSON."""
    return value if isinstance(value, str) else json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def lines_of(path):
    """TOOL and SAID lines, oldest first; a line that isn't JSON is skipped."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as events:
        for raw in events:
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            data = entry.get("data") if isinstance(entry, dict) else None
            data = data if isinstance(data, dict) else {}
            kind = entry.get("type") if isinstance(entry, dict) else None
            if kind == "tool.execution_start":
                given = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
                value = next(
                    (given[k] for k in ARGUMENT_KEYS if given.get(k) is not None and given.get(k) is not False), ""
                )
                shown = text_of(value).replace("\n", " ")[:TOOL_WIDTH]
                out.append(f"TOOL  {text_of(data.get('toolName'))}: {shown}")
            elif kind == "assistant.message" and isinstance(data.get("content"), str) and data["content"]:
                out.append(f"SAID  {data['content'].replace(chr(10), ' ')[:SAID_WIDTH]}")
    return out


def run(argv):
    if len(argv) != ARGS or not (argv[3].isascii() and argv[3].isdigit()):
        return usage(__doc__)
    Team(argv[0])
    label, session_id, count = argv[1], argv[2], int(argv[3])
    path = events_path(session_id)
    try:
        written = mtime(path)
    except OSError:
        print(f"no events.jsonl for {label} ({session_id}) under {home_dir()}/.copilot/session-state")
        return NOT_FOUND
    print(f"transcript: {path}  (last write {(int(time.time()) - written) // 60} min ago)")
    lines = lines_of(path)
    tools = [line for line in lines if line.startswith("TOOL")]
    said = [line for line in lines if line.startswith("SAID")]
    for line in (tools[-count:] if count else []) + said[-1:]:
        print(line)
    return 0


if __name__ == "__main__":
    main(run)
