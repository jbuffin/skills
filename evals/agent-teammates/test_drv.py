"""drv runs a driver's <op>.py with the caller's interpreter, and returns 9 without one, whatever else is there."""

import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #299, #303, #304, #305")

MISSING = 9

PY_OP = """import os, sys
print("py", os.environ.get("TEAMMATE_HARNESS"), sys.executable)
sys.exit(1)
"""
EXECUTABLE_OP = '#!/bin/sh\necho "executable $TEAMMATE_HARNESS"\nexit 1\n'


class DrvCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.scripts = self.w.root / "scripts"
        shutil.copytree(SCRIPTS, self.scripts, ignore=shutil.ignore_patterns("__pycache__"))
        self.driver = self.scripts / "drivers" / "fake"
        self.driver.mkdir()
        (self.driver / "driver.env").write_text("LIVE_MESSAGING=0\nSEND=script\n")

    def py_op(self):
        (self.driver / "available.py").write_text(PY_OP)

    def executable_op(self):
        path = self.driver / "available"
        path.write_text(EXECUTABLE_OP)
        path.chmod(0o755)

    def available(self):
        return self.w.run(self.scripts / "harness-available.py", self.w.team, "fake", ship=None)

    def test_a_py_operation_runs_with_the_callers_interpreter_and_the_teammates_harness(self):
        self.py_op()
        self.executable_op()
        done = self.available()
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(done.out.split(), ["py", "fake", sys.executable])

    def drv(self):
        sys.path.insert(0, str(self.scripts))
        self.addCleanup(sys.path.remove, str(self.scripts))
        import drv  # noqa: PLC0415

        return drv

    def test_an_executable_without_a_py_file_is_no_operation(self):
        self.executable_op()
        drv = self.drv()
        self.assertIsNone(drv.command(self.driver, "available"))
        code, out = drv.run(self.driver, "fake", "available", [str(self.w.team)], capture=True)
        self.assertEqual((code, out), (MISSING, ""))

    def test_a_missing_operation_returns_9(self):
        drv = self.drv()
        code, out = drv.run(self.driver, "fake", "available", [str(self.w.team)], capture=True)
        self.assertEqual((code, out), (MISSING, ""))


if __name__ == "__main__":
    unittest.main()
