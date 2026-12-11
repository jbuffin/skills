"""drv runs a driver's <op>.py with the caller's interpreter, else a legacy executable, and returns 9 without either."""

import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

MISSING = 9

PY_OP = """import os, sys
print("py", os.environ.get("TEAMMATE_HARNESS"), sys.executable)
sys.exit(1)
"""
LEGACY_OP = '#!/bin/sh\necho "legacy $TEAMMATE_HARNESS"\nexit 1\n'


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

    def legacy_op(self):
        path = self.driver / "available"
        path.write_text(LEGACY_OP)
        path.chmod(0o755)

    def available(self):
        return self.w.run(self.scripts / "harness-available.py", self.w.team, "fake", ship=None)

    def test_a_py_operation_runs_with_the_callers_interpreter_and_the_teammates_harness(self):
        self.py_op()
        done = self.available()
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(done.out.split(), ["py", "fake", sys.executable])

    def test_a_legacy_executable_runs_when_there_is_no_py_operation(self):
        self.legacy_op()
        done = self.available()
        self.assertEqual((done.code, done.out), (1, "legacy fake\n"), done.text)

    def test_the_py_operation_wins_over_a_legacy_executable(self):
        self.py_op()
        self.legacy_op()
        self.assertTrue(self.available().out.startswith("py "))

    def test_a_missing_operation_returns_9(self):
        sys.path.insert(0, str(self.scripts))
        self.addCleanup(sys.path.remove, str(self.scripts))
        import drv  # noqa: PLC0415

        code, out = drv.run(self.driver, "fake", "available", [str(self.w.team)], capture=True)
        self.assertEqual((code, out), (MISSING, ""))


if __name__ == "__main__":
    unittest.main()
