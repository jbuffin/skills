"""team-preflight.py and advisor-probe.py reach the run harness's driver ops through drv, legacy or .py."""

import shutil
import subprocess
import sys
import tempfile
import unittest

from crew_world import BASE_PATH, World

FAKE_CLAUDE = '#!/bin/sh\n[ "$1" = agents ] && echo "[]"\nexit 0\n'
LEGACY, PYTHON = "legacy executable", "python"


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
        fake = self.bin / "claude"
        fake.write_text(FAKE_CLAUDE)
        fake.chmod(0o755)
        self.w.team_env(lines=["MODE=single", "ADVISOR=none", "MODEL=sonnet"])
        self.w.stub_driver("claude")
        self.driver = self.w.drivers / "claude"
        self.marker = self.w.root / "marker"

    def install_op(self, op, kind, rc=0):
        """Put driver op `op` in the copy as a legacy executable or an `<op>.py`; it logs its args and exits `rc`."""
        # Each form runs alone, or the other form's leftover would satisfy the test.
        (self.driver / op).unlink(missing_ok=True)
        (self.driver / f"{op}.py").unlink(missing_ok=True)
        if kind == LEGACY:
            path = self.driver / op
            path.write_text(f'#!/bin/sh\necho "$TEAMMATE_HARNESS $*" >> "{self.marker}"\nexit {rc}\n')
            path.chmod(0o755)
        else:
            path = self.driver / f"{op}.py"
            path.write_text(
                "import os, sys\n"
                f"line = os.environ['TEAMMATE_HARNESS'] + ' ' + ' '.join(sys.argv[1:])\n"
                f"open({str(self.marker)!r}, 'a').write(line + '\\n')\n"
                f"sys.exit({rc})\n"
            )

    def ran(self):
        return self.marker.read_text().splitlines() if self.marker.exists() else []

    def run_script(self, name, *args):
        env = self.w.env(PATH=f"{self.bin}:{BASE_PATH}", CLAUDECODE="1")
        return self.w.sh([sys.executable, self.w.scripts / name, *args], env=env)


class TestTeamPreflightDriverOp(DriverOpCase):
    def test_the_harnesss_preflight_op_runs_with_the_run_dir_in_both_forms(self):
        for kind in (LEGACY, PYTHON):
            with self.subTest(kind=kind):
                self.marker.unlink(missing_ok=True)
                self.install_op("preflight", kind)
                done = self.run_script("team-preflight.py", self.w.run)
                self.assertEqual(self.ran(), [f"claude {self.w.run}"], done.stdout + done.stderr)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_failing_preflight_op_fails_the_preflight_in_both_forms(self):
        for kind in (LEGACY, PYTHON):
            with self.subTest(kind=kind):
                self.marker.unlink(missing_ok=True)
                self.install_op("preflight", kind, rc=3)
                done = self.run_script("team-preflight.py", self.w.run)
                self.assertEqual(self.ran(), [f"claude {self.w.run}"], done.stdout + done.stderr)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)


class TestAdvisorProbeDriverOp(DriverOpCase):
    def test_the_harnesss_advisor_probe_op_runs_with_the_run_dir_and_model_in_both_forms(self):
        for kind in (LEGACY, PYTHON):
            with self.subTest(kind=kind):
                self.marker.unlink(missing_ok=True)
                self.install_op("advisor-probe", kind)
                done = self.run_script("advisor-probe.py", self.w.run, "sonnet")
                self.assertEqual(self.ran(), [f"claude {self.w.run} sonnet"], done.stdout + done.stderr)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_probe_op_exit_code_is_the_scripts_in_both_forms(self):
        for kind in (LEGACY, PYTHON):
            with self.subTest(kind=kind):
                self.install_op("advisor-probe", kind, rc=4)
                done = self.run_script("advisor-probe.py", self.w.run, "sonnet")
                self.assertEqual(done.returncode, 4, done.stdout + done.stderr)

    def test_the_real_probe_op_path_reports_the_model_when_no_seam_is_set(self):
        self.w.team_env(lines=["MODE=single", "ADVISOR=opus", "MODEL=sonnet"])
        path = self.driver / "advisor-probe"
        path.write_text('#!/bin/sh\necho "ADVISOR ON $2"\n')
        path.chmod(0o755)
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
