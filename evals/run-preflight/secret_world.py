"""A fake `security` on PATH and a clean environment for the run-preflight script tests."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "engineering" / "run-preflight" / "scripts"
USER = "dummy-user"
# Shell metacharacters, so that any interpolation of the value changes it.
VALUE = "dummy val $HOME 'q' \"d\"; `x`"
HIDDEN = "dummy val"

# Like the real `security`, `add ... -w` asks for the value twice, on the controlling terminal if there is one, and
# stores an empty one when it gets one line.
FAKE_SECURITY = """\
import json
import os
import sys

args = sys.argv[1:]
data = ""
if args[:1] == ["add-generic-password"]:
    try:
        with open("/dev/tty") as tty:
            data = tty.readline() + tty.readline()
    except OSError:
        data = sys.stdin.read()
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"argv": args, "stdin": data}) + "\\n")
if os.environ.get("FAKE_SECURITY_FAIL"):
    print("security: the request was refused", file=sys.stderr)
    sys.exit(int(os.environ["FAKE_SECURITY_FAIL"]))
with open(os.environ["FAKE_STORE"]) as fh:
    store = json.load(fh)
service = args[args.index("-s") + 1]
if args[0] == "find-generic-password":
    account = args[args.index("-a") + 1] if "-a" in args else None
    if service not in store or account not in (None, store[service]["account"]):
        print("security: The specified item could not be found in the keychain.", file=sys.stderr)
        sys.exit(44)
    print(store[service]["value"] if "-w" in args else 'keychain: "login.keychain-db"')
elif args[0] == "add-generic-password":
    if args[-1] != "-w":
        sys.exit("security: expected -w last, with the value on stdin")
    if service in store and "-U" not in args:
        print("security: The specified item already exists in the keychain.", file=sys.stderr)
        sys.exit(45)
    lines = data.split("\\n")
    value = lines[0] if len(lines) > 2 else ""
    if os.environ.get("FAKE_SECURITY_MANGLE"):
        value += "-mangled"
    store[service] = {"value": value, "account": args[args.index("-a") + 1]}
    with open(os.environ["FAKE_STORE"], "w") as fh:
        json.dump(store, fh)
else:
    sys.exit("security: unknown command " + args[0])
"""

CALLER_KEYS = [
    "AGENT_SECRET_BACKEND",
    "BASE_BRANCH",
    "BRANCH_PREFIX",
    "CI_WORKFLOW",
    "MODE",
    "REPO",
    "REQUIRED_TOOLS",
    "SCAN_DIR",
    "SECRETS",
    "TARGET_URL",
    "WORKTREE",
    "FAKE_SECURITY_FAIL",
    "FAKE_SECURITY_MANGLE",
]


def write_executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


class SecretCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.fake_bin = Path(tmp.name).resolve()
        fake = cls.fake_bin / "fake_security.py"
        fake.write_text(FAKE_SECURITY)
        command = f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))}"
        write_executable(cls.fake_bin / "security", f'#!/bin/sh\nexec {command} "$@"\n')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        home = self.root / "home"
        home.mkdir()
        self.store_file = self.root / "store.json"
        self.store_file.write_text("{}")
        self.log_file = self.root / "security.log"
        self.log_file.write_text("")
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k not in CALLER_KEYS and not k.startswith("GIT_") and not k.lower().endswith("_proxy")
        }
        self.env.update(
            PATH=os.pathsep.join([str(self.bin), str(self.fake_bin), os.environ["PATH"]]),
            HOME=str(home),
            XDG_CONFIG_HOME=str(home),
            GIT_CONFIG_NOSYSTEM="1",
            LOGNAME=USER,
            USER=USER,
            AGENT_SECRET_BACKEND="keychain",
            FAKE_STORE=str(self.store_file),
            FAKE_LOG=str(self.log_file),
        )

    def run_script(self, name, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *args],
            input=stdin,
            capture_output=True,
            text=True,
            env=self.env,
            cwd=self.root,
            timeout=60,
            check=False,
        )

    def put(self, service, value, account=USER):
        store = self.stored()
        store[service] = {"value": value, "account": account}
        self.store_file.write_text(json.dumps(store))

    def stored(self):
        return json.loads(self.store_file.read_text())

    def calls(self, command=None):
        calls = [json.loads(line) for line in self.log_file.read_text().splitlines()]
        return [c for c in calls if command is None or c["argv"][0] == command]

    def assert_exit(self, done, code):
        self.assertEqual(done.returncode, code, f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}")

    def assert_hidden(self, done):
        self.assertNotIn(HIDDEN, done.stdout)
        self.assertNotIn(HIDDEN, done.stderr)
        for call in self.calls():
            self.assertNotIn(HIDDEN, " ".join(call["argv"]))
