#!/usr/bin/env python3
"""usage: unit-worktree.py <run> new   <unit> <branch> [base]     new branch from origin/<base>; with MODE=stack, only
                                                               with an approved STACK_FALLBACK
       unit-worktree.py <run> pr    <unit> <pr-number>         the PR's head branch, fast-forwarded to origin
       unit-worktree.py <run> stack <base> <unit>=<branch>...  a branch per unit, each on the one below, adopted
                                                               by `gh stack init` (needs gh-stack >= 0.2.0)
       unit-worktree.py <run> stack-add <unit> <branch>        add a unit on top of the stack
       unit-worktree.py <run> path  <unit>                     print a unit's worktree path
Makes the unit's worktree in $WORKTREES_DIR/<run-name>-<unit> (default <repo>/.claude/worktrees) and records it in
<run>/worktrees.tsv. WORKTREE_SETUP in team.env lists untracked files to bring from the checkout, space separated:
copy:<path> or clone:<path> (an APFS clone). A path already in the worktree is left alone.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

import stack_fallback
from host_os import exe, replace, utf8_stdio
from team_env import read_env_file

USAGE = 5
MIN_ARGS = 2
BASE_ARG = 3
REG_PATH = 3
REG_BRANCH = 2
NEEDS_NEWER = 4
MIN_STACK = (0, 2, 0)


class Stop(Exception):
    """End the script with this exit code, after the message (if any) was printed."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def stop(code, message=""):
    if message:
        print(message)
    raise Stop(code)


def run(argv, **kw):
    return subprocess.run(argv, check=False, **kw)


def text_of(argv, quiet=False):
    done = run(
        argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL if quiet else None, encoding="utf-8", errors="replace"
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def copy_tree(src, dest):
    try:
        if src.is_dir():
            shutil.copytree(src, dest, symlinks=True)
        else:
            shutil.copy2(src, dest, follow_symlinks=False)
    except (OSError, shutil.Error):
        return False
    return True


def clone_tree(src, dest):
    return run(["cp", "-cR", str(src), str(dest)], stderr=subprocess.DEVNULL).returncode == 0


class Worktrees:
    def __init__(self, run_dir, values):
        self.run_dir = Path(os.path.realpath(run_dir))

        def setting(key):
            return values[key] if key in values else os.environ.get(key, "")

        self.setting = setting
        self.values = values
        self.repo = setting("REPO") or setting("WORKTREE")
        self.dir = Path(setting("WORKTREES_DIR") or os.path.join(self.repo, ".claude", "worktrees"))
        self.name = self.run_dir.name
        self.reg = self.run_dir / "worktrees.tsv"
        self.reg.touch()

    def git(self, *args, **kw):
        return run([exe("git"), "-C", self.repo, *args], **kw)

    def rows(self):
        text = self.reg.read_text(encoding="utf-8", errors="replace")
        # the path is the rest of the row, and may hold spaces
        return [line.rstrip().split(maxsplit=2) for line in text.splitlines()]

    def path_of(self, unit):
        paths = [r[2] for r in self.rows() if len(r) >= REG_PATH and r[0] == unit]
        return paths[-1] if paths else ""

    def owner_of(self, branch):
        listing = text_of([exe("git"), "-C", self.repo, "worktree", "list", "--porcelain"])
        owner, found = "", ""
        for line in listing.splitlines():
            if line.startswith("worktree "):
                owner = line.removeprefix("worktree ")
            elif line == f"branch refs/heads/{branch}":
                found = owner
        return found

    def setup(self, target):
        for entry in self.setting("WORKTREE_SETUP").split():
            kind, _, rel = entry.partition(":")
            if not _:
                rel = entry
            dest, src = Path(target, rel), Path(self.repo, rel)
            if dest.exists():
                continue
            if not src.exists():
                print(f"WORKTREE_SETUP: {src} missing; {target} has no {rel}")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if kind == "copy":
                ok = copy_tree(src, dest)
            elif kind == "clone":
                ok = (sys.platform == "darwin" and clone_tree(src, dest)) or copy_tree(src, dest)
            else:
                print(f"WORKTREE_SETUP: unknown kind {kind} in {entry} (use copy: or clone:)")
                continue
            if ok:
                print(f"  {kind} {rel}")

    def record(self, unit, branch, path):
        self.setup(path)
        kept = [
            line
            for line in self.reg.read_text(encoding="utf-8", errors="replace").splitlines()
            if not line.startswith(f"{unit} ")
        ]
        kept.append(f"{unit} {branch} {path}")
        tmp = self.reg.with_name(self.reg.name + ".tmp")
        tmp.write_bytes("".join(line + "\n" for line in kept).encode("utf-8"))
        replace(tmp, self.reg)
        print(f"unit {unit}: branch {branch} at {path}")

    def not_repo(self, path, branch):
        if os.path.realpath(path) != os.path.realpath(self.repo):
            return
        base = self.setting("BASE_BRANCH") or "main"
        stop(
            1,
            f"branch {branch} is checked out in the repository's own checkout ({self.repo}). Switch that checkout "
            f"off {branch} (e.g. git switch {base}) and rerun, so the unit gets its own worktree.",
        )

    def catch_up(self, path, branch):
        """A local branch behind the PR would throw the PR's newer commits away on a lease push."""
        behind = text_of([exe("git"), "-C", path, "rev-list", "-1", f"HEAD..origin/{branch}"], quiet=True)
        if not behind:
            return
        merged = run(
            [exe("git"), "-C", path, "merge", "-q", "--ff-only", f"origin/{branch}"], stderr=subprocess.DEVNULL
        )
        if merged.returncode == 0:
            print(f"fast-forwarded {branch} to origin/{branch}")
            return
        stop(
            1,
            f"{branch} at {path} is behind origin/{branch} and can't fast-forward (diverged or uncommitted changes); "
            "reconcile it, then rerun",
        )

    def need_stack_v2(self):
        listing = text_of([exe("gh"), "extension", "list"], quiet=True)
        found = ""
        for line in listing.splitlines():
            if "gh-stack" in line and line.split():
                found = line.split()[-1].replace("v", "")
        match = re.match(r"[0-9]+(?:\.[0-9]+)*", found)
        version = tuple(int(n) for n in match.group().split(".")) if match else ()
        if not version or version < MIN_STACK:
            stop(
                NEEDS_NEWER,
                f"gh-stack {found} keeps stack tracking per worktree; one worktree per unit needs >= 0.2.0 "
                "(gh extension upgrade gh-stack)",
            )

    def add(self, *args):
        if self.git("worktree", "add", "-q", *args).returncode != 0:
            raise Stop(1)

    def fetch(self, *refs):
        if self.git("fetch", "-q", "origin", *refs).returncode != 0:
            raise Stop(1)

    def has_branch(self, branch):
        return self.git("show-ref", "-q", "--verify", f"refs/heads/{branch}").returncode == 0

    def new(self, args):
        unit, branch = [*args, "", ""][:2]
        base = (args[2] if len(args) >= BASE_ARG else "") or self.setting("BASE_BRANCH")
        if not unit or not branch or not base:
            stop(USAGE, "usage: new <unit> <branch> [base]")
        # team.env alone, so an exported MODE can't turn this on or off
        if self.values.get("MODE") == "stack":
            approved, why = stack_fallback.resolve(self.run_dir, self.values)
            if not approved:
                stop(
                    USAGE,
                    "new: this is a stack run, so each unit goes on the stack: use `unit-worktree.py <run> stack "
                    "<base> <unit>=<branch>...`, or `stack-add <unit> <branch>` to add one"
                    + (f"; {why}" if why else ""),
                )
            print(approved)
        target = self.dir / f"{self.name}-{unit}"
        self.fetch(base)
        self.add("--no-track", "-b", branch, str(target), f"origin/{base}")
        self.record(unit, branch, str(target))

    def pr(self, args):
        unit, number = [*args, "", ""][:2]
        target = self.dir / f"{self.name}-{unit}"
        origin = text_of([exe("git"), "-C", self.repo, "remote", "get-url", "origin"])
        done = run(
            [exe("gh"), "pr", "view", number, "-R", origin, "--json", "headRefName"],
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        try:
            branch = json.loads(done.stdout)["headRefName"] if done.returncode == 0 else ""
        except (ValueError, KeyError, TypeError):
            branch = ""
        if not branch:
            raise Stop(1)
        self.fetch(branch)
        owner = self.owner_of(branch)
        if owner:
            self.not_repo(owner, branch)
            print(
                f"branch {branch} is already checked out at {owner}; using that worktree (not stealing it). "
                "Make sure no one else is working there."
            )
            self.catch_up(owner, branch)
            self.record(unit, branch, owner)
            return
        if self.has_branch(branch):
            self.add(str(target), branch)
        else:
            self.add("--track", "-b", branch, str(target), f"origin/{branch}")
        self.catch_up(str(target), branch)
        self.record(unit, branch, str(target))

    def stack(self, args):
        self.need_stack_v2()
        base, pairs = (args[0] if args else ""), args[1:]
        prev, branches = f"origin/{base}", []
        stack_file = self.run_dir / "stack.txt"
        stack_file.write_text("")
        self.fetch(base)
        for pair in pairs:
            unit = pair.split("=")[0]
            branch = pair.split("=", 1)[1] if "=" in pair else pair
            target = str(self.dir / f"{self.name}-{unit}")
            if self.has_branch(branch):
                owner = self.owner_of(branch)
                if owner:
                    self.not_repo(owner, branch)
                    target = owner
                else:
                    self.add(target, branch)
                # a local branch may be behind its pushed copy; build on the newer one or stop
                if self.git("fetch", "-q", "origin", branch, stderr=subprocess.DEVNULL).returncode == 0:
                    self.catch_up(target, branch)
            else:
                self.add("--no-track", "-b", branch, target, prev)
            self.record(unit, branch, target)
            branches.append(branch)
            prev = branch
            with open(stack_file, "a", encoding="utf-8", newline="\n") as out:
                out.write(unit + "\n")
        first = self.path_of(pairs[0].split("=")[0]) if pairs else ""
        if run([exe("gh"), "stack", "init", "--base", base, *branches], cwd=first or None).returncode != 0:
            raise Stop(1)

    def stack_add(self, args):
        self.need_stack_v2()
        unit, branch = [*args, "", ""][:2]
        target = str(self.dir / f"{self.name}-{unit}")
        stack_file = self.run_dir / "stack.txt"
        try:
            lines = stack_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        top = lines[-1] if lines else ""
        if not top:
            stop(USAGE, f"no stack recorded in {stack_file}; create it with the stack mode first")
        top_branch = ([r[1] for r in self.rows() if len(r) >= REG_BRANCH and r[0] == top] or [""])[-1]
        top_path = self.path_of(top)
        if text_of([exe("git"), "-C", top_path, "status", "--porcelain"]):
            stop(1, f"top unit's worktree {top_path} has uncommitted changes; commit first")
        recorded = [r[1] for r in self.rows() if len(r) >= REG_BRANCH and r[0] == unit]
        if recorded[-1:] != [branch] or unit in lines:
            self.add("-b", branch, target, top_branch)
            # recorded first: a failed `gh stack add` must leave a branch that push-branch.py and a rerun accept
            self.record(unit, branch, target)
        if run([exe("gh"), "stack", "add", branch], cwd=top_path).returncode != 0:
            raise Stop(1)
        with open(stack_file, "a", encoding="utf-8", newline="\n") as out:
            out.write(unit + "\n")


def main(argv):
    if len(argv) < MIN_ARGS or not argv[0] or not argv[1] or not Path(argv[0], "team.env").is_file():
        print(__doc__.strip())
        return USAGE
    trees = Worktrees(argv[0], read_env_file(Path(argv[0]) / "team.env"))
    mode, args = argv[1], argv[2:]
    handlers = {
        "new": trees.new,
        "pr": trees.pr,
        "stack": trees.stack,
        "stack-add": trees.stack_add,
    }
    try:
        if mode == "path":
            path = trees.path_of(args[0] if args else "")
            if path:
                print(path)
        elif mode in handlers:
            handlers[mode](args)
        else:
            print(__doc__.strip())
            return USAGE
    except Stop as end:
        return end.code
    return 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main(sys.argv[1:]))
