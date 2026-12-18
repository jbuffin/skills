"""Shared by the Codex driver's operations: session state, the turn's processes and the skill search."""

import contextlib
import getpass
import glob
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import sandbox_level
import supervisor
from team_env import Team, child_env, main, read_env_file, transcript_activity, usage, utf8_stdio

__all__ = [
    "DETECTOR_FIX",
    "LEVEL_FIX",
    "MAX_STDERR",
    "Session",
    "Team",
    "clean_lines",
    "codex_env",
    "codex_home",
    "codex_on_path",
    "detected_level",
    "home_dir",
    "kill_group",
    "live_named",
    "main",
    "mtime_of",
    "read_env_file",
    "read_only_refusal",
    "rollout_of",
    "run_repo",
    "secret_args",
    "skill_list",
    "start_turn",
    "toml_str",
    "transcript_activity",
    "turn_alive",
    "turn_command",
    "usage",
    "utf8_stdio",
]

DRIVER_DIR = Path(__file__).resolve().parent
SESSION_ID = re.compile(r"[A-Za-z0-9._-]+")
TERM_WAIT = 50
TERM_POLL = 0.1
MAX_STDERR = 300
LEVELS = ("none", "unelevated", "mxc", "elevated")
LEVEL_FIX = (
    'set `windows.sandbox` in Codex\'s config.toml to "mxc", "unelevated", or "elevated" after its one-time setup'
)

DETECTOR_FIX = "the level can't be read over SSH; run preflight from a console session"


def home_dir():
    return os.path.expanduser("~")


def run_repo(team):
    """The run's repository: REPO, or WORKTREE from an old team.env."""
    return team.get("REPO") or team.get("WORKTREE")


def codex_home(team):
    return team.get("CODEX_HOME") or os.path.join(home_dir(), ".codex")


def codex_env(team):
    """A `codex` call's environment: as sourcing did, team.env replaces a CODEX_HOME the caller exports."""
    # never export one the caller didn't
    key = "CODEX_HOME"
    return child_env({key: team.values[key]} if key in team.values and key in os.environ else {})


def toml_str(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def secret_args(team):
    """The `-c` that puts team.env's secret backend in the shell's environment, past codex's *SECRET* filter."""
    backend = team.secret_backend()
    return ["-c", f"shell_environment_policy.set.AGENT_TEAM_SECRET_BACKEND={toml_str(backend)}"] if backend else []


def detected_level(env, workdir=None):
    """(level, None) from a read-only `codex sandbox` run, or (None, the failure to quote) when the run fails."""
    user = sandbox_level.user_name() if os.name == "nt" else getpass.getuser()
    # sys.executable, because `py -3` finds no Python inside MXC
    argv = ["codex", "sandbox", "-c", f"sandbox_mode={toml_str('read-only')}", "--"]
    # -I, so PYTHONPATH and the user site can't answer for the detector
    argv += [sys.executable, "-I", str(DRIVER_DIR / "sandbox_level.py"), user or ""]
    try:
        # Codex layers a project's config by cwd (`-C` would need a permission profile)
        done = subprocess.run(
            supervisor.command(argv, workdir),
            cwd=workdir,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as err:
        return None, detector_failure_note(str(err))
    level = done.stdout.strip()
    if done.returncode == 0 and level in LEVELS:
        return level, None
    return None, detector_failure_note(done.stderr, done.stdout)


def clean_lines(text):
    """The text's lines without control sequences, since a line reaches a terminal and an agent."""
    return ("".join(c for c in line if c.isprintable()).strip() for line in text.splitlines())


def detector_failure_note(stderr, stdout=""):
    """The failed detector run's last nonblank stderr line, else stdout line, to quote."""
    for text in (stderr, stdout):
        last = next((line for line in reversed(list(clean_lines(text))) if line), "")
        if last:
            return last[:MAX_STDERR]
    return "no output"


def read_only_refusal(team, ro, workdir):
    """Why a read-only turn can't start on Windows, or None; warns when the sandbox is only a restricted token."""
    if not ro or sys.platform != "win32":
        return None
    if not os.path.isdir(workdir):
        return f"codex: the working directory {workdir} is gone"
    level, failure = detected_level(codex_env(team), workdir)
    if level is None:
        # a read-only turn never starts on an unknown level
        return (
            f"codex: the sandbox level detector run failed ({failure}), so a read-only turn can't be isolated; "
            f"{DETECTOR_FIX}"
        )
    if level == "none":
        return f"codex: the Windows sandbox level is none, so a read-only turn isn't isolated; {LEVEL_FIX}"
    if level == "unelevated":
        print(
            "WARN  codex: the Windows sandbox level is unelevated, a restricted token with no job or AppContainer",
            file=sys.stderr,
        )
    return None


def mtime_of(path):
    """A file's modification time in whole seconds, or None."""
    try:
        return int(os.path.getmtime(path))
    except OSError:
        return None


@dataclass
class Session:
    """A session's state. `pid` is the process-group leader of its latest turn: codex, or the `turn.py` wrapper."""

    name: str
    thread: str
    pid: int
    pgid: int
    model: str
    effort: str
    ro: bool
    workdir: str
    events: str
    errlog: str
    cxhome: str
    stopped: bool
    job_object: str = ""

    @staticmethod
    def path(team, thread):
        return team.dir / f"codex-{thread}.state"

    @classmethod
    def load(cls, team, thread):
        """The session `thread` as data, or None when it is missing or malformed."""
        if not SESSION_ID.fullmatch(thread):
            return None
        return cls.read(cls.path(team, thread))

    @classmethod
    def read(cls, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            session = cls(**data)
        except (OSError, ValueError, TypeError):
            return None
        for key, kind in cls.__annotations__.items():
            value = getattr(session, key)
            if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
                return None
        return session

    def save(self, team):
        target = self.path(team, self.thread)
        tmp = f"{target}.tmp.{os.getpid()}"
        Path(tmp).write_text(json.dumps(asdict(self)) + "\n", encoding="utf-8")
        os.replace(tmp, target)

    @property
    def out(self):
        return re.sub(r"\.events$", "", self.events) + ".out"

    def sandbox_args(self, team, resume):
        # `exec resume` takes no -s, so it gets -c config; --ignore-rules because an allow rule runs outside the sandbox
        reports = str(team.reports)
        if not resume:
            if self.ro:
                return ["-s", "read-only", "--ignore-rules", "-o", self.out]
            return ["-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=true", "--add-dir", reports]
        if self.ro:
            return ["-c", f"sandbox_mode={toml_str('read-only')}", "--ignore-rules", "-o", self.out]
        return [
            "-c",
            f"sandbox_mode={toml_str('workspace-write')}",
            "-c",
            "sandbox_workspace_write.network_access=true",
            "-c",
            f"sandbox_workspace_write.writable_roots=[{toml_str(reports)}]",
        ]


def ps_field(field, pid):
    try:
        done = subprocess.run(
            ["ps", "-ww", "-o", f"{field}=", "-p", str(pid)],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def turn_alive(session):
    """Checks args, never `comm` (the real binary hides behind shims), so a reused pid is never signaled."""
    if supervisor.WINDOWS:
        return supervisor.alive({"name": session.job_object})
    if session.pid != session.pgid or session.pid <= 0:
        return False
    args = ps_field("args", session.pid)
    if "codex" not in args or ps_field("pgid", session.pid) != str(session.pgid):
        return False
    if session.events and f"/turn.py {session.events} " in args:
        return True
    return " exec " in args and (
        (bool(session.thread) and session.thread in args) or f"teammate {session.name}. Read" in args
    )


def rollout_of(session):
    """The rollout of the session's thread, as the zsh driver picked it: the oldest when there are several."""
    pattern = os.path.join(
        glob.escape(session.cxhome), "sessions", "*", "*", "*", f"rollout-*-{glob.escape(session.thread)}.jsonl"
    )
    found = []
    for path in glob.glob(pattern):
        mtime = mtime_of(path)
        if mtime is not None and os.path.isfile(path):
            found.append((mtime, path))
    return min(found, key=lambda pair: pair[0])[1] if found else ""


def live_named(team, name):
    for path in sorted(glob.glob(os.path.join(glob.escape(str(team.dir)), "codex-*.state"))):
        session = Session.read(path)
        if session and session.name == name and not session.stopped and turn_alive(session):
            return True
    return False


def turn_command(session, team, args):
    """A read-only role runs under the `turn.py` wrapper, which saves its final message as the report."""
    if not session.ro:
        return ["codex", *args]
    reports = team.reports
    wrapper = [sys.executable, str(DRIVER_DIR / "turn.py"), session.events, session.out]
    return [*wrapper, str(reports / f"{session.name}.done"), str(reports / f"{session.name}.md"), "codex", *args]


def start_turn(session, team, argv, stdin_path):
    """Starts argv in the session's workdir, in its own process group or Job Object; returns a Popen, or None."""
    try:
        with contextlib.ExitStack() as files:
            stdin = files.enter_context(open(stdin_path, "rb"))
            events = files.enter_context(open(session.events, "ab"))
            errlog = files.enter_context(open(session.errlog, "ab"))
            io = {"env": codex_env(team), "stdin": stdin, "stdout": events, "stderr": errlog}
            if supervisor.WINDOWS:
                # no thread id exists before codex starts, and a pid recurs, so the token tells turns apart
                session.job_object = supervisor.job_name(f"{session.name}.{os.getpid()}.{secrets.token_hex(8)}")
                return supervisor.spawn(argv, session.job_object, session.workdir, **io)
            return subprocess.Popen(argv, cwd=session.workdir, start_new_session=True, **io)
    except OSError as err:
        with open(session.errlog, "ab") as errlog:
            errlog.write(f"{err}\n".encode())
        return None


def process_tree(root):
    """(pid, pgid) pairs below `root`; codex runs each tool command in its own process group."""
    try:
        done = subprocess.run(
            ["ps", "-A", "-o", "pid=,ppid=,pgid="], capture_output=True, text=True, errors="replace", check=False
        )
    except OSError:
        return []
    rows = []
    for line in done.stdout.splitlines():
        fields = line.split()
        if len(fields) == 3 and all(f.isdigit() for f in fields):  # noqa: PLR2004
            rows.append(tuple(int(f) for f in fields))
    found, todo, seen = [], [root], {root}
    while todo:
        parent = todo.pop(0)
        for pid, ppid, pgid in rows:
            if ppid == parent and pid not in seen:
                seen.add(pid)
                todo.append(pid)
                found.append((pid, pgid))
    return found


def exists(target):
    try:
        os.kill(target, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def signal_all(targets, sig):
    for target in targets:
        with contextlib.suppress(OSError):
            os.kill(target, sig)


def kill_group(session):
    # signals nothing unless the leader is still this session's codex
    if not turn_alive(session):
        return False
    if supervisor.WINDOWS:
        return supervisor.stop({"name": session.job_object})
    targets = [-session.pgid]
    for pid, pgid in process_tree(session.pid):
        targets.append(-pid if pgid == pid else pid)
    signal_all(targets, signal.SIGTERM)
    for _ in range(TERM_WAIT):
        if not any(exists(t) for t in targets):
            return True
        time.sleep(TERM_POLL)
    signal_all(targets, signal.SIGKILL)
    return True


def plain_files(pattern):
    return [p for p in glob.glob(pattern) if os.path.isfile(p)]


def below(root, hidden):
    """SKILL.md files at least one folder below `root`; links to folders are matched but not entered."""
    found = []
    for here, subdirs, _ in os.walk(root):
        subdirs.sort()
        if not hidden:
            subdirs[:] = [d for d in subdirs if not d.startswith(".")]
        found += [f for f in (os.path.join(here, d, "SKILL.md") for d in subdirs) if os.path.isfile(f)]
    return sorted(found)


def skill_list(team, repo):
    """(name, SKILL.md) pairs, unsorted, a name possibly repeated."""
    cfg = codex_home(team)
    files = plain_files(os.path.join(glob.escape(home_dir()), ".agents", "skills", "*", "SKILL.md"))
    files += below(os.path.join(cfg, "skills"), hidden=True)
    cache = []
    for here, subdirs, _ in os.walk(os.path.join(cfg, "plugins", "cache")):
        subdirs[:] = sorted(d for d in subdirs if not d.startswith("."))
        if "skills" in subdirs:
            cache += below(os.path.join(here, "skills"), hidden=False)
    files += sorted(set(cache))
    if repo:
        files += plain_files(os.path.join(glob.escape(repo), ".agents", "skills", "*", "SKILL.md"))
    return [(Path(f).parent.name, f) for f in files]


def codex_on_path():
    return shutil.which("codex") is not None
