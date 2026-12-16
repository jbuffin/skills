"""Tests for the eval helpers: launching a script under test, faking a CLI and skipping a module on Windows."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evals.helpers import run_script, skip_on_windows, write_fake

# A name no machine has, so a lookup that misses the fake can't run a real tool instead.
FAKE_NAME = "eval-helpers-probe-cli"

# The shebang names no interpreter, so the script only starts if its launcher never reads it.
PROBE_SCRIPT = """#!/nonexistent/python3
import json, os, sys

seen = {
    "args": sys.argv[1:],
    "stdin": sys.stdin.read(),
    "env": os.environ.get("EVAL_HELPERS_PROBE"),
    "cwd": os.getcwd(),
    "python": sys.executable,
}
print(json.dumps(seen))
sys.exit(3)
"""

FAKE_SOURCE = """import json, sys

with open({log!r}, "w", encoding="utf-8") as log:
    json.dump({{"args": sys.argv[1:], "stdin": sys.stdin.read()}}, log)
sys.exit(7)
"""


def temp_dir(testcase):
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name).resolve()


class RunScript(unittest.TestCase):
    def test_runs_the_script_with_this_interpreter_and_passes_everything_through(self):
        root = temp_dir(self) / "with space"
        root.mkdir()
        script = root / "probe.py"
        script.write_text(PROBE_SCRIPT, encoding="utf-8")
        cwd = root / "cwd"
        cwd.mkdir()

        proc = run_script(
            script,
            "one",
            "two words",
            input="from stdin",
            env={**os.environ, "EVAL_HELPERS_PROBE": "from env"},
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=60,
        )

        self.assertEqual(proc.returncode, 3, proc.stderr)
        seen = json.loads(proc.stdout)
        self.assertEqual(seen["args"], ["one", "two words"])
        self.assertEqual(seen["stdin"], "from stdin")
        self.assertEqual(seen["env"], "from env")
        self.assertEqual(Path(seen["cwd"]).resolve(), cwd.resolve())
        self.assertEqual(os.path.realpath(seen["python"]), os.path.realpath(sys.executable))


class Fake(unittest.TestCase):
    def fake(self):
        # No space in this path: cmd /c strips the outer quotes of a line that starts with one and has more.
        root = temp_dir(self)
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "call.json"
        write_fake(self.bin, FAKE_NAME, FAKE_SOURCE.format(log=str(self.log)))

    def call(self, executable):
        proc = subprocess.run(
            [executable, "one", "two words"],
            input="from stdin",
            env={**os.environ, "PATH": str(self.bin)},
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 7, proc.stderr)
        seen = json.loads(self.log.read_text(encoding="utf-8"))
        self.assertEqual(seen, {"args": ["one", "two words"], "stdin": "from stdin"})

    def test_a_fake_found_by_name_on_path_gets_the_call_and_sets_the_exit_code(self):
        self.fake()
        # Windows' CreateProcess ignores PATHEXT, so a bare name never reaches a .cmd without this lookup.
        found = shutil.which(FAKE_NAME, path=str(self.bin))
        self.assertIsNotNone(found)
        self.call(found)

    def test_a_cmd_form_is_written_too(self):
        self.fake()
        self.assertTrue((self.bin / f"{FAKE_NAME}.cmd").is_file())

    @unittest.skipUnless(sys.platform == "win32", "only Windows runs a .cmd")
    def test_the_cmd_form_runs(self):
        self.fake()
        self.call(str(self.bin / f"{FAKE_NAME}.cmd"))


class SkipOnWindows(unittest.TestCase):
    def test_skips_on_windows_with_the_reason(self):
        with mock.patch.object(sys, "platform", "win32"), self.assertRaises(unittest.SkipTest) as skipped:
            skip_on_windows("not ported yet")
        self.assertEqual(str(skipped.exception), "not ported yet")

    def test_does_nothing_elsewhere(self):
        for platform in ("linux", "darwin"):
            with self.subTest(platform), mock.patch.object(sys, "platform", platform):
                try:
                    skip_on_windows("not ported yet")
                except unittest.SkipTest:
                    self.fail(f"skipped on {platform}")


if __name__ == "__main__":
    unittest.main()
