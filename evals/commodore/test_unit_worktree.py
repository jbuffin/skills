"""Tests for unit-worktree.py: its modes' worktrees and worktrees.tsv rows, and its argument errors."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stack_world import KEEP, LABEL, write_item

from evals.helpers import write_fake

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "unit-worktree.py"


STUB_GH = """\
import json
import os
import sys

args = sys.argv[1:]
if args[:2] == ["extension", "list"]:
    print(f"gh stack\\tgithub/gh-stack\\t{os.environ['GH_STACK_VERSION']}")
elif args[:2] == ["pr", "view"]:
    print(json.dumps({"headRefName": os.environ["GH_HEAD"]}))
elif args[:2] in (["stack", "init"], ["stack", "add"]):
    with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps([os.getcwd(), *args]) + "\\n")
    if args[1] == "add" and os.environ.get("GH_STACK_ADD_FAILS"):
        sys.exit(1)
"""


class UnitWorktreeCase(unittest.TestCase):
    WORKTREES = "worktrees"

    def git(self, *args, cwd):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com"}
        env.update(GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        return subprocess.run(
            ["git", *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8", check=True
        ).stdout.strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.remote, self.repo = root / "remote.git", root / "repo"
        self.run_dir, self.wts = root / "run", root / self.WORKTREES
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=root)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=root)
        self.git("remote", "add", "origin", str(self.remote), cwd=self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.repo)
        self.git("push", "-q", "origin", "main", cwd=self.repo)
        self.base = self.git("rev-parse", "HEAD", cwd=self.repo)
        self.run_dir.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "gh", STUB_GH)
        self.gh_log = root / "gh.log"
        (self.run_dir / "team.env").write_text(f"REPO={self.repo}\nBASE_BRANCH=main\nWORKTREES_DIR={self.wts}\n")

    def unit_worktree(self, *args, stack_version="v0.2.0", head="feat", cwd=None, exported=None):
        env = {
            **{k: v for k, v in os.environ.items() if k not in ("MODE", "STACK_FALLBACK")},
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "GH_STACK_VERSION": stack_version,
            "GH_HEAD": head,
            "GH_LOG": str(self.gh_log),
            **(exported or {}),
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.run_dir), *args],
            env=env,
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )


class NewMode(UnitWorktreeCase):
    def test_new_makes_the_worktree_and_records_a_space_separated_row(self):
        done = self.unit_worktree("new", "u1", "feat")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = self.wts / "run-u1"
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(encoding="utf-8"), f"u1 feat {path}\n")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=path), self.base)
        self.assertEqual(self.git("branch", "--show-current", cwd=path), "feat")

    def test_path_prints_the_recorded_worktree(self):
        self.unit_worktree("new", "u1", "feat")
        done = self.unit_worktree("path", "u1")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, str(self.wts / "run-u1")))


class StackRunCase(UnitWorktreeCase):
    def setUp(self):
        super().setUp()
        # A space, since the recorded inbox directory may hold one.
        self.inbox = self.repo.parent / "inbox dir"

    def team_env(self, *lines, run_dir=None):
        run_dir = run_dir or self.run_dir
        run_dir.mkdir(exist_ok=True)
        settings = [f"REPO={self.repo}", "BASE_BRANCH=main", f"WORKTREES_DIR={self.wts}", *lines]
        (run_dir / "team.env").write_text("".join(f"{line}\n" for line in settings), encoding="utf-8")

    def assertRefused(self, done, unit, branch):
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertIn("stack-add", done.stdout)
        self.assertRegex(done.stdout, r"\bstack\b(?![-\w])")
        self.assertNotIn("stack fallback:", [line[:15] for line in done.stdout.splitlines()])
        self.assertFalse((self.wts / f"run-{unit}").exists())
        self.assertEqual(self.git("branch", "--list", branch, cwd=self.repo), "")
        rows = (self.run_dir / "worktrees.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual([row for row in rows if row.startswith(f"{unit} ")], [])


class NewInAStackRun(StackRunCase):
    def test_it_is_refused_and_nothing_is_fetched_or_made(self):
        item = write_item(self.inbox, "run-q1", answer={"choice": LABEL})
        cases = {
            "no fallback": None,
            "MODE exported as another": {"MODE": "single"},
            "fallback only exported": {"STACK_FALLBACK": str(item)},
        }
        self.team_env("MODE=stack")
        for number, (name, exported) in enumerate(cases.items()):
            with self.subTest(name):
                done = self.unit_worktree("new", f"u{number}", f"feat{number}", exported=exported)
                self.assertRefused(done, f"u{number}", f"feat{number}")
                self.assertFalse((self.repo / ".git" / "FETCH_HEAD").exists())

    def test_a_fallback_that_is_not_approved_is_refused_with_a_reason(self):
        def question(**change):
            return lambda item: item["question"]["questions"][0].update(change)

        yes = {"choice": LABEL}
        cases = {
            "no such item": lambda: self.inbox / "run-q2.json",
            "unanswered": lambda: write_item(self.inbox, "run-q1"),
            "the other option": lambda: write_item(self.inbox, "run-q1", answer={"choice": KEEP}),
            "free text": lambda: write_item(self.inbox, "run-q1", answer={"other": LABEL}),
            "the option and free text": lambda: write_item(
                self.inbox, "run-q1", answer={"choice": LABEL, "other": "only for u2"}
            ),
            "another run's item": lambda: write_item(self.inbox, "other-q1", answer=yes),
            "not a whole number from 1": lambda: write_item(self.inbox, "run-q0", answer=yes),
            "another item's id inside": lambda: write_item(
                self.inbox,
                "run-q1",
                answer=yes,
                item_change=lambda item: item.update(id="run-q2"),
                answer_change=lambda reply: reply.update(id="run-q2"),
            ),
            "the item breaks its schema": lambda: write_item(
                self.inbox, "run-q1", answer=yes, item_change=lambda item: item.pop("title")
            ),
            "the answer breaks its schema": lambda: write_item(
                self.inbox, "run-q1", answer=yes, answer_change=lambda reply: reply.pop("answered")
            ),
            "the answer is another item's": lambda: write_item(
                self.inbox, "run-q1", answer=yes, answer_change=lambda reply: reply.update(id="run-q9")
            ),
            "another question": lambda: write_item(
                self.inbox,
                "run-q1",
                answer=yes,
                item_change=question(id="go-on"),
                answer_change=lambda reply: reply.update(answers={"go-on": yes}),
            ),
            "a multi question": lambda: write_item(self.inbox, "run-q1", answer=yes, item_change=question(multi=True)),
            "a relative path": lambda: write_item(self.inbox, "run-q1", answer=yes).relative_to(self.repo.parent),
        }
        self.team_env("MODE=stack")

        # Without the unit and branch, so only a reason can tell two refusals apart.
        def message(done):
            return re.sub(r"\b(u|feat)\d+\b", r"\1", done.stdout)

        unset = message(self.unit_worktree("new", "u0", "feat0"))
        for number, (name, make) in enumerate(cases.items(), 1):
            with self.subTest(name):
                for old in self.inbox.glob("*.json"):
                    old.unlink()
                self.team_env("MODE=stack", f"STACK_FALLBACK={make()}")
                done = self.unit_worktree("new", f"u{number}", f"feat{number}", cwd=self.repo.parent)
                self.assertRefused(done, f"u{number}", f"feat{number}")
                self.assertNotEqual(message(done), unset)

    def test_an_approved_fallback_says_so_and_makes_the_worktree(self):
        runs = {
            "run": "run-q1",
            "run.v2": "run-v2-q12",
            "r" * 80: "r" * 61 + "-q1",
            "s" * 80: "s" * 60 + "-q10",
        }
        for number, (name, item_id) in enumerate(runs.items()):
            with self.subTest(item_id):
                run_dir = self.repo.parent / name
                item = write_item(self.inbox, item_id, answer={"choice": LABEL})
                self.team_env("MODE=stack", f"STACK_FALLBACK={item}", run_dir=run_dir)
                self.run_dir = run_dir
                done = self.unit_worktree("new", f"u{number}", f"feat{number}")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                said = [line for line in done.stdout.splitlines() if line.startswith("stack fallback:")]
                self.assertEqual(len(said), 1, done.stdout)
                self.assertIn(str(item), said[0])
                path = self.wts / f"{name}-u{number}"
                self.assertEqual(self.git("branch", "--show-current", cwd=path), f"feat{number}")
                self.assertIn(f"u{number} feat{number} {path}", (run_dir / "worktrees.tsv").read_text(encoding="utf-8"))

    def test_the_answers_note_ends_the_fallback_line_on_one_clean_line(self):
        note = "gh stack is broken\r\nuntil\x1b[31m\x07 Monday"
        item = write_item(self.inbox, "run-q1", answer={"choice": LABEL}, note=note)
        self.team_env("MODE=stack", f"STACK_FALLBACK={item}")
        done = self.unit_worktree("new", "u1", "feat")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        # split on the newline alone, so a stray control character stays in the line
        lines = [line for line in done.stdout.split("\n") if line.startswith("stack fallback:")]
        self.assertEqual(len(lines), 1, done.stdout)
        said = lines[0]
        self.assertIn("gh stack is broken", said)
        self.assertTrue(said.endswith("Monday"), said)
        self.assertEqual([c for c in said if not c.isprintable()], [])

    def test_bad_usage_keeps_its_message(self):
        self.team_env("MODE=stack")
        done = self.unit_worktree("new", "u1")
        self.assertEqual((done.returncode, done.stdout.strip()), (5, "usage: new <unit> <branch> [base]"))


class NewOutsideAStackRun(StackRunCase):
    def test_mode_and_the_fallback_change_nothing(self):
        cases = {
            "MODE only exported": ((), {"MODE": "stack"}),
            "another mode with a stale fallback": (("MODE=single", "STACK_FALLBACK=/nowhere/run-q1.json"), None),
        }
        for number, (name, (lines, exported)) in enumerate(cases.items()):
            with self.subTest(name):
                self.team_env(*lines)
                done = self.unit_worktree("new", f"u{number}", f"feat{number}", exported=exported)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(done.stdout, f"unit u{number}: branch feat{number} at {self.wts / f'run-u{number}'}\n")


class StackMode(UnitWorktreeCase):
    def test_an_old_gh_stack_exits_4_and_makes_nothing(self):
        done = self.unit_worktree("stack", "main", "u1=a", stack_version="v0.1.0")
        self.assertEqual(done.returncode, 4)
        self.assertIn("gh-stack 0.1.0 keeps stack tracking per worktree", done.stdout)
        self.assertFalse(self.wts.exists())

    def test_a_new_enough_gh_stack_builds_a_branch_per_unit_and_inits_the_stack(self):
        done = self.unit_worktree("stack", "main", "u1=a", "u2=b")
        self.assertEqual(done.returncode, 0, done.stderr)
        first, second = self.wts / "run-u1", self.wts / "run-u2"
        self.assertEqual(self.git("branch", "--show-current", cwd=first), "a")
        self.assertEqual(self.git("branch", "--show-current", cwd=second), "b")
        self.assertEqual((self.run_dir / "stack.txt").read_text(encoding="utf-8"), "u1\nu2\n")
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(encoding="utf-8"), f"u1 a {first}\nu2 b {second}\n")
        logged = json.loads(self.gh_log.read_text(encoding="utf-8"))
        self.assertEqual(
            (os.path.realpath(logged[0]), logged[1:]),
            (os.path.realpath(first), ["stack", "init", "--base", "main", "a", "b"]),
        )


class PrMode(UnitWorktreeCase):
    def push_branch(self, name, message):
        """Commit on `name` from a throwaway clone and push it; returns the new sha."""
        clone = self.repo.parent / f"clone-{message}"
        self.git("clone", "-q", str(self.remote), str(clone), cwd=self.repo.parent)
        self.git("checkout", "-q", "-B", name, f"origin/{name}" if name in self.pushed else "origin/main", cwd=clone)
        self.git("commit", "-q", "--allow-empty", "-m", message, cwd=clone)
        self.git("push", "-q", "origin", name, cwd=clone)
        self.pushed.add(name)
        return self.git("rev-parse", "HEAD", cwd=clone)

    def setUp(self):
        super().setUp()
        self.pushed = set()

    def test_pr_records_the_pull_requests_head_branch(self):
        sha = self.push_branch("feat", "pr work")
        done = self.unit_worktree("pr", "u1", "7")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = self.wts / "run-u1"
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(encoding="utf-8"), f"u1 feat {path}\n")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=path), sha)

    def test_pr_fast_forwards_a_local_branch_that_is_behind_origin(self):
        self.push_branch("feat", "first")
        self.git("fetch", "-q", "origin", "feat", cwd=self.repo)
        self.git("branch", "feat", "origin/feat", cwd=self.repo)
        newest = self.push_branch("feat", "second")
        done = self.unit_worktree("pr", "u1", "7")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.wts / "run-u1"), newest)


class WorktreePathsWithASpace(UnitWorktreeCase):
    WORKTREES = "work trees"

    def test_path_prints_the_whole_path(self):
        done = self.unit_worktree("new", "u1", "feat")
        self.assertEqual(done.returncode, 0, done.stderr)
        done = self.unit_worktree("path", "u1")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, str(self.wts / "run-u1")))

    def test_pr_reuses_the_worktree_that_already_has_the_branch(self):
        self.git("branch", "feat", cwd=self.repo)
        self.git("push", "-q", "origin", "feat", cwd=self.repo)
        other = self.repo.parent / "other tree"
        self.git("worktree", "add", "-q", str(other), "feat", cwd=self.repo)
        done = self.unit_worktree("pr", "u1", "7")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        path = self.unit_worktree("path", "u1").stdout.strip()
        self.assertEqual(os.path.realpath(path), os.path.realpath(other))

    def test_stack_add_builds_on_the_top_units_worktree(self):
        done = self.unit_worktree("stack", "main", "u1=a")
        self.assertEqual(done.returncode, 0, done.stderr)
        done = self.unit_worktree("stack-add", "u2", "b")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.git("branch", "--show-current", cwd=self.wts / "run-u2"), "b")


class StackAddAfterAFailure(UnitWorktreeCase):
    def setUp(self):
        super().setUp()
        done = self.unit_worktree("stack", "main", "u1=a")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.failed = self.unit_worktree("stack-add", "u2", "b", exported={"GH_STACK_ADD_FAILS": "1"})

    def order(self):
        return (self.run_dir / "stack.txt").read_text(encoding="utf-8")

    def test_the_unit_is_recorded_as_the_runs_own_and_left_out_of_the_stack(self):
        self.assertEqual(self.failed.returncode, 1, self.failed.stdout + self.failed.stderr)
        rows = (self.run_dir / "worktrees.tsv").read_text(encoding="utf-8").splitlines()
        self.assertIn(f"u2 b {self.wts / 'run-u2'}", rows)
        self.assertEqual(self.order(), "u1\n")

    def test_running_it_again_adopts_the_branch_and_adds_the_unit(self):
        done = self.unit_worktree("stack-add", "u2", "b")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.order(), "u1\nu2\n")
        added = [json.loads(line)[1:] for line in self.gh_log.read_text(encoding="utf-8").splitlines()][1:]
        self.assertEqual(added, [["stack", "add", "b"]] * 2)


class GhInTheCurrentFolder(UnitWorktreeCase):
    def test_it_does_not_replace_the_gh_on_path(self):
        # only Windows looks in the current folder first, so this can only fail there
        planted = self.repo.parent / "planted"
        planted.mkdir()
        write_fake(planted, "gh", "raise SystemExit(1)\n")
        done = self.unit_worktree("stack", "main", "u1=a", cwd=planted)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class Usage(UnitWorktreeCase):
    def test_new_without_a_branch_exits_5_and_makes_nothing(self):
        done = self.unit_worktree("new", "u1")
        self.assertEqual(done.returncode, 5)
        self.assertFalse(self.wts.exists())
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(encoding="utf-8"), "")


if __name__ == "__main__":
    unittest.main()
