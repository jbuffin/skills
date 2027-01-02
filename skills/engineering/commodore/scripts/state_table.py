"""state.md's tables, read the same way by the scripts that gate a unit's PR."""

import re

PR_URL = re.compile(r"https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/pull/[0-9]+")
RULE = re.compile(r"[ \t]*\|[ \t:|-]*-[ \t:|-]*")


class Refusal(Exception):
    """A failed precondition: one line on stderr and exit 5."""


def cells(line):
    line = line.replace("\\|", "\001")
    line = re.sub(r"^[ \t]*\|", "", line, count=1)
    line = re.sub(r"\|[ \t]*$", "", line, count=1)
    if line == "":
        return []
    return [c.strip(" \t").replace("\001", "\\|") for c in line.split("|")]


def norm(header):
    return re.sub(r"[ \t]*\(.*\)$", "", header, count=1).strip(" \t").lower()


def rows(text, section, wanted, unit):
    """The wanted cells of each `section` row whose first wanted cell is `unit`; None when the table is unreadable."""
    inside = header = False
    index = []
    found = []
    for line in text.split("\n"):
        if line.startswith("## "):
            if line.startswith(section):
                inside, header = True, False
                continue
            if inside:
                break
            continue
        if not inside or not re.match(r"[ \t]*\|", line):
            continue
        if not header:
            names = [norm(h) for h in cells(line)]
            index = [names.index(w) if w in names else -1 for w in wanted]
            header = True
            continue
        if RULE.fullmatch(line) or -1 in index:
            continue
        parts = cells(line)
        picked = [parts[i] if i < len(parts) else "" for i in index]
        if unit is None or picked[0] == unit:
            found.append(picked)
    if not inside or not header or -1 in index:
        return None
    return found
