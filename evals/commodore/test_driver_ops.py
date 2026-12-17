"""team-preflight.py and advisor-probe.py reach the run harness's driver ops through drv."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from crew_world import BASE_PATH, World

from evals.helpers import write_fake

FAKE_CLAUDE = """\
import sys

if sys.argv[1:2] == ["agents"]:
    print("[]")
"""


class DriverOpCase(unittest.TestCase):
    """A copied skills tree whose claude driver is ours, run as the detected harness."""

    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="crew-world-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.w = World(tmp)
        repo = str(self.w.repo)
        subprocess.run(["git", "-C", repo, "init", "-q"], check=True)
        for key, value in (("user.email", "test@example.com"), ("user.name", "Test")):
            subprocess.run(["git", "-C", repo, "config", key, value], check=True)
        self.bin = self.w.root / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "claude", FAKE_CLAUDE)
        self.w.team_env(lines=["MODE=single", "ADVISOR=none", "MODEL=sonnet"])
        self.w.stub_driver("claude")
        self.driver = self.w.drivers / "claude"
        self.marker = self.w.root / "marker"

    def install_op(self, op, rc=0):
        """Put driver op `<op>.py` in the copy; it logs its harness and args and exits `rc`."""
        (self.driver / f"{op}.py").write_text(
            "import os, sys\n"
            f"line = os.environ['TEAMMATE_HARNESS'] + ' ' + ' '.join(sys.argv[1:])\n"
            f"open({str(self.marker)!r}, 'a').write(line + '\\n')\n"
            f"sys.exit({rc})\n"
        )

    def ran(self):
        return self.marker.read_text(encoding="utf-8").splitlines() if self.marker.exists() else []

    def run_script(self, name, *args):
        env = self.w.env(PATH=f"{self.bin}{os.pathsep}{BASE_PATH}", CLAUDECODE="1")
        return self.w.sh([sys.executable, self.w.scripts / name, *args], env=env)


class TestTeamPreflightDriverOp(DriverOpCase):
    def test_the_harnesss_preflight_op_runs_with_the_run_dir(self):
        self.install_op("preflight")
        done = self.run_script("team-preflight.py", self.w.run)
        self.assertEqual(self.ran(), [f"claude {self.w.run}"], done.stdout + done.stderr)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_failing_preflight_op_fails_the_preflight(self):
        self.install_op("preflight", rc=3)
        done = self.run_script("team-preflight.py", self.w.run)
        self.assertEqual(self.ran(), [f"claude {self.w.run}"], done.stdout + done.stderr)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)


class TestExtensionlessDriverOp(DriverOpCase):
    def test_an_extensionless_has_skill_is_never_run(self):
        self.w.stub_driver("claude", has_skill=False)
        self.w.write_member("repo", "reviewer", extra="skills: [a-skill]\n")
        op = self.driver / "has-skill"
        op.write_text(f"#!/bin/sh\ntouch '{self.marker}'\n")
        op.chmod(0o755)
        done = self.run_script("crew.py", "cast", "--run", self.w.run)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertFalse(self.marker.exists())


class TestAdvisorProbeDriverOp(DriverOpCase):
    def test_the_harnesss_advisor_probe_op_runs_with_the_run_dir_and_model(self):
        self.install_op("advisor-probe")
        done = self.run_script("advisor-probe.py", self.w.run, "sonnet")
        self.assertEqual(self.ran(), [f"claude {self.w.run} sonnet"], done.stdout + done.stderr)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_probe_op_exit_code_is_the_scripts(self):
        self.install_op("advisor-probe", rc=4)
        done = self.run_script("advisor-probe.py", self.w.run, "sonnet")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)

    def test_the_real_probe_op_path_reports_the_model_when_no_seam_is_set(self):
        self.w.team_env(lines=["MODE=single", "ADVISOR=opus", "MODEL=sonnet"])
        (self.driver / "advisor-probe.py").write_text("import sys\nprint('ADVISOR ON ' + sys.argv[2])\n")
        done = self.run_script("team-preflight.py", self.w.run)
        self.assertIn("OK    advisor on for sonnet", done.stdout, done.stdout + done.stderr)

    def test_a_harness_without_the_op_prints_na_and_exits_zero_in_silence(self):
        done = self.run_script("advisor-probe.py", self.w.run, "sonnet")
        self.assertEqual(done.stdout, "ADVISOR n/a (claude)\n")
        self.assertEqual(done.stderr, "")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.ran(), [])


if __name__ == "__main__":
    unittest.main()
