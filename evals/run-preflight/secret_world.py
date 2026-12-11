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

# Like the real `security`: items are keyed by service and account, a find without `-a` returns the first match, and
# `-i` runs the command lines read from stdin. `from_stdin` marks those in the log, since they were never on an argv.
FAKE_SECURITY = """\
import json
import os
import shlex
import sys


def log(args, from_stdin):
    with open(os.environ["FAKE_LOG"], "a") as fh:
        fh.write(json.dumps({"argv": args, "from_stdin": from_stdin}) + "\\n")


def option(args, flag):
    return args[args.index(flag) + 1] if flag in args else None


def run(args):
    with open(os.environ["FAKE_STORE"]) as fh:
        store = json.load(fh)
    service, account = option(args, "-s"), option(args, "-a")
    found = [i for i in store if i["service"] == service and account in (None, i["account"])]
    if args[0] == "find-generic-password":
        if not found:
            print("security: The specified item could not be found in the keychain.", file=sys.stderr)
            return 44
        if "-w" in args:
            print(found[0]["value"])
        else:
            print('keychain: "login.keychain-db"')
            print('class: "genp"')
            print("attributes:")
            print('    "acct"<blob>="%s"' % found[0]["account"])
            print('    "svce"<blob>="%s"' % service)
        return 0
    if args[0] != "add-generic-password" or "-X" not in args:
        print("security: unexpected command " + args[0], file=sys.stderr)
        return 2
    if found and "-U" not in args:
        print("security: The specified item already exists in the keychain.", file=sys.stderr)
        return 45
    value = bytes.fromhex(option(args, "-X")).decode()
    if os.environ.get("FAKE_SECURITY_MANGLE"):
        value += "-mangled"
    if found:
        found[0]["value"] = value
        # The real one can serve another item to a service-only find after an update.
        store.remove(found[0])
        store.append(found[0])
    else:
        store.append({"service": service, "account": account, "value": value})
    with open(os.environ["FAKE_STORE"], "w") as fh:
        json.dump(store, fh)
    return 0


args = sys.argv[1:]
log(args, False)
commands = [shlex.split(line) for line in sys.stdin] if args == ["-i"] else [args]
if args == ["-i"]:
    for command in commands:
        log(command, True)
if os.environ.get("FAKE_SECURITY_FAIL"):
    print("security: the request was refused", file=sys.stderr)
    sys.exit(int(os.environ["FAKE_SECURITY_FAIL"]))
status = 0
for command in commands:
    status = run(command)
sys.exit(status)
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
        self.store_file.write_text("[]")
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
        item = {"service": service, "account": account, "value": value}
        self.store_file.write_text(json.dumps([*self.stored(), item]))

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
            if not call["from_stdin"]:
                argv = " ".join(call["argv"])
                self.assertNotIn(HIDDEN, argv)
                self.assertNotIn(VALUE.encode().hex(), argv)
