#!/usr/bin/env python3
"""usage: tail.py <team-dir> <label> <session-id> <n>   (see ../CONTRACT.md)"""

import json
import os
import time

from claude_lib import Team, config_dir, main, transcript_of, usage

ARGS = 4
NOT_FOUND = 3
TOOL_WIDTH = 160
SAID_WIDTH = 240
INPUT_KEYS = ("description", "command", "file_path", "prompt")


def text_of(value):
    """jq's tostring: a string as it is, anything else as compact JSON."""
    return value if isinstance(value, str) else json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def lines_of(path):
    """TOOL and SAID lines, oldest first, from the assistant messages of a transcript."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as transcript:
        for raw in transcript:
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            message = entry.get("message") if isinstance(entry, dict) and entry.get("type") == "assistant" else None
            content = message.get("content") if isinstance(message, dict) else None
            for part in content if isinstance(content, list) else ():
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use":
                    given = part.get("input") if isinstance(part.get("input"), dict) else {}
                    value = next(
                        (given[k] for k in INPUT_KEYS if given.get(k) is not None and given.get(k) is not False), ""
                    )
                    shown = text_of(value).replace("\n", " ")[:TOOL_WIDTH]
                    out.append(f"TOOL  {text_of(part.get('name'))}: {shown}")
                elif part.get("type") == "text":
                    out.append(f"SAID  {text_of(part.get('text')).replace(chr(10), ' ')[:SAID_WIDTH]}")
    return out


def run(argv):
    if len(argv) != ARGS or not (argv[3].isascii() and argv[3].isdigit()):
        return usage(__doc__)
    team = Team(argv[0])
    label, session_id, count = argv[1], argv[2], int(argv[3])
    path = transcript_of(team, session_id)
    if not path:
        print(f"no transcript for {label} ({session_id}) under {config_dir(team)}/projects")
        return NOT_FOUND
    print(f"transcript: {path}  (last write {int((time.time() - os.path.getmtime(path)) / 60)} min ago)")
    lines = lines_of(path)
    tools = [line for line in lines if line.startswith("TOOL")]
    said = [line for line in lines if line.startswith("SAID")]
    for line in (tools[-count:] if count else []) + said[-1:]:
        print(line)
    return 0


if __name__ == "__main__":
    main(run)
