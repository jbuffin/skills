"""Tests for unit-worktree.py: the new mode's worktree and worktrees.tsv row, and its argument errors."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "unit-worktree.py"


class UnitWorktreeCase(unittest.TestCase):
    def git(self, *args, cwd):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com"}
        env.update(GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        return subprocess.run(
            ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.remote, self.repo = root / "remote.git", root / "repo"
        self.run_dir, self.wts = root / "run", root / "worktrees"
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=root)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=root)
        self.git("remote", "add", "origin", str(self.remote), cwd=self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.repo)
        self.git("push", "-q", "origin", "main", cwd=self.repo)
        self.base = self.git("rev-parse", "HEAD", cwd=self.repo)
        self.run_dir.mkdir()
        (self.run_dir / "team.env").write_text(f"REPO={self.repo}\nBASE_BRANCH=main\nWORKTREES_DIR={self.wts}\n")

    def unit_worktree(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.run_dir), *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )


class NewMode(UnitWorktreeCase):
    def test_new_makes_the_worktree_and_records_a_space_separated_row(self):
        done = self.unit_worktree("new", "u1", "feat")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = self.wts / "run-u1"
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(), f"u1 feat {path}\n")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=path), self.base)
        self.assertEqual(self.git("branch", "--show-current", cwd=path), "feat")

    def test_path_prints_the_recorded_worktree(self):
        self.unit_worktree("new", "u1", "feat")
        done = self.unit_worktree("path", "u1")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, str(self.wts / "run-u1")))


class Usage(UnitWorktreeCase):
    def test_new_without_a_branch_exits_5_and_makes_nothing(self):
        done = self.unit_worktree("new", "u1")
        self.assertEqual(done.returncode, 5)
        self.assertFalse(self.wts.exists())
        self.assertEqual((self.run_dir / "worktrees.tsv").read_text(), "")


if __name__ == "__main__":
    unittest.main()
