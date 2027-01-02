#!/usr/bin/env python3
"""usage: pr-ready.py <run-dir> <unit>
Reads <unit>'s PR once with `gh pr view` (no gh write, no merge) and decides what leaves it ready for review.
Exit 0, PR open: prints `run: gh pr ready <url>` while it is draft, else `ready: <url>`. Run the `run:` line as its
  own tool call, so Admiral's guard sees it.
  In a stack run it also runs stack-check.py, and with an approved STACK_FALLBACK prints its `stack fallback:` line
  first.
Exit 1: prints `not ready: <url>: <reason>`, including what stack-check.py refuses and a PR based on another unit's
  branch whose body has no `## How to merge` section. Exit 5: bad usage or a failed precondition, one line on stderr.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

from host_os import exe, utf8_stdio
from state_table import PR_URL, Refusal, rows
from team_env import read_env_file

USAGE = 5
ARGS = 2
UNIT = re.compile(r"[A-Za-z0-9._-]+")
MERGE_STEPS = re.compile(r"^## How to merge[ \t]*$", re.MULTILINE)
SPEC = importlib.util.spec_from_file_location("stack_check", Path(__file__).with_name("stack-check.py"))
stack_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stack_check)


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
    approved = ""
    if read_env_file(run_dir / "team.env").get("MODE") == "stack":
        stack = stack_check.check(run_dir)
        problems = [stack.unreadable] if stack.unreadable else [] if stack.approved else stack.lines()
        if problems:
            said = "; ".join(filter(None, [problems[0], stack.unapproved]))
            # the problem quotes GitHub's branch names
            print(stack_check.pr_status.clean(f"not ready: {pr}: {said}"))
            return 1
        approved = stack.approved
    return decide(pr, branches, approved)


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


def decide(pr, branches, approved):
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
    if approved:
        print(approved)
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
