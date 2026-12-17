#!/usr/bin/env python3
"""usage: tail.py <team-dir> <label> <session-id> <n>   (see ../CONTRACT.md)"""

import ntpath
import os
import re
import sys
import tempfile

from admiral_lib import Team, boats_named, crew_list, hop, main, usage
from platform_paths import is_windows_path

ARGS = 4
NOT_FOUND = 3
LINE_WIDTH = 300
BLOCK = 65536
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def last_lines(path, count):
    """The last `count` lines of a file, as `tail -n` finds them, read from the end."""
    data, found = b"", 0
    with open(path, "rb") as handle:
        position = handle.seek(0, os.SEEK_END)
        while position > 0 and found <= count:
            step = min(BLOCK, position)
            position -= step
            handle.seek(position)
            data = handle.read(step) + data
            found = data.count(b"\n")
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    return lines[-count:] if count else []


def print_raw(path, count):
    """Print lines cut by characters with control characters blanked, as a line can quote terminal escapes."""
    # split on \n alone: JSON may carry U+2028 raw
    sys.stdout.flush()
    for raw in last_lines(path, count):
        line = CONTROL.sub(" ", raw.decode("utf-8", "replace"))[:LINE_WIDTH]
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
    sys.stdout.flush()


def run(argv):  # noqa: PLR0911
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    label, ident, count = argv[1], argv[2], argv[3]
    listing = crew_list(team)
    if listing is None:
        print("couldn't list crew boats (admiral crew list --json failed)")
        return NOT_FOUND
    try:
        boats = boats_named(listing, ident)
    except ValueError:
        boats = []
    if not boats:
        print(f"no crew boat {label} ({ident}) in ship {team.ship}")
        return NOT_FOUND
    transcript = boats[0].get("transcript")
    transcript = "" if not transcript else str(transcript)
    th = team.driver.th
    # codex's and copilot's tails can't read a crew boat's transcript, so for those this prints its last lines raw
    if th != "claude":
        if not transcript:
            if th == "copilot":
                print(
                    f"no transcript recorded for {label} ({ident}) yet: "
                    "Admiral records Copilot's only after the first turn ends"
                )
            else:
                print(f"no transcript recorded for {label} ({ident}) yet: Admiral records it at the boat's first hook")
            return NOT_FOUND
        if not os.access(transcript, os.R_OK):
            print(f"can't read the transcript of {label} ({ident}): {transcript}")
            return NOT_FOUND
        print(f"transcript: {transcript}")
        if count.isascii() and count.isdigit():
            print_raw(transcript, int(count))
        else:
            print(f"tail: illegal line count -- {count}", file=sys.stderr)
        return 0
    if not transcript:
        print(f"no transcript recorded for {label} ({ident}) yet: Admiral records it at the boat's first hook")
        return NOT_FOUND
    # team.env's CLAUDE_CONFIG_DIR would override an environment variable, so the claude tail gets a scratch team dir
    paths = ntpath if is_windows_path(transcript) else os.path
    config = paths.dirname(paths.dirname(paths.dirname(transcript)))
    with tempfile.TemporaryDirectory() as scratch:
        with open(os.path.join(scratch, "team.env"), "w", encoding="utf-8") as env:
            env.write(f"CLAUDE_CONFIG_DIR={config}\n")
        session = paths.basename(transcript)
        session = session[: -len(".jsonl")] if session.endswith(".jsonl") else session
        code, _ = hop(team.driver.own, "tail", [scratch, label, session, count])
    return code


if __name__ == "__main__":
    main(run)
