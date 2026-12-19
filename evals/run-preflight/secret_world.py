"""Fake secret CLIs, a fake Win32 adapter and a clean environment for the run-preflight script tests."""

import base64
import json
import os
import shlex
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from evals import helpers

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "engineering" / "run-preflight" / "scripts"
USER = "dummy-user"
# Shell metacharacters, so that any interpolation of the value changes it.
VALUE = "dummy val $HOME 'q' \"d\"; `x`"
HIDDEN = "dummy val"

KEYCHAIN = "the keychain is macOS-only"
LINUX = "secret-service, keyctl and systemd-creds are Linux-only"
PASS = "pass needs gpg and a POSIX shell script"
WRITES = "storing needs secret-service, keyctl, systemd-creds or pass, and Windows has none of them"
DETECTS = "Windows detection runs the wincred and dpapi probe and never looks for secret-tool, keyctl or systemd-creds"
# The CLI backends Windows can start here: op's fake is a .exe and bw's an npm .cmd shim; wincred and dpapi have
# test_secret_windows.py.
WINDOWS_CLIS = ("op", "bw")


def posix_only(reason):
    return unittest.skipIf(sys.platform == "win32", reason)


def here(backends):
    """The backends a test loops over on this host."""
    return [b for b in backends if sys.platform != "win32" or b in WINDOWS_CLIS]


# Like the real `security`: items are keyed by service and account, a find without `-a` returns the first match, and
# `-i` runs the command lines read from stdin. `from_stdin` marks those in the log, since they were never on an argv.
FAKE_SECURITY = """\
import json
import os
import shlex
import shutil
import sys


def log(args, from_stdin):
    with open(os.environ["FAKE_LOG"], "a") as fh:
        entry = {"tool": "security", "argv": args, "from_stdin": from_stdin}
        entry["secret_backend"] = os.environ.get("SECRET_BACKEND")
        fh.write(json.dumps(entry) + "\\n")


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

# One fake for every Linux secret CLI; stores are JSON files in FAKE_STORE_DIR, the credential file for systemd-creds.
# FAKE_<TOOL>_MODE: unreachable, error, hang, mangle (alters the stored value), pipe-error (keyctl), no-manager (creds).
FAKE_CLI = """\
import base64
import json
import os
import sys
import time

tool, args = sys.argv[1], sys.argv[2:]
mode = os.environ.get("FAKE_" + tool.upper().replace("-", "_") + "_MODE", "")
state_file = os.path.join(os.environ["FAKE_STORE_DIR"], tool + ".json")
with open(os.environ["FAKE_LOG"], "a") as fh:
    entry = {"tool": tool, "argv": args, "from_stdin": False}
    entry["secret_backend"] = os.environ.get("SECRET_BACKEND")
    fh.write(json.dumps(entry) + "\\n")


def load():
    try:
        with open(state_file) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def save(state):
    with open(state_file, "w") as fh:
        json.dump(state, fh)


def fail(code, message=""):
    if message:
        print(message, file=sys.stderr)
    sys.exit(code)


def stdin_value():
    value = sys.stdin.buffer.read().decode()
    return value + "-mangled" if mode == "mangle" else value


def secret_tool():
    if mode == "unreachable":
        fail(1, "secret-tool: Cannot autolaunch D-Bus without X11 $DISPLAY")
    if mode == "hang":
        time.sleep(20)
        sys.exit(0)
    state = load()
    if len(args) == 3 and args[:2] == ["lookup", "service"]:
        if args[2] not in state:
            sys.exit(1)
        sys.stdout.write(state[args[2]]["value"])
        sys.exit(0)
    if args[:1] == ["store"]:
        if args[1].startswith("--label="):
            label, rest = args[1][8:], args[2:]
        elif args[1] == "--label":
            label, rest = args[2], args[3:]
        else:
            fail(2, "secret-tool: store needs a label")
        if len(rest) != 2 or rest[0] != "service":
            fail(2, "secret-tool: unexpected attributes")
        state[rest[1]] = {"label": label, "value": stdin_value()}
        save(state)
        sys.exit(0)
    fail(2, "secret-tool: unexpected command")


KEY_MISSING = "keyctl_search: Required key not available"


def keyctl():
    if mode == "error":
        fail(1, "keyctl: add_key: Function not implemented")
    state = load()
    cmd = args[0]
    if cmd in ("show", "describe", "list", "rlist", "id"):
        sys.exit(0)
    by_id = {key["id"]: desc for desc, key in state.items()}
    if cmd in ("search", "request2"):
        desc = args[3] if cmd == "search" else args[2]
        if desc not in state:
            german = os.environ.get("LANG", "").startswith("de") and os.environ.get("LC_ALL") != "C"
            fail(1, "keyctl_search: Erforderlicher Schluessel nicht verfuegbar" if german else KEY_MISSING)
        print(state[desc]["id"])
        sys.exit(0)
    if cmd == "padd":
        if args[1] != "user" or args[3] != "@u":
            fail(2, "keyctl: padd belongs in the user keyring")
        key = state.setdefault(args[2], {"id": 100 + len(state), "perm": 0x3F010000})
        key["value"] = stdin_value()
        save(state)
        print(key["id"])
        sys.exit(0)
    if cmd == "setperm":
        if int(args[1]) not in by_id:
            fail(1, "keyctl_setperm: Required key not available")
        state[by_id[int(args[1])]]["perm"] = int(args[2], 0)
        save(state)
        sys.exit(0)
    if cmd == "pipe":
        if mode == "pipe-error":
            fail(1, "keyctl_read_alloc: Permission denied")
        if int(args[1]) not in by_id:
            fail(1, "keyctl_read_alloc: Required key not available")
        sys.stdout.write(state[by_id[int(args[1])]]["value"])
        sys.exit(0)
    fail(2, "keyctl: unexpected command " + cmd)


def systemd_creds():
    flags = [a for a in args if a.startswith("--")]
    rest = [a for a in args if not a.startswith("--")]
    if "--version" in flags:
        version = os.environ.get("FAKE_SYSTEMD_CREDS_VERSION", "256")
        print(f"systemd {version} ({version}.1-1)")
        sys.exit(0)
    if "--user" not in flags:
        fail(2, "systemd-creds: only --user credentials are stored")
    if mode == "no-manager":
        fail(1, "Failed to connect to io.systemd.Credentials: No such file or directory")
    if mode == "error":
        fail(1, "Failed to access the credential store")
    names = [f[7:] for f in flags if f.startswith("--name=")]
    if len(names) != 1:
        fail(2, "systemd-creds: needs --name=")
    if rest == ["encrypt", "-", "-"]:
        stdin_value()
        print("fake-encrypted")
        sys.exit(0)
    if rest[:2] == ["encrypt", "-"] and len(rest) == 3:
        value = stdin_value()
        try:
            fd = os.open(rest[2], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        except OSError as error:
            fail(1, f"Failed to write credential: {error.strerror}")
        with os.fdopen(fd, "w") as fh:
            json.dump({"name": names[0], "blob": base64.b64encode(value.encode()).decode()}, fh)
        sys.exit(0)
    if len(rest) == 3 and rest[0] == "decrypt" and rest[2] == "-":
        try:
            with open(rest[1]) as fh:
                cred = json.load(fh)
        except OSError as error:
            fail(1, f"Failed to read credential: {error.strerror}")
        if cred["name"] != names[0]:
            fail(1, "Credential name does not match")
        sys.stdout.write(base64.b64decode(cred["blob"]).decode())
        sys.exit(0)
    fail(2, "systemd-creds: unexpected command")


def passwords():
    if mode == "error":
        fail(2, "gpg: decryption failed: No secret key")
    state = load()
    if args[:1] == ["insert"] and {"--multiline", "--force"} <= set(args) and len(args) == 4:
        text = stdin_value() if mode != "mangle" else sys.stdin.buffer.read().decode().rstrip("\\n") + "-mangled"
        state[args[-1]] = text
        save(state)
        sys.exit(0)
    if len(args) == 2 and args[0] == "show":
        if args[1] not in state:
            fail(1, f"Error: {args[1]} is not in the password store.")
        sys.stdout.write(state[args[1]])
        sys.exit(0)
    fail(2, "pass: unexpected command")


def one_password():
    if mode == "error":
        fail(1, "[ERROR] you are not signed in")
    state = load()
    if args[:2] == ["item", "get"] and args[3:] == ["--fields", "password", "--reveal"]:
        if args[2] not in state:
            fail(1, "[ERROR] " + args[2] + " is not an item")
        print(state[args[2]])
        sys.exit(0)
    fail(2, "op: unexpected command")


def bitwarden():
    if mode == "error":
        fail(1, "You are not logged in.")
    state = load()
    if len(args) == 3 and args[:2] == ["get", "password"]:
        if args[2] not in state:
            fail(1, "Not found.")
        print(state[args[2]])
        sys.exit(0)
    fail(2, "bw: unexpected command")


{
    "secret-tool": secret_tool,
    "keyctl": keyctl,
    "systemd-creds": systemd_creds,
    "pass": passwords,
    "op": one_password,
    "bw": bitwarden,
}[tool]()
"""

# Stands in for the Win32 calls, 0 meaning success: cred_write returns the Win32 error code, the others (code, data).
# It reads its environment on each call, and keeps credentials in a file since every script run is its own process.
FAKE_WIN = """\
import base64
import json
import os

NOT_FOUND = 1168
NO_LOGON_SESSION = 1312
INVALID_DATA = 13
PREFIX = b"fake-dpapi:"


def _path():
    return os.path.join(os.environ["FAKE_WIN_DIR"], "creds.json")


def _load():
    try:
        with open(_path()) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def _credman_error():
    if os.environ.get("FAKE_WIN_SESSION") == "ssh":
        return NO_LOGON_SESSION
    return int(os.environ.get("FAKE_WIN_CRED_ERROR", "0"))


def _mangle(data):
    return data + b"-mangled" if os.environ.get("FAKE_WIN_MANGLE") else data


def cred_read(target, cred_type):
    error = _credman_error()
    if error:
        return error, b""
    item = _load().get(target)
    if item is None or item["type"] != cred_type:
        return NOT_FOUND, b""
    return 0, base64.b64decode(item["blob"])


def cred_write(target, cred_type, persist, blob):
    error = _credman_error()
    if error:
        return error
    creds = _load()
    blob = base64.b64encode(_mangle(bytes(blob))).decode()
    creds[target] = {"type": cred_type, "persist": persist, "blob": blob}
    with open(_path(), "w") as fh:
        json.dump(creds, fh)
    return 0


def protect(data):
    if os.environ.get("FAKE_WIN_PROTECT_ERROR"):
        return int(os.environ["FAKE_WIN_PROTECT_ERROR"]), b""
    return 0, PREFIX + base64.b64encode(_mangle(bytes(data)))


def unprotect(blob):
    if not blob.startswith(PREFIX):
        return INVALID_DATA, b""
    return 0, base64.b64decode(blob[len(PREFIX) :])
"""

# The stdlib modules come first: some branch on sys.platform at import and fail off Windows.
WIN_SITE = """\
import base64, getpass, importlib.util, json, os, pathlib, shutil, signal, subprocess, sys, tempfile, types

import fake_win

sys.modules["secret_win_adapter"] = fake_win
if os.environ.get("FAKE_WIN_FSIZE"):
    import resource

    limit = int(os.environ["FAKE_WIN_FSIZE"])
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
# shutil.which asks _winapi this on win32, and it was imported before the platform changed.
if getattr(shutil, "_winapi", False) is None:
    shutil._winapi = types.SimpleNamespace(NeedCurrentDirectoryForExePath=lambda name: False)
# Windows has no SIGPIPE.
if hasattr(signal, "SIGPIPE"):
    del signal.SIGPIPE
sys.platform = "win32"
"""

CALLER_KEYS = [
    "LOCALAPPDATA",
    "FAKE_WIN_SESSION",
    "FAKE_WIN_CRED_ERROR",
    "FAKE_WIN_PROTECT_ERROR",
    "FAKE_WIN_MANGLE",
    "FAKE_WIN_FSIZE",
    "LANG",
    "LC_ALL",
    "AGENT_SECRET_BACKEND",
    "AGENT_SECRET_TIMEOUT",
    "AGENT_TEAM_SECRET_BACKEND",
    "SECRET_BACKEND",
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
    "FAKE_SYSTEMD_CREDS_VERSION",
    *(f"FAKE_{tool}_MODE" for tool in ("SECRET_TOOL", "KEYCTL", "SYSTEMD_CREDS", "PASS", "OP", "BW")),
]

TOOL = {
    "keychain": "security",
    "secret-service": "secret-tool",
    "keyctl": "keyctl",
    "systemd-creds": "systemd-creds",
    "pass": "pass",
    "op": "op",
    "bw": "bw",
}


# Runs the fake CLI, then exits before Python can open the script it was handed.
RUN_FAKE = """\
try:
    runpy.run_path({fake!r}, run_name="__main__")
except SystemExit as stop:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(stop.code if isinstance(stop.code, int) else 0)
os._exit(0)
"""

# A copied python.exe runs this before it opens the script named by its first argument, which is op's own first one.
OP_SITE = """\
import os
import runpy
import sys

sys.stdout.reconfigure(newline="\\n")
sys.argv = [{fake!r}, "op", *sys.argv]
"""

# As node.exe it is handed bw.js first, as the shim would hand it to node.
NODE_SITE = """\
import os
import runpy
import sys

sys.stdout.reconfigure(newline="\\n")
if os.path.normcase(sys.argv[0]) != os.path.normcase({script!r}):
    print("node.exe was not handed bw.js but " + repr(sys.argv[0]), file=sys.stderr)
    os._exit(126)
sys.argv = [{fake!r}, "bw", *sys.argv[1:]]
"""

# The shim npm writes for a global install of @bitwarden/cli.
BW_SHIM = (
    "@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\nSETLOCAL\r\nCALL :find_dp0\r\n\r\n"
    'IF EXIST "%dp0%\\node.exe" (\r\n  SET "_prog=%dp0%\\node.exe"\r\n) ELSE (\r\n  SET "_prog=node"\r\n'
    "  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n)\r\n\r\n"
    'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
    '"%dp0%\\node_modules\\@bitwarden\\cli\\build\\bw.js" %*\r\n'
)


def windows_python(folder, exe, site, fake_cli):
    """Make `Scripts/<exe>` under the folder, laid out like a venv so its prefix has a site-packages of its own."""
    scripts = folder / "Scripts"
    scripts.mkdir(parents=True)
    shutil.copy(sys.executable, scripts / exe)
    # PATH holds nothing but the fake bin, so the interpreter's DLLs have to sit beside the copy.
    for dll in Path(sys.executable).parent.glob("*.dll"):
        shutil.copy(dll, scripts)
    (scripts / "pyvenv.cfg").write_text(f"home = {Path(sys.executable).parent}\n", encoding="utf-8")
    packages = folder / "Lib" / "site-packages"
    packages.mkdir(parents=True)
    (packages / "sitecustomize.py").write_text(site + RUN_FAKE.format(fake=str(fake_cli)), encoding="utf-8")
    return scripts


def windows_op(folder, fake_cli):
    windows_python(folder, "op.exe", OP_SITE.format(fake=str(fake_cli)), fake_cli)


def windows_bw(folder, fake_cli):
    """Make `Scripts/bw.cmd` as npm installs it, with a fake node.exe beside it."""
    script = folder / "Scripts" / "node_modules" / "@bitwarden" / "cli" / "build" / "bw.js"
    scripts = windows_python(folder, "node.exe", NODE_SITE.format(script=str(script), fake=str(fake_cli)), fake_cli)
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    (scripts / "bw.cmd").write_bytes(BW_SHIM.encode())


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
        linux = cls.fake_bin / "linux"
        linux.mkdir()
        (linux / "fake_cli.py").write_text(FAKE_CLI)
        cls.shims = {"security": cls.fake_bin / "security"}
        for tool in ("secret-tool", "keyctl", "systemd-creds", "pass", "op", "bw"):
            cli = f"{shlex.quote(sys.executable)} {shlex.quote(str(linux / 'fake_cli.py'))} {tool}"
            write_executable(linux / tool, f'#!/bin/sh\nexec {cli} "$@"\n')
            cls.shims[tool] = linux / tool
        if sys.platform == "win32":
            windows_op(cls.fake_bin / "op", linux / "fake_cli.py")
            windows_bw(cls.fake_bin / "bw", linux / "fake_cli.py")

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
        self.stores = self.root / "stores"
        self.stores.mkdir()
        (self.root / "tmp").mkdir()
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
            FAKE_STORE_DIR=str(self.stores),
            TMPDIR=str(self.root / "tmp"),
        )

    def fake_platform(self, platform):
        """Make every child Python see `platform` as sys.platform."""
        rig = self.root / "platform"
        rig.mkdir(exist_ok=True)
        (rig / "sitecustomize.py").write_text(f"import sys\n\nsys.platform = {platform!r}\n")
        self.env["PYTHONPATH"] = str(rig)

    def fake_windows(self, session="console", backend=None):
        """Make every child Python a win32 one over the fake adapter, with `backend` as the override or none."""
        rig = self.root / "windows"
        rig.mkdir(exist_ok=True)
        (rig / "fake_win.py").write_text(FAKE_WIN)
        (rig / "sitecustomize.py").write_text(WIN_SITE)
        self.env.update(
            PYTHONPATH=str(rig),
            PYTHONDONTWRITEBYTECODE="1",
            FAKE_WIN_DIR=str(rig),
            FAKE_WIN_SESSION=session,
            LOCALAPPDATA=str(self.root / "localappdata"),
        )
        self.env.pop("AGENT_SECRET_BACKEND", None)
        if backend:
            self.env["AGENT_SECRET_BACKEND"] = backend
        # Python only warns when sitecustomize raises, and a script would then reach the real Credential Manager.
        probe = "import sys; sys.exit('secret_win_adapter' not in sys.modules)"
        done = helpers.run_script("-c", probe, capture_output=True, text=True, env=self.env, cwd=self.root, timeout=60)
        self.assertEqual(done.returncode, 0, f"the fake Win32 adapter did not load:\n{done.stderr}")

    def credentials(self):
        """Return the fake Credential Manager's map of target to type, persist and base64 blob."""
        path = self.root / "windows" / "creds.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def dpapi_file(self, service):
        return self.root / "localappdata" / "agent-team" / "creds" / service.replace("/", "_")

    def seed_windows(self, backend, service, value=VALUE):
        """Put an item in the fake, whatever the logon session."""
        data = base64.b64encode(value if isinstance(value, bytes) else value.encode())
        if backend == "wincred":
            creds = self.credentials()
            creds[service] = {"type": 1, "persist": 2, "blob": data.decode()}
            (self.root / "windows" / "creds.json").write_text(json.dumps(creds))
        else:
            path = self.dpapi_file(service)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fake-dpapi:" + data)

    def run_script(self, name, *args, stdin=""):
        return helpers.run_script(
            SCRIPTS / name,
            *args,
            input=stdin,
            capture_output=True,
            text=True,
            env=self.env,
            cwd=self.root,
            timeout=60,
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

    def use(self, *tools):
        """Make PATH the fake bin alone, holding only these CLIs, with no backend named."""
        self.env["PATH"] = str(self.bin)
        self.env.pop("AGENT_SECRET_BACKEND", None)
        for tool in tools:
            if sys.platform != "win32":
                (self.bin / tool).symlink_to(self.shims[tool])
            elif tool in WINDOWS_CLIS:
                self.env["PATH"] += os.pathsep + str(self.fake_bin / tool / "Scripts")

    def pick(self, backend):
        self.use(TOOL[backend])
        self.env["AGENT_SECRET_BACKEND"] = backend

    def tool_calls(self, tool):
        return [c for c in self.calls() if c.get("tool") == tool]

    def creds_dir(self):
        return Path(self.env["XDG_CONFIG_HOME"]) / "agent-team" / "creds"

    def seed(self, backend, service, value=VALUE):
        if backend == "keychain":
            self.put(service, value)
        elif backend == "systemd-creds":
            name = service.replace("/", "_")
            blob = {"name": name, "blob": base64.b64encode(value.encode()).decode()}
            self.creds_dir().mkdir(parents=True, exist_ok=True)
            (self.creds_dir() / name).write_text(json.dumps(blob))
        else:
            state_file = self.stores / (TOOL[backend] + ".json")
            state = json.loads(state_file.read_text()) if state_file.exists() else {}
            if backend == "secret-service":
                state[service] = {"label": service, "value": value}
            elif backend == "keyctl":
                state[service] = {"id": 100 + len(state), "value": value, "perm": 0x3F010000}
            else:
                state[service] = value
            state_file.write_text(json.dumps(state))

    def stored_value(self, backend, service):
        """Return what the fake holds for the service, or None."""
        if backend == "keychain":
            return next((i["value"] for i in self.stored() if i["service"] == service), None)
        if backend == "systemd-creds":
            path = self.creds_dir() / service.replace("/", "_")
            if not path.exists():
                return None
            return base64.b64decode(json.loads(path.read_text())["blob"]).decode()
        state_file = self.stores / (TOOL[backend] + ".json")
        item = (json.loads(state_file.read_text()) if state_file.exists() else {}).get(service)
        return item["value"] if isinstance(item, dict) else item

    def key_record(self, service):
        return json.loads((self.stores / "keyctl.json").read_text())[service]

    def assert_no_plaintext_file(self):
        """No file but a fake's own store holds the value, including temp files."""
        skip = {self.store_file, *self.stores.glob("*.json")}
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink() and path not in skip:
                self.assertNotIn(HIDDEN.encode(), path.read_bytes(), str(path.relative_to(self.root)))
