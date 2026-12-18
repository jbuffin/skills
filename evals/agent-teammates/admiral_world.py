"""A temp world for the agent-teammates driver tests: fake harness CLIs on PATH, a team dir and a scratch HOME."""

import contextlib
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from evals.helpers import write_fake

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = REPO / "skills" / "engineering" / "agent-teammates" / "scripts"
ADMIRAL_DRIVER = SCRIPTS / "drivers" / "admiral"
CLAUDE_DRIVER = SCRIPTS / "drivers" / "claude"
COPILOT_DRIVER = SCRIPTS / "drivers" / "copilot"

SHIP = "heather-hull"

BREAKAWAY_PROBE = """
import subprocess, sys
try:
    subprocess.Popen([sys.executable, "-c", "pass"], creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB).wait()
except PermissionError as refused:
    sys.exit(0 if refused.winerror == 5 else 1)
sys.exit(1)
"""

# where this process's own Job Object refuses breakaway, as a CI runner's does, a live turn can only say NO_BG
needs_breakaway = unittest.skipUnless(
    sys.platform != "win32" or subprocess.run([sys.executable, "-c", BREAKAWAY_PROBE], check=False).returncode != 0,
    "a live turn needs a Job Object that lets a child break away, and this one refuses",
)

# `admiral crew` with no arguments prints its usage on stderr and exits 2.
USAGE_NEW = (
    (
        "admiral: usage: admiral crew launch --name <name> --dir <dir> [--harness <h>] [--ship <ship>]"
        " [--role <role>] [--member <member>] [--arg <value>]... -- <prompt>\n"
    )
    + """       admiral crew send <name> [text] [--ship <ship>]   (text from stdin without an argument)
       admiral crew list [--json] [--ship <ship>]
       admiral crew close <name> [--ship <ship>]
"""
)
# v0.3.0 has no --arg.
USAGE_OLD = USAGE_NEW.replace(" [--arg <value>]...", "")
# An Admiral that has --arg but not --member.
USAGE_NO_MEMBER = USAGE_NEW.replace(" [--member <member>]", "")

FAKE_ADMIRAL = """#!{python}
import json, os, sys
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
def read(name, default=""):
    try:
        return open(os.path.join(ctl, name)).read()
    except OSError:
        return default
args = sys.argv[1:]
stdin = ""
if args[:2] == ["crew", "send"]:
    stdin = sys.stdin.read()
with open(os.path.join(ctl, "admiral.log"), "a") as log:
    log.write(json.dumps({{"argv": args, "stdin": stdin}}) + "\\n")
if args == ["--version"]:
    print("admiral 0.4.0-dev")
    sys.exit(0)
if args[:1] == ["ships"]:
    # NAME SESSION FLEET HARNESS STATUS REPO, tab-separated
    sys.stdout.write(read("ships.txt"))
    sys.exit(int(read("ships.rc", "0") or 0))
if args == ["crew"]:
    sys.stderr.write(read("usage.txt"))
    sys.exit(2)
if args[:2] == ["crew", "list"]:
    out = read("list.json", "[]")
    seq = json.loads(read("list.seq", "null"))
    if seq:
        # the nth `crew list` prints the nth listing, then the last one again
        n = int(read("list.count", "0") or 0)
        with open(os.path.join(ctl, "list.count"), "w") as count:
            count.write(str(n + 1))
        out = json.dumps(seq[min(n, len(seq) - 1)])
    sys.stdout.write(out)
    sys.stderr.write(read("list.msg"))
    sys.exit(int(read("list.rc", "0") or 0))
if args[:2] == ["crew", "launch"] and args[args.index("--harness") + 1] == "claude":
    for flag, value in zip(args[: args.index("--")], args[1:]):
        if flag == "--arg" and (value == "--settings" or value.startswith("--settings=")):
            sys.stderr.write(
                'admiral: --arg "%s" is refused: it would override or disable the Admiral hooks,'
                " run a subcommand or leave this machine\\n" % value
            )
            sys.exit(1)
if args[:2] in (["crew", "launch"], ["crew", "send"], ["crew", "close"]):
    sub = args[1]
    sys.stderr.write(read(sub + ".msg"))
    sys.exit(int(read(sub + ".rc", "0") or 0))
sys.stderr.write("fake admiral: unexpected call\\n")
sys.exit(64)
"""

# ctl/claude-logged-out: only a CLAUDE_CODE_OAUTH_TOKEN equal to ctl/claude-token logs in; the log says if it did.
# ctl/claude-daemon: what `claude daemon status` prints; ctl/claude-login-dir: the one CLAUDE_CONFIG_DIR logged in.

# ctl/claude-agents[-all].json and .rc: what `agents --json` (--all) prints and exits with; claude-bg.rc: `--bg`'s exit.
# `--bg --resume <--all sessionId>` alone lists that row live (claude-resume-as renames it, "-" hides it); else a copy.
FAKE_CLAUDE = """#!{python}
import json, os, sys
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
def read(name, default=None):
    try:
        return open(os.path.join(ctl, name)).read()
    except OSError:
        return default
args = sys.argv[1:]
if args == ["--version"]:
    print("2.1.336 (Claude Code)")
    sys.exit(0)
token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
with_token = token is not None and token == read("claude-token")
with open(os.path.join(ctl, "claude.log"), "a") as log:
    entry = {{"argv": args, "stdin": "", "config": os.environ.get("CLAUDE_CONFIG_DIR"), "token": with_token}}
    entry["cwd"] = os.getcwd()
    entry["bare_backend"] = os.environ.get("SECRET_BACKEND")
    log.write(json.dumps(entry) + "\\n")
if args[:2] == ["auth", "status"]:
    logged_in = read("claude-logged-out") is None or with_token
    if read("claude-login-dir") is not None:
        logged_in = os.environ.get("CLAUDE_CONFIG_DIR") == read("claude-login-dir")
    print(json.dumps({{"loggedIn": logged_in}}))
    sys.exit(0 if logged_in else 1)
if args[:2] == ["daemon", "status"]:
    print(read("claude-daemon", "not running"))
    sys.exit(0)
if args[:2] == ["agents", "--json"] or args[:1] == ["agents"]:
    try:
        rc = int(open(os.path.join(ctl, "claude-agents-all.rc" if "--all" in args else "claude-agents.rc")).read() or 0)
    except OSError:
        rc = 0
    if rc == 0:
        print(read("claude-agents-all.json" if "--all" in args else "claude-agents.json", "[]"))
    sys.exit(rc)
if "--bg" in args:
    bg_rc = int((read("claude-bg.rc", "0") or "0").strip())
    if bg_rc:
        sys.stderr.write("claude: the background session could not start\\n")
        sys.exit(bg_rc)
    if "--resume" in args:
        wanted = args[args.index("--resume") + 1]
        try:
            rows = json.loads(read("claude-agents-all.json", "[]"))
        except ValueError:
            rows = []
        row = next((r for r in rows if r.get("sessionId") == wanted), None)
        flagged = [a for a in args if a.startswith("-") and a not in ("--bg", "--resume")]
        if row is None or flagged or read("claude-resume-unknown") is not None:
            print("backgrounded \\u00b7 stray-session \\u00b7 unnamed")
            sys.exit(0)
        listed_as = read("claude-resume-as", row["name"])
        if listed_as != "-":
            live = json.loads(read("claude-agents.json", "[]"))
            live.append(dict(row, name=listed_as, state="working"))
            open(os.path.join(ctl, "claude-agents.json"), "w").write(json.dumps(live))
        print("backgrounded \\u00b7 " + row["id"] + " \\u00b7 " + row["name"])
        sys.exit(0)
    name = args[args.index("-n") + 1] if "-n" in args else "unnamed"
    print("backgrounded \\u00b7 fake-claude-id \\u00b7 " + name)
sys.exit(0)
"""

# ctl/keychain.json maps a service to its value, for run-preflight's secret-run.py.
FAKE_SECURITY = """#!{python}
import json, os, sys
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
args = sys.argv[1:]
try:
    items = json.load(open(os.path.join(ctl, "keychain.json")))
except OSError:
    items = {{}}
service = args[args.index("-s") + 1] if "-s" in args else None
if args[:1] == ["find-generic-password"] and service in items:
    print(items[service])
    sys.exit(0)
sys.exit(44)
"""

# A ctl/<tool>.sleep file (seconds) keeps a fake call alive so `stop` has something to kill. ctl/codex.mode:
# fail, empty, incomplete or silent; ctl/codex.child starts a tool process in its own session.
FAKE_CODEX = """#!{python}
import json, os, subprocess, sys, time, uuid
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
def read(name, default=""):
    try:
        return open(os.path.join(ctl, name)).read().strip()
    except OSError:
        return default
args = sys.argv[1:]
# the Windows sandbox level detector's run is answered unlogged, so it is not counted as a turn
if "sandbox_level.py" in map(os.path.basename, args) and read("codex.detector.level"):
    print(read("codex.detector.level"))
    sys.exit(0)
with open(os.path.join(ctl, "fake.pids"), "a") as pids:
    pids.write(str(os.getpid()) + "\\n")
stdin = ""
if args[-1:] == ["-"]:
    stdin = sys.stdin.read()
with open(os.path.join(ctl, "codex.log"), "a") as log:
    entry = {{"argv": args, "stdin": stdin, "cwd": os.getcwd(), "bare_backend": os.environ.get("SECRET_BACKEND")}}
    entry["codex_home"] = os.environ.get("CODEX_HOME")
    log.write(json.dumps(entry) + "\\n")
rc = 0
# ctl/codex.login.rc is what `login status` exits with; every other `login` form is refused
if args[:1] == ["login"]:
    if args != ["login", "status"]:
        sys.exit(64)
    rc = int(read("codex.login.rc", "0"))
    print("Not logged in" if rc else "Logged in using ChatGPT", file=sys.stderr)
# read-only is refused unless ctl/codex.sandbox.read-only: allow (run it), allow-fail (and exit 1), noop (exit 0)
# ctl/codex.sandbox.workspace-write.rc is that run's exit code, ctl/codex.sandbox.stderr what a failing run prints
if args[:1] == ["sandbox"]:
    command = args[args.index("--") + 1 :]
    if 'sandbox_mode="read-only"' in args:
        mode = read("codex.sandbox.read-only")
        if mode == "noop":
            rc = 0
        elif mode:
            rc = subprocess.call(command)
            rc = 1 if mode == "allow-fail" else rc
        else:
            rc = 1
            print("touch: Operation not permitted", file=sys.stderr)
    elif 'sandbox_mode="workspace-write"' in args:
        rc = int(read("codex.sandbox.workspace-write.rc", "0"))
    else:
        sys.exit(64)
    if rc and read("codex.sandbox.stderr"):
        # unstripped, as codex's own stderr can start with an empty line
        sys.stderr.write(open(os.path.join(ctl, "codex.sandbox.stderr")).read())
if args[:1] == ["exec"]:
    mode = read("codex.mode")
    resume = args[1:2] == ["resume"]
    thread = args[-2] if resume else read("codex.thread") or str(uuid.uuid4())
    if mode == "silent":
        sys.stderr.write("codex: boom\\n")
        sys.exit(3)
    print(json.dumps({{"type": "thread.started", "thread_id": thread}}, separators=(",", ":")), flush=True)
    if read("codex.child"):
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
        )
        with open(os.path.join(ctl, "codex.child.pid"), "w") as out:
            out.write(str(child.pid))
        with open(os.path.join(ctl, "fake.pids"), "a") as pids:
            pids.write(str(child.pid) + "\\n")
    delay = float(read("codex.sleep", "0") or 0)
    if delay:
        time.sleep(delay)
    msg = {{"type": "agent_message", "text": "codex report text"}}
    print(json.dumps({{"type": "item.completed", "item": msg}}, separators=(",", ":")), flush=True)
    if "-o" in args:
        with open(args[args.index("-o") + 1], "w") as out:
            out.write("" if mode == "empty" else "codex report text\\n")
    if mode != "incomplete":
        print(json.dumps({{"type": "turn.completed"}}, separators=(",", ":")), flush=True)
    rc = 1 if mode == "fail" else 0
with open(os.path.join(ctl, "codex.finished"), "a") as done:
    done.write("1\\n")
sys.exit(rc)
"""

FAKE_COPILOT = """#!{python}
import json, os, shlex, subprocess, sys, time
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
def read(name, default=""):
    try:
        return open(os.path.join(ctl, name)).read().strip()
    except OSError:
        return default
args = sys.argv[1:]
with open(os.path.join(ctl, "fake.pids"), "a") as pids:
    pids.write(str(os.getpid()) + "\\n")
with open(os.path.join(ctl, "copilot.log"), "a") as log:
    entry = {{"argv": args, "stdin": "", "secret_backend": os.environ.get("AGENT_TEAM_SECRET_BACKEND")}}
    entry["bare_backend"] = os.environ.get("SECRET_BACKEND")
    log.write(json.dumps(entry) + "\\n")
delay = float(read("copilot.sleep", "0") or 0)
if delay:
    time.sleep(delay)
# the preflight's writer turn asks for one command to be run: "... the single word DONE: <command>"
prompt = args[args.index("-p") + 1] if "-p" in args else ""
if "the single word DONE: " in prompt:
    subprocess.run(shlex.split(prompt.split("the single word DONE: ", 1)[1]), check=False)
print("copilot report text")
with open(os.path.join(ctl, "copilot.finished"), "a") as done:
    done.write("1\\n")
"""

# A sitecustomize.py for fake_platform. The stdlib is imported first, so it is built for the host.
FAKE_PLATFORM = """
import os, shutil, subprocess, sys, tempfile, uuid

host, fake = sys.platform, {platform!r}
real_which = shutil.which


def which(*args, **kwargs):
    # on 3.12+ shutil.which calls _winapi when sys.platform says win32
    sys.platform = host
    try:
        return real_which(*args, **kwargs)
    finally:
        sys.platform = fake


shutil.which = which
sys.platform = fake
"""

FAKE_LOGGER = """#!{python}
import json, os, sys
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
with open(os.path.join(ctl, "{tool}.log"), "a") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "stdin": ""}}) + "\\n")
print("{answer}")
"""

# `sysctl -n <key>` prints ctl/sysctl.<key>; a key with no file is unknown, as on a kernel that lacks it.
FAKE_SYSCTL = """#!{python}
import json, os, sys
ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
args = sys.argv[1:]
with open(os.path.join(ctl, "sysctl.log"), "a") as log:
    log.write(json.dumps({{"argv": args, "stdin": ""}}) + "\\n")
if len(args) != 2 or args[0] != "-n":
    sys.exit(64)
try:
    print(open(os.path.join(ctl, "sysctl." + args[1])).read().strip())
except OSError:
    sys.stderr.write('sysctl: cannot stat "%s": No such file or directory\\n' % args[1])
    sys.exit(1)
"""

# preflight only looks it up, so it does nothing
FAKE_BWRAP = """#!{python}
"""

# A sitecustomize.py that stands in for watch-teammates.py's own wait: it returns at once, and the ctl/sleep.limit'th
# call kills the run, so a loop that never exits ends. The ctl/sleep.announce'th call prints "SLEPT <n>" to block on.
FAKE_SLEEP = """
import json, os, signal, sys, time

ctl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ctl")
real_sleep = time.sleep


def sleep(seconds):
    # the standard library sleeps too, while it waits for a child
    if os.path.basename(sys._getframe(1).f_code.co_filename) != "watch-teammates.py":
        return real_sleep(seconds)
    log = os.path.join(ctl, "sleep.log")
    with open(log, "a") as out:
        out.write(json.dumps({"argv": [str(seconds)], "stdin": ""}) + "\\n")
    count = len(open(log).readlines())
    announce = os.path.join(ctl, "sleep.announce")
    if os.path.exists(announce) and count == int(open(announce).read()):
        print("SLEPT", count, flush=True)
    if count >= int(open(os.path.join(ctl, "sleep.limit")).read()):
        os.kill(os.getpid(), signal.SIGTERM)


time.sleep = sleep
"""


def rfc3339(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def first_prompt(name, prompt_file):
    return f"You are teammate {name}. Read {prompt_file} and do exactly what it says."


def split_launch(case, argv, name):
    """Admiral's own flags as a dict, the --arg values in order, and the prompt after the final `--`."""
    case.assertEqual(argv[:2], ["crew", "launch"])
    case.assertEqual(argv[-2], "--", argv)
    body, prompt = argv[2:-2], argv[-1]
    flags, args, i = {}, [], 0
    while i < len(body):
        case.assertTrue(body[i].startswith("--") and i + 1 < len(body), f"flag without a value at {i}: {argv}")
        (args if body[i] == "--arg" else flags.setdefault(body[i], [])).append(body[i + 1])
        i += 2
    case.assertIn(str(case.w.team / "prompts" / f"{name}.md"), prompt)
    return flags, args


def stub_harness_preflight(world, harness):
    """The Admiral driver dir in a scripts copy whose `harness` preflight always passes."""
    scripts = world.root / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / "drivers" / harness / "preflight.py").write_text(f'print("OK    {harness} stubbed")\n')
    return scripts / "drivers" / "admiral"


class Result:
    def __init__(self, proc):
        self.code = proc.returncode
        self.out = proc.stdout
        self.err = proc.stderr

    @property
    def text(self):
        return self.out + self.err


def command(script):
    # a .py script runs the way SKILL.md calls it: by the interpreter, not by its exec bit
    return [sys.executable, str(script)] if str(script).endswith(".py") else [str(script)]


class World:
    """One temp world per test."""

    def __init__(self, tmp):
        self.root = Path(tmp).resolve()
        self.bin = self.root / "bin"
        self.ctl = self.root / "ctl"
        self.home = self.root / "home"
        self.team = self.root / "team"
        self.work = self.root / "work"
        self.checkout = self.root / "checkout"
        self.rig_env = {}
        for d in (
            self.bin,
            self.ctl,
            self.home,
            self.team,
            self.work,
            self.checkout,
            self.team / "prompts",
            self.team / "reports",
        ):
            d.mkdir(parents=True, exist_ok=True)
        self.install("admiral", FAKE_ADMIRAL)
        self.install("claude", FAKE_CLAUDE)
        self.install("codex", FAKE_CODEX)
        self.install("copilot", FAKE_COPILOT)
        self.install("sysctl", FAKE_SYSCTL)
        self.install("security", FAKE_SECURITY)
        self.install("tmux", FAKE_LOGGER, tool="tmux", answer="%9")
        self.install("cmux", FAKE_LOGGER, tool="cmux", answer="surface:9")
        self.ctl_write("usage.txt", USAGE_NEW)
        # the ship's fleet, for the preflight's dock lookup
        self.ctl_write("ships.txt", f"{SHIP}\tadmiral-{SHIP}\twork\tclaude\tunderway\tskills\n")
        self.write_team_env()

    def install(self, name, template, **fmt):
        source = template.format(python=sys.executable, **fmt)
        write_fake(self.bin, name, source)
        if sys.platform == "win32" and name in ("codex", "copilot"):
            self.npm_shim(name, source)

    def npm_shim(self, name, source):
        """Make `name.cmd` an npm shim over a `node.exe` that is really Python: the only .cmd the supervisor runs."""
        script = self.bin / "fake-src" / f"{name}.js"
        script.write_text(source, encoding="utf-8")
        (self.bin / f"{name}.cmd").write_bytes(f'@ECHO off\r\nnode "%~dp0\\fake-src\\{name}.js" %*\r\n'.encode())
        node = self.bin / "node.exe"
        if not node.exists():
            shutil.copy(sys.executable, node)
            # a copied python.exe finds its standard library through the pyvenv.cfg beside it
            (self.bin / "pyvenv.cfg").write_text(f"home = {Path(sys.executable).parent}\n", encoding="utf-8")

    def uninstall(self, name):
        for launcher in (name, f"{name}.cmd"):
            (self.bin / launcher).unlink()

    def ctl_write(self, name, text):
        (self.ctl / name).write_text(text, encoding="utf-8")

    def claude_config(self, data, config_dir=None):
        """Write Claude Code's .claude.json: in `config_dir` when given, else in HOME."""
        path = Path(config_dir) / ".claude.json" if config_dir else self.home / ".claude.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    def trust_checkout(self, config_dir=None, **extra):
        projects = {str(self.checkout): {"hasTrustDialogAccepted": True}}
        return self.claude_config({"projects": projects, **extra}, config_dir)

    def write_team_env(self, harness="claude", extra=(), repo=True):
        lines = []
        if harness is not None:
            lines.append(f"HARNESS={harness}")
        lines += [
            "REQUIRE_ROLE=1",
            "MODEL_TEST_WRITER=sonnet",
            "MODEL_REVIEWER=haiku",
            *([f"REPO={self.checkout}"] if repo else []),
            *extra,
        ]
        (self.team / "team.env").write_text("\n".join(lines) + "\n")

    def env(self, ship=SHIP, **extra):
        """An environment from scratch: no ADMIRAL_*, TMUX, CMUX_* or CLAUDE_CONFIG_DIR unless a test sets them."""
        # scripts' `env python3` shebang must find the interpreter running the tests, not the system's
        python = Path(sys.executable).parent
        system = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        if sys.platform == "win32":
            # git for the preflights, System32 for cmd
            system = [os.path.dirname(shutil.which("git")), os.path.join(os.environ["SYSTEMROOT"], "System32")]
        env = {
            "PATH": os.pathsep.join([str(self.bin), str(python), *system]),
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "LANG": "C.UTF-8",
            # secret-run.py reads the fake `security` on any platform
            "AGENT_SECRET_BACKEND": "keychain",
        }
        if sys.platform == "win32":
            env.update({k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP") if k in os.environ})
            env["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"
        if ship is not None:
            env["ADMIRAL_SHIP"] = ship
        env.update(self.rig_env)
        env.update(extra)
        return env

    def run(self, script, *args, ship=SHIP, timeout=60, cwd=None, **extra_env):
        if not Path(script).exists():
            # a missing script is a failing assertion on its exit code, not a traceback in every test
            return Result(subprocess.CompletedProcess([str(script)], 127, "", f"{script}: no such file\n"))
        proc = subprocess.run(
            [*command(script), *map(str, args)],
            env=self.env(ship, **extra_env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
            cwd=cwd,
        )
        return Result(proc)

    def fake_platform(self, platform):
        """Make every child Python see `platform` as sys.platform."""
        rig = self.root / "platform"
        rig.mkdir(exist_ok=True)
        (rig / "sitecustomize.py").write_text(FAKE_PLATFORM.format(platform=platform))
        self.rig_env["PYTHONPATH"] = str(rig)

    def fake_sleep(self, limit, announce=None):
        self.ctl_write("sleep.limit", str(limit))
        if announce is not None:
            self.ctl_write("sleep.announce", str(announce))
        rig = self.root / "rig"
        rig.mkdir(exist_ok=True)
        (rig / "sitecustomize.py").write_text(FAKE_SLEEP)
        self.rig_env["PYTHONPATH"] = str(rig)

    def start(self, script, *args, **extra_env):
        """A script that runs until stopped; the caller must call stop()."""
        return Running([*command(script), *map(str, args)], self.env(**extra_env), self.root)

    def prompt(self, name, text="do the job\n"):
        path = self.team / "prompts" / f"{name}.md"
        path.write_text(text, encoding="utf-8")
        return path

    def message(self, text="next job\n"):
        path = self.root / "message.md"
        path.write_text(text, encoding="utf-8")
        return path

    def register(self, name, session_id=None, epoch=None, viewer="-"):
        """A teammates.tsv row as launch-teammate.py writes it."""
        epoch = int(time.time()) - 600 if epoch is None else epoch
        with open(self.team / "teammates.tsv", "a") as reg:
            reg.write(f"{name} {session_id or name} {epoch} {viewer} {self.work}\n")

    def registry(self):
        path = self.team / "teammates.tsv"
        return [line.split() for line in path.read_text().splitlines()] if path.exists() else []

    def boats(self, *boats):
        self.ctl_write("list.json", json.dumps(list(boats)))

    def boats_over_time(self, *listings):
        """The nth `admiral crew list` prints the nth listing (a list of boats), then the last one again."""
        self.ctl_write("list.seq", json.dumps(list(listings)))

    def calls(self, tool):
        path = self.ctl / f"{tool}.log"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    def admiral(self):
        return [c["argv"] for c in self.calls("admiral")]

    def crew_calls(self, sub):
        """The argv of every `admiral crew <sub>` call."""
        return [a for a in self.admiral() if a[:2] == ["crew", sub]]

    def wait_finished(self, tool, count=1, timeout=15):
        """Wait until the fake `tool` has run to its end `count` times (its background run is not the script's)."""
        path = self.ctl / f"{tool}.finished"
        end = time.time() + timeout
        while time.time() < end:
            if path.exists() and len(path.read_text().splitlines()) >= count:
                return True
            time.sleep(0.05)
        return False

    def open_turns(self):
        """Copilot supervisors still running: each may yet write its .rc into the team dir."""
        return [p for p in self.team.glob("copilot-*") if self.supervisor_alive(p)]

    @staticmethod
    def supervisor_alive(state):
        if not hasattr(os, "getpgid"):
            return False
        keys = dict(line.partition("=")[::2] for line in state.read_text(errors="replace").splitlines())
        pid, pgid = keys.get("pid", ""), keys.get("pgid", "")
        if not (pid.isdigit() and pgid.isdigit() and int(pid) > 1):
            return False
        try:
            os.kill(int(pid), 0)
            return os.getpgid(int(pid)) == int(pgid)
        except (OSError, OverflowError):
            return False

    def reap_fakes(self, timeout=10):
        """Wait for every fake codex and copilot still running in the background, then kill the stragglers."""
        path = self.ctl / "fake.pids"
        pids = {int(p) for p in path.read_text().split()} if path.exists() else set()
        end = time.time() + timeout
        while (pids or self.open_turns()) and time.time() < end:
            pids = {p for p in pids if alive(p)}
            time.sleep(0.05)
        for p in pids:
            with contextlib.suppress(OSError):
                os.kill(p, getattr(signal, "SIGKILL", signal.SIGTERM))

    def wait_for(self, path, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            if Path(path).exists():
                return True
            time.sleep(0.05)
        return False


class Running:
    def __init__(self, argv, env, cwd):
        self.proc = subprocess.Popen(
            argv,
            env=env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
        self.lines = []
        self.pending = queue.Queue()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.proc.stdout:
            self.pending.put(line.rstrip("\n"))
        self.pending.put(None)

    def next_line(self, timeout=120):
        """The next line of output; None once the script ended, or after `timeout`, which only guards against a hang."""
        try:
            line = self.pending.get(timeout=timeout)
        except queue.Empty:
            return None
        if line is not None:
            self.lines.append(line)
        return line

    def running(self):
        return self.proc.poll() is None

    def stop(self):
        # the whole group, as a child left behind holds the pipe open; a reaped run with a closed pipe has none left
        if self.proc.returncode is None or self.reader.is_alive():
            with contextlib.suppress(OSError):
                if sys.platform == "win32":
                    # only while the run is unreaped, so a pid Windows has since reused is never killed
                    if self.proc.returncode is None:
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True, check=False
                        )
                else:
                    os.killpg(self.proc.pid, signal.SIGTERM)
        self.proc.wait(timeout=15)
        self.reader.join(timeout=15)
        self.proc.stdout.close()


def alive(pid):
    if sys.platform == "win32":
        listed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True, check=False
        )
        return f'"{pid}"' in listed.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def boat(name, state="underway", last_activity=None, transcript=None, role=None):
    """One `admiral crew list --json` element."""
    return {
        "name": name,
        "harness": "claude",
        "dir": "/somewhere",
        "state": state,
        "launched": "2026-10-25T09:00:00Z",
        "last_activity": last_activity,
        "role": role,
        "transcript": transcript,
    }


def remove_tree(tmp):
    """Windows holds a killed process's directory a moment longer than the kill returns."""
    attempts = 20 if sys.platform == "win32" else 1
    for attempt in range(1, attempts + 1):
        try:
            tmp.cleanup()
            return
        except OSError:
            if attempt == attempts:
                raise
            time.sleep(0.25)


class WorldCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(remove_tree, tmp)
        self.w = World(tmp.name)
        self.addCleanup(self.w.reap_fakes)
