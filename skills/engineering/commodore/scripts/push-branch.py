#!/usr/bin/env python3
"""usage: push-branch.py <run> <branch> [<expected-sha>]
Force-pushes <branch> with --force-with-lease, only when it's one of the run's branches in <run>/worktrees.tsv and
still checked out in its worktree there. With <expected-sha>, the push fails unless the remote branch is exactly there.
The refspec is pinned to refs/heads/<branch>, so an allow rule on this script can't reach main.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

from host_os import exe, utf8_stdio

USAGE = 5
BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
SHA = re.compile(r"[0-9a-f]{7,40}")
MAX_ARGS = 3
MIN_ARGS = 2


def worktree_of(registry, branch):
    """The path in the last worktrees.tsv row for `branch`, or ""."""
    path = ""
    try:
        text = registry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return path
    for line in text.splitlines():
        fields = line.rstrip().split(maxsplit=2)
        if len(fields) >= MAX_ARGS and fields[1] == branch:
            path = fields[2]
    return path


def run(argv):
    if len(argv) < MIN_ARGS or not argv[0] or not argv[1] or not Path(argv[0], "team.env").is_file():
        print(__doc__.strip())
        return USAGE
    run_dir, branch = Path(os.path.realpath(argv[0])), argv[1]
    if not BRANCH.fullmatch(branch) or branch.startswith("-") or ".." in branch:
        print(f"invalid branch name '{branch}'")
        return USAGE
    wt = worktree_of(run_dir / "worktrees.tsv", branch)
    if not wt:
        print(f"{branch} isn't one of this run's branches (worktrees.tsv); refusing to push it")
        return USAGE
    current = subprocess.run(
        [exe("git"), "-C", wt, "symbolic-ref", "-q", "--short", "HEAD"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    if current != branch:
        print(f"{wt} has {current or 'a detached HEAD'} checked out, not {branch}; fix the worktree before pushing")
        return USAGE
    lease = "--force-with-lease"
    if len(argv) >= MAX_ARGS and argv[2]:
        if not SHA.fullmatch(argv[2]):
            print(f"invalid expected sha '{argv[2]}'")
            return USAGE
        lease = f"--force-with-lease=refs/heads/{branch}:{argv[2]}"
    ref = f"refs/heads/{branch}"
    return subprocess.run([exe("git"), "-C", wt, "push", lease, "origin", f"{ref}:{ref}"], check=False).returncode


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
