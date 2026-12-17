"""Tests for the scripts a feedback round calls: state-set.py's round keys and push-branch.py's lease."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evals.helpers import write_fake

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = REPO / "skills" / "engineering" / "commodore" / "scripts"


class StateSetFeedbackKeys(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "repo").mkdir()
        self.env = {**os.environ, "HARNESS": "claude", "AGENT_TEAMS_DIR": str(root / "teams")}
        subprocess.run(
            [sys.executable, str(SCRIPTS / "team-init.py"), "seed", str(root / "repo")],
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        self.run_dir = root / "teams" / "seed"

    def set_mode(self, *pairs):
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / "state-set.py"), str(self.run_dir), "mode", "--set", *pairs],
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""), pairs)
        return (self.run_dir / "state.md").read_text(encoding="utf-8")

    def test_a_round_opens_then_closes_with_the_result_in_one_call(self):
        text = self.set_mode("feedback round=2", "feedback status=open")
        self.assertRegex(text, r"feedback round\W+2\b")
        self.assertRegex(text, r"feedback status\W+open\b")
        text = self.set_mode("feedback status=closed", "result=done")
        self.assertRegex(text, r"feedback status\W+closed\b")
        self.assertNotRegex(text, r"feedback status\W+open\b")
        self.assertRegex(text, r"result\W+done\b")


class PushBranchCase(unittest.TestCase):
    WORK = "work"

    def git(self, *args, cwd):
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8", check=True).stdout.strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.remote, self.work, self.run = root / "remote.git", root / self.WORK, root / "run"
        self.git("init", "-q", "--bare", str(self.remote), cwd=root)
        self.git("init", "-q", "-b", "b", str(self.work), cwd=root)
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            self.git("config", k, v, cwd=self.work)
        self.git("remote", "add", "origin", str(self.remote), cwd=self.work)
        self.git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.work)
        self.git("push", "-q", "origin", "b", cwd=self.work)
        self.pushed = self.git("rev-parse", "HEAD", cwd=self.work)
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "one, rewritten", cwd=self.work)
        self.run.mkdir()
        (self.run / "team.env").write_text("")
        (self.run / "worktrees.tsv").write_text(f"u1\tb\t{self.work}\n")

    def push(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "push-branch.py"), str(self.run), "b", *extra],
            capture_output=True,
            encoding="utf-8",
            check=False,
        ).returncode


class PushBranchFromAPlantedCheckout(PushBranchCase):
    def test_a_git_in_the_current_folder_is_not_run(self):
        planted = self.work.parent / "planted"
        planted.mkdir()
        ran = planted / "ran"
        write_fake(planted, "git", f"open({str(ran)!r}, 'w').close()\n")
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / "push-branch.py"), str(self.run), "b", self.pushed],
            cwd=planted,
            env={**os.environ, "PATH": f".{os.pathsep}{os.environ['PATH']}"},
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertFalse(ran.exists())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-parse", "b", cwd=self.remote), self.git("rev-parse", "HEAD", cwd=self.work))


class PushBranchLease(PushBranchCase):
    """push-branch.py with an expected sha pushes only while the remote branch is still at that sha."""

    def test_a_stale_expected_sha_refuses_the_push(self):
        self.assertEqual(self.push("0" * 40), 1)
        self.assertEqual(self.git("rev-parse", "b", cwd=self.remote), self.pushed)

    def test_the_recorded_head_lets_the_push_through(self):
        self.assertEqual(self.push(self.pushed), 0)
        self.assertEqual(self.git("rev-parse", "b", cwd=self.remote), self.git("rev-parse", "HEAD", cwd=self.work))

    def test_a_malformed_sha_is_refused(self):
        self.assertEqual(self.push("HEAD"), 5)


class PushBranchFromAPathWithASpace(PushBranchCase):
    WORK = "work tree"

    def test_the_branch_is_pushed(self):
        self.assertEqual(self.push(self.pushed), 0)
        self.assertEqual(self.git("rev-parse", "b", cwd=self.remote), self.git("rev-parse", "HEAD", cwd=self.work))


if __name__ == "__main__":
    unittest.main()
