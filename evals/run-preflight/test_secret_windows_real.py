"""Store and run round trips through the real Windows secret backends."""

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from secret_world import CALLER_KEYS, SCRIPTS, VALUE

CHILD = "import os, sys; sys.exit(0 if os.environ.get('DEMO_TOKEN') == os.environ['EXPECTED'] else 9)"


def delete_credential(target):
    ctypes.WinDLL("advapi32").CredDeleteW(ctypes.c_wchar_p(target), 1, 0)


@unittest.skipUnless(sys.platform == "win32", "needs real Windows")
class TestRealRoundTrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if k not in CALLER_KEYS or k == "LOCALAPPDATA"}
        self.env["EXPECTED"] = VALUE
        self.service = f"agent-team/test-{uuid.uuid4().hex}/token"

    def script(self, name, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *args],
            # Bytes, since text mode would send CRLF on Windows.
            input=stdin.encode(),
            capture_output=True,
            env=self.env,
            cwd=self.root,
            timeout=60,
            check=False,
        )

    def assert_round_trip(self):
        stored = self.script("secret-store.py", self.service, stdin=VALUE + "\n")
        self.assertEqual(stored.returncode, 0, stored.stderr.decode(errors="replace"))
        ran = self.script("secret-run.py", self.service, "DEMO_TOKEN", "--", sys.executable, "-c", CHILD)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode(errors="replace"))

    def test_wincred(self):
        if self.script("secret-backend.py").stdout.strip() == b"dpapi":
            self.skipTest("this logon session can't reach Credential Manager")
        self.env["AGENT_SECRET_BACKEND"] = "wincred"
        self.addCleanup(delete_credential, self.service)
        self.assert_round_trip()

    def test_dpapi(self):
        self.env["AGENT_SECRET_BACKEND"] = "dpapi"
        # A temporary directory, so cleanup removes the file it made.
        self.env["LOCALAPPDATA"] = str(self.root / "localappdata")
        self.assert_round_trip()


if __name__ == "__main__":
    unittest.main()
