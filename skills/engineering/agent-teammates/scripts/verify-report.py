#!/usr/bin/env python3
"""usage: verify-report.py <team-dir> <name> [--workdir <dir>] [label...]
Checks a teammate's proof before you act on its DONE, so a fluent report never stands in for evidence.
  - reports/<name>.md and reports/<name>.done exist and are newer than the teammate's latest tasking
  - the proofs are every label in prompts/<name>.proof plus any [label] given; each needs a log from this tasking
    (reports/<name>-evidence/<label>.log, written by evidence.py) that ran the declared command,
    in the teammate's worktree, on its current HEAD with nothing uncommitted, and ended "exit: 0"
  - the .proof file is older than the tasking (a teammate can't rewrite its own proof)
  - the worktree is clean, and when there are proofs the report has one "commit: <sha>" line naming HEAD
The worktree is the teammate's workdir from teammates.tsv, or --workdir for an in-process teammate. A teammate
with proofs and no git worktree fails. Prints OK / FAIL / NOTE lines and a last line "verdict: verified" (exit 0)
or "verdict: unverified" (exit 1).
"""

import os
import re
import subprocess
from pathlib import Path

from team_env import column, git_toplevel, main, rows_of, usage

ARGS = 2
COMMIT_LINE = re.compile(r"^[-*\s]*commit:")
SHA = re.compile(r"[0-9a-f]{7,40}")


def mtime(path):
    try:
        return int(Path(path).stat().st_mtime)
    except OSError:
        return 0


def git(directory, *args):
    try:
        done = subprocess.run(["git", "-C", str(directory), *args], capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return done.stdout


def read_lines(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def header(lines, key, within):
    """The value of the first `<key>: ` line among the log's first `within` lines."""
    return next((line[len(key) + 2 :] for line in lines[:within] if line.startswith(key + ": ")), "")


class Check:
    """The verdict so far, and what the proof logs are checked against: the tasking time, the worktree and its HEAD."""

    def __init__(self):
        self.bad = False
        self.tasked, self.worktree, self.head = 0, "", ""

    @staticmethod
    def ok(text):
        print(f"OK   {text}")

    def fail(self, text):
        print(f"FAIL {text}")
        self.bad = True


def declared(proof):
    want = {}
    for line in read_lines(proof):
        parts = line.split(None, 1)
        if parts and not parts[0].startswith("#"):
            want[parts[0]] = parts[1].strip() if len(parts) > 1 else ""
    return want


def check_log(c, label, want, log):
    worktree, head = c.worktree, c.head
    if not log.is_file() or mtime(log) < c.tasked:
        c.fail(f"{label}: no log from this tasking")
        return
    lines = read_lines(log)
    # evidence.py appends the exit line last, after the command has finished
    last = lines[-1] if lines else ""
    if last == "exit: 0":
        c.ok(f"{label}: exit 0")
    else:
        c.fail(f"{label}: {last or 'empty log'} ({log})")
    shown = lines[0][2:] if lines and lines[0].startswith("$ ") else ""
    if want and shown != want:
        c.fail(f"{label}: ran '{shown}', but the proof is '{want}'")
    if worktree:
        ran_in, ran_on, dirty = header(lines, "dir", 3), header(lines, "head", 4), header(lines, "dirty", 5)
        if git_toplevel(ran_in or ".") != worktree:
            c.fail(f"{label}: ran in {ran_in}, not in {worktree}")
        if ran_on != head:
            c.fail(f"{label}: ran on {ran_on or 'unknown'}, but HEAD is {head}; re-run it after the last commit")
        if (dirty or "1") != "0":
            c.fail(f"{label}: ran with {dirty or 'unknown'} uncommitted files")


def check_worktree(c, report, has_proofs):
    worktree, head = c.worktree, c.head
    count = len(git(worktree, "status", "--porcelain").splitlines())
    if count == 0:
        c.ok(f"worktree {worktree} clean at {head}")
    else:
        c.fail(f"worktree {worktree} has {count} uncommitted files")
    # one "commit: <sha>" line, markdown bullets and bold allowed
    shas = [s for line in read_lines(report) if COMMIT_LINE.match(line) for s in SHA.findall(line)]
    if len(shas) > 1:
        c.fail(f"report has {len(shas)} commit lines; give one")
    elif shas:
        if head.startswith(shas[0]):
            c.ok(f"report's commit {shas[0]} is HEAD")
        else:
            c.fail(f"report claims commit {shas[0]}, but HEAD is {head}")
    elif has_proofs:
        c.fail("report has no 'commit: <sha>' line (7+ hex characters)")


def check_fresh(c, paths):
    for path in paths:
        if not path.is_file():
            c.fail(f"missing {path}")
        elif mtime(path) < c.tasked:
            c.fail(f"{path.name} is from an earlier tasking")
        else:
            c.ok(f"{path.name} from this tasking")


def run(argv):
    if len(argv) < ARGS or not argv[0] or not argv[1] or not os.path.isdir(argv[0]):
        return usage(__doc__)
    team, name, rest = Path(os.path.realpath(argv[0])), argv[1], argv[2:]
    workdir = ""
    if rest[:1] == ["--workdir"]:
        if len(rest) == 1 or not rest[1]:
            return usage(__doc__)
        workdir, rest = os.path.realpath(rest[1]), rest[2:]
    if any(label.startswith("--") for label in rest):
        return usage(__doc__)
    reports = team / "reports"
    report, proof = reports / f"{name}.md", team / "prompts" / f"{name}.proof"
    c = Check()

    # The latest tasking: launch or retasked.py. Anything older belongs to an earlier round.
    rows = [f for f in rows_of(team / "teammates.tsv") if column(f, 1) == name]
    times = (column(f, 3) for f in reversed(rows))
    c.tasked = next((int(t) for t in times if t.isascii() and t.isdigit()), 0)
    workdir = workdir or next((column(f, 5) for f in reversed(rows) if column(f, 5)), "")
    if not c.tasked:
        print(f"NOTE {name} isn't in teammates.tsv (an in-process teammate?); freshness can't be checked")
    check_fresh(c, (report, reports / f"{name}.done"))

    want = declared(proof) if proof.is_file() else {}
    if proof.is_file() and mtime(proof) > c.tasked > 0:
        c.fail(f"{proof.name} changed after the tasking; rewrite it and re-task")
    for label in rest:
        want.setdefault(label, "")

    c.worktree = git_toplevel(workdir) if workdir and os.path.isdir(workdir) else ""
    c.head = git(c.worktree, "rev-parse", "HEAD").strip() if c.worktree else ""
    if not c.worktree and want:
        c.fail(f"no git worktree for {name} (workdir '{workdir or 'unknown'}'); pass --workdir")
    elif not c.worktree:
        print(f"NOTE no git worktree for {name}; git checks skipped")

    for label in sorted(want):
        check_log(c, label, want[label], reports / f"{name}-evidence" / f"{label}.log")
    if not want:
        print(f"NOTE no proofs declared for {name}")
    if c.worktree:
        check_worktree(c, report, bool(want))

    print("verdict: unverified" if c.bad else "verdict: verified")
    return 1 if c.bad else 0


if __name__ == "__main__":
    main(run)
