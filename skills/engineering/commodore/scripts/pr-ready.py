#!/usr/bin/env python3
"""usage: pr-ready.py <run-dir> <unit>
Reads <unit>'s PR once with `gh pr view` (no gh write, no merge) and decides what leaves it ready for review.
Exit 0, PR open: prints `run: gh pr ready <url>` while it is draft, else `ready: <url>`. Run the `run:` line as its
  own tool call, so Admiral's guard sees it.
Exit 1: prints `not ready: <url>: <reason>`, including a PR based on another unit's branch whose body has no
  `## How to merge` section. Exit 5: bad usage or a failed precondition, one line on stderr.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from host_os import exe, utf8_stdio

USAGE = 5
ARGS = 2
UNIT = re.compile(r"[A-Za-z0-9._-]+")
PR_URL = re.compile(r"https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/pull/[0-9]+")
RULE = re.compile(r"[ \t]*\|[ \t:|-]*-[ \t:|-]*")
MERGE_STEPS = re.compile(r"^## How to merge[ \t]*$", re.MULTILINE)


class Refusal(Exception):
    pass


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


def run(argv):
    if len(argv) != ARGS or not argv[0] or not argv[1] or not Path(argv[0], "state.md").is_file():
        print(__doc__.strip(), file=sys.stderr)
        return USAGE
    run_dir, unit = Path(os.path.realpath(argv[0])), argv[1]
    if not UNIT.fullmatch(unit):
        raise Refusal(f"invalid unit name '{unit}'")
    try:
        text = (run_dir / "state.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    found = rows(text, "## Units", ["unit", "pr"], unit)
    if found is None:
        raise Refusal("state.md's units table is missing, lacks a needed column (unit, PR) or can't be read")
    row = "\n".join("\t".join(r) for r in found).rstrip("\n")
    if not row:
        raise Refusal(f"no row for unit '{unit}' in state.md")
    pr = row.split("\t", 1)[1] if "\t" in row else row
    if not PR_URL.fullmatch(pr):
        raise Refusal(
            f"unit '{unit}' has no full PR URL in its PR cell ('{pr}'); Admiral's guard refuses a bare number or branch"
        )
    branches = {r[1] for r in rows(text, "## Units", ["unit", "branch"], None) or [] if r[1]}
    return decide(pr, branches)


def view(pr):
    """The parsed `gh pr view` JSON, or None when gh fails or prints something else."""
    try:
        done = subprocess.run(
            [exe("gh"), "pr", "view", pr, "--json", "isDraft,state,baseRefName,body"],
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError):
        return None


def decide(pr, branches):
    data = view(pr)
    if data is None:
        print(f"not ready: {pr}: gh pr view failed")
        return 1
    state = data.get("state") if isinstance(data, dict) else None
    if state != "OPEN":
        print(f"not ready: {pr}: PR is {'' if state is None else state}, not OPEN")
        return 1
    base = data.get("baseRefName")
    if base in branches and not MERGE_STEPS.search(data.get("body") or ""):
        # Merged before the PR below it, a stacked PR lands in that PR's branch, not the trunk.
        print(f"not ready: {pr}: based on '{base}', another unit's branch, and its body has no '## How to merge'")
        return 1
    print(f"run: gh pr ready {pr}" if data.get("isDraft") is True else f"ready: {pr}")
    return 0


def main():
    try:
        return run(sys.argv[1:])
    except Refusal as refusal:
        print(f"pr-ready.py: {refusal}", file=sys.stderr)
        return USAGE


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main())
