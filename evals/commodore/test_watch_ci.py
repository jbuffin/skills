"""Tests for watch-ci.py: its exit codes and the log it keeps when a CI run fails."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evals.helpers import write_fake

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "watch-ci.py"

BRANCH = "feat"
WORKFLOW = "ci.yml"
RUN_ID = 4242

STUB_GH = """\
import os
import sys
from pathlib import Path


def cat(name):
    sys.stdout.buffer.write(Path(os.environ[name]).read_bytes())


args = sys.argv[1:]
if args[:2] == ["run", "list"]:
    cat("GH_RUNS")
elif args[:2] == ["run", "watch"]:
    sys.exit(int(os.environ["GH_WATCH_RC"]))
elif args[:2] == ["run", "view"]:
    cat("GH_LOG_FAILED" if "--log-failed" in args else "GH_VIEW")
"""


class WatchCiCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "gh", STUB_GH)
        self.repo = self.tmp / "repo"
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        (self.run_dir / "team.env").write_text(f"REPO={self.repo}\nCI_WORKFLOW={WORKFLOW}\n")
        self.git("init", "-q", "-b", BRANCH, str(self.repo))
        self.git(
            "-C",
            str(self.repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "one",
        )
        self.sha = self.git("-C", str(self.repo), "rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.run(["git", *args], capture_output=True, encoding="utf-8", check=True).stdout.strip()

    def stub(self, runs, *, watch_rc=0, view=None, log_failed=""):
        (self.tmp / "runs.json").write_text(json.dumps(runs))
        (self.tmp / "view.json").write_text(json.dumps(view or {"conclusion": "success", "jobs": []}))
        (self.tmp / "failed.log").write_text(log_failed)
        return {
            "GH_RUNS": str(self.tmp / "runs.json"),
            "GH_VIEW": str(self.tmp / "view.json"),
            "GH_LOG_FAILED": str(self.tmp / "failed.log"),
            "GH_WATCH_RC": str(watch_rc),
        }

    def watch(self, *args, extra=None):
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "WATCH_CI_INTERVAL": "0",
            **(extra or {}),
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def watch_branch(self, branch=BRANCH, **extra):
        return self.watch(str(self.run_dir), branch, extra=extra)


class Usage(WatchCiCase):
    def test_no_arguments_exits_5(self):
        self.assertEqual(self.watch().returncode, 5)

    def test_missing_branch_exits_5(self):
        self.assertEqual(self.watch(str(self.run_dir)).returncode, 5)

    def test_run_dir_without_team_env_exits_5(self):
        (self.run_dir / "team.env").unlink()
        self.assertEqual(self.watch(str(self.run_dir), BRANCH).returncode, 5)

    def test_unknown_branch_exits_1(self):
        done = self.watch_branch("no-such-branch", **self.stub([]))
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"branch no-such-branch not found in {self.repo}", done.stdout)


class BranchName(WatchCiCase):
    def test_a_name_a_cmd_shim_would_read_as_a_command_exits_5(self):
        subprocess.run(["git", "-C", str(self.repo), "branch", "a&b"], check=True)
        done = self.watch_branch("a&b", **self.stub([]))
        self.assertEqual(done.returncode, 5, done.stdout)


class Outcome(WatchCiCase):
    def runs(self, sha=None):
        return [{"databaseId": RUN_ID, "headSha": sha or self.sha}]

    def test_no_run_for_the_head_sha_exits_1(self):
        done = self.watch_branch(**self.stub(self.runs(sha="0" * 40)))
        self.assertEqual(done.returncode, 1)
        self.assertIn(self.sha, done.stdout)

    def test_a_green_run_prints_its_conclusion_and_exits_0(self):
        view = {"conclusion": "success", "jobs": [{"name": "build", "conclusion": "success"}]}
        done = self.watch_branch(**self.stub(self.runs(), view=view))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), ["success | build: success"])

    def test_a_red_run_keeps_its_failing_log_and_exits_1(self):
        view = {"conclusion": "failure", "jobs": [{"name": "build", "conclusion": "failure"}]}
        log = "build\tTest\t2026-12-11T10:00:00.0000000Z AssertionError: boom\n"
        env = self.stub(self.runs(), watch_rc=1, view=view, log_failed=log)
        done = self.watch_branch(**env)
        self.assertEqual(done.returncode, 1)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[0], "failure | build: failure")
        kept = self.run_dir / f"ci-{BRANCH}-{self.sha[:7]}.log"
        self.assertEqual(lines[1], f"failed log: {kept}")
        self.assertTrue(kept.is_file())
        self.assertEqual(lines[2:], ["AssertionError: boom"])


if __name__ == "__main__":
    unittest.main()
