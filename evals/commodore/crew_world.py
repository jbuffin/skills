"""A temp world of copied skills, fake harness drivers and a preflight fixture for the crew-member tests."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SRC_SKILLS = REPO / "skills" / "engineering"
COPIED = ("commodore", "agent-teammates", "setup-commodore", "run-preflight", "target-evaluation")
sys.path[:0] = [str(SRC_SKILLS / "agent-teammates" / "scripts"), str(REPO)]
from team_env import read_env_file  # noqa: E402

from evals.helpers import write_fake  # noqa: E402

if sys.platform == "win32":
    SYSTEM_PATH = [os.path.dirname(shutil.which("git")), os.path.join(os.environ["SYSTEMROOT"], "System32")]
else:
    SYSTEM_PATH = ["/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/local/bin"]
# Scripts' `env python3` shebang must find the interpreter running the tests, not the system's.
BASE_PATH = os.pathsep.join([str(Path(sys.executable).parent), *SYSTEM_PATH])
NINE = [
    "implementer",
    "test-writer",
    "reviewer",
    "security-reviewer",
    "brief-checker",
    "triager",
    "target-steward",
    "scribe",
    "fix-checker",
]
# usage: has-skill <team-dir> <name>: installed when <team-dir>/installed.txt lists the name on a line of its own
HAS_SKILL_STUB = """\
import sys
from pathlib import Path

installed = Path(sys.argv[1], "installed.txt")
sys.exit(0 if installed.is_file() and sys.argv[2] in installed.read_text(encoding="utf-8").splitlines() else 1)
"""
LIST_SKILLS_STUB = """\
import sys
from pathlib import Path

sys.stdout.write(Path(__file__).with_name("list.txt").read_text(encoding="utf-8"))
"""


def host_env(home):
    """What a child also needs on Windows, where HOME alone names no home directory."""
    if sys.platform != "win32":
        return {}
    env = {name: os.environ[name] for name in ("SYSTEMROOT", "TEMP", "TMP") if name in os.environ}
    return {**env, "USERPROFILE": str(home), "PATHEXT": ".COM;.EXE;.BAT;.CMD"}


def member_text(name, role, *, pick=None, body=None, skills=None, based_on=None, model=None, extra=""):  # noqa: PLR0913
    """A member file. `body` None gives a one-line body, "" gives none; `skills` None leaves the field out."""
    lines = ["---", f"name: {name}", f"role: {role}", f"pick-me-when: {pick if pick is not None else f'Pick {name}.'}"]
    if based_on is not None:
        lines.append(f"based-on: {based_on}")
    if model is not None:
        lines.append(f"model: {json.dumps(model)}")
    if skills is not None:
        lines.append(f"skills: [{', '.join(skills)}]")
    text = "\n".join(lines) + "\n" + extra + "---\n"
    body = f"Body of {name}." if body is None else body
    return text + (f"\n{body}\n" if body else "")


def split_row(line):
    """The cells of a Markdown table row; an escaped pipe stays inside its cell."""
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def parse_table(stdout):
    """(header line, separator line, {role: cells}, [roles in order]) of the cast table on stdout."""
    lines = [ln for ln in stdout.splitlines() if ln.startswith("|")]
    rows, order = {}, []
    for line in lines[2:]:
        cells = split_row(line)
        rows[cells[0]] = cells
        order.append(cells[0])
    return (lines[0] if lines else None), (lines[1] if len(lines) > 1 else None), rows, order


def link(src, dst):
    """Hard-link a shipped file; drivers/ is copied: tests write there, and a link would alter the repo."""
    if "drivers" not in Path(dst).parts:
        try:
            return os.link(src, dst)
        except OSError:
            pass
    return shutil.copy2(src, dst)


def fake_platform(root, platform):
    """The environment that makes every child Python see `platform` as sys.platform."""
    rig = Path(root) / f"platform-{platform}"
    rig.mkdir(exist_ok=True)
    # subprocess and shutil.which keep the real platform: under a faked one they reach for modules this Python lacks
    (rig / "sitecustomize.py").write_text(
        "import shutil\nimport subprocess\nimport sys\n\n"
        "_real, _which = sys.platform, shutil.which\n\n\n"
        "def which(*args, **kwargs):\n"
        "    sys.platform = _real\n"
        "    try:\n"
        "        return _which(*args, **kwargs)\n"
        "    finally:\n"
        f"        sys.platform = {platform!r}\n\n\n"
        "shutil.which = which\n"
        f"sys.platform = {platform!r}\n"
    )
    return {"PYTHONPATH": str(rig)}


def fake_tool(path, answer=""):
    """A fake CLI at `path` that logs each call's arguments and prints `answer`; returns (executable, calls)."""
    path = Path(path)
    log = path.with_name(path.name + ".log")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_fake(
        path.parent,
        path.name,
        "import sys\n"
        f"with open({str(log)!r}, 'a', encoding='utf-8') as out:\n"
        "    out.write(' '.join(sys.argv[1:]) + '\\n')\n"
        f"print({answer!r})\n",
    )
    found = Path(shutil.which(path.name, path=str(path.parent)))
    return found, lambda: log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def env_values(team_env, *names):
    """The values team.env holds for `names`, parsed the way the scripts parse it; "" for a name it lacks."""
    values = read_env_file(team_env)
    return [values.get(name, "") for name in names]


class World:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.skills = self.root / "skills"
        self.skills.mkdir()
        for name in COPIED:
            shutil.copytree(
                SRC_SKILLS / name, self.skills / name, ignore=shutil.ignore_patterns("__pycache__"), copy_function=link
            )
        self.crew_py = self.skills / "commodore" / "scripts" / "crew.py"
        self.scripts = self.skills / "commodore" / "scripts"
        self.drivers = self.skills / "agent-teammates" / "scripts" / "drivers"
        self.home = self.root / "home"
        self.xdg = self.root / "xdg"
        self.repo = self.root / "checkout"
        self.run = self.root / "run"
        self.tmp = self.root / "tmp"
        for d in (self.home, self.repo, self.run, self.tmp):
            d.mkdir()
        self.layer_dirs = {
            "user": self.xdg / "commodore" / "crew",
            "repo": self.repo / ".commodore" / "crew",
            "run": self.run / "crew",
            "fleet": self.root / "fleet",
            "admiral-run": self.root / "admiral-run",
        }
        # The real Claude driver's has-skill would read the machine's installed skills: answer from installed.txt.
        self.stub_driver("claude", prefix="/")
        self.team_env()

    def stub_driver(self, name, prefix="/", has_skill=True, list_skills=None):
        """Make drivers/<name> a fake: SKILL_PREFIX (none when `prefix` is None) and the has-skill stub."""
        d = self.drivers / name
        d.mkdir(exist_ok=True)
        # a ported driver's operations would win over the stubs below
        for op in d.glob("*.py"):
            op.unlink()
        lines = ["LIVE_MESSAGING=1", "SEND=tool"] + ([] if prefix is None else [f"SKILL_PREFIX={prefix}"])
        (d / "driver.env").write_text("\n".join(lines) + "\n")
        for op in ("has-skill", "list-skills"):
            (d / op).unlink(missing_ok=True)
        if has_skill:
            (d / "has-skill.py").write_text(HAS_SKILL_STUB, encoding="utf-8")
        if list_skills is not None:
            (d / "list.txt").write_text("".join(f"{line}\n" for line in list_skills), encoding="utf-8")
            (d / "list-skills.py").write_text(LIST_SKILLS_STUB, encoding="utf-8")

    def team_env(self, harness="claude", lines=(), repo=True):
        body = ([f"HARNESS={harness}"] if harness else []) + ([f"REPO={self.repo}"] if repo else []) + list(lines)
        (self.run / "team.env").write_text("\n".join(body) + "\n")

    def install(self, *names):
        (self.run / "installed.txt").write_text("".join(f"{n}\n" for n in names))

    def write_member(self, layer, name, role=None, **kw):
        d = self.layer_dirs[layer]
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{name}.md"
        path.write_text(member_text(name, role or name, **kw))
        return path

    def env(self, **extra):
        env = {
            "PATH": BASE_PATH,
            "HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "XDG_CONFIG_HOME": str(self.xdg),
            "TMPDIR": str(self.tmp),
            **host_env(self.home),
        }
        env.update({k: v for k, v in extra.items() if v is not None})
        return env

    def admiral_env(self, **extra):
        return self.env(
            ADMIRAL_SHIP="ship-1",
            ADMIRAL_CREW_DIR=str(self.layer_dirs["fleet"]),
            ADMIRAL_RUN_CREW=str(self.layer_dirs["admiral-run"]),
            **extra,
        )

    def sh(self, cmd, env=None, cwd=None):
        cmd = [str(c) for c in cmd]
        if cmd[0].endswith(".py"):
            cmd.insert(0, sys.executable)
        return subprocess.run(
            cmd,
            env=env or self.env(),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=120,
        )

    def cast(self, *args, env=None, run=None):
        return self.sh([sys.executable, self.crew_py, "cast", "--run", run or self.run, *args], env=env)

    def read_json(self, name="cast.json"):
        return json.loads((self.run / name).read_text(encoding="utf-8"))


class WorldCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="crew-world-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.w = World(tmp)

    def warns(self, done):
        return [ln for ln in done.stderr.splitlines() if ln.startswith("WARN")]

    def roles_json_warnings(self, done, path):
        return [ln for ln in self.warns(done) if str(path) in ln and "convert-roles.py" in ln]

    def git_init(self, path):
        subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)


def is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


PREFLIGHT = SRC_SKILLS / "commodore" / "scripts" / "team-preflight.py"
# The roles and models team-init.py writes for Claude, in its order.
DEFAULT_ROLES = [
    "MODEL_BRIEF_CHECKER=opus",
    "MODEL_TEST_WRITER=sonnet",
    "MODEL_IMPLEMENTER=sonnet",
    "MODEL_FIX_CHECKER=sonnet",
    "MODEL_REVIEWER=opus",
    "MODEL_SECURITY_REVIEWER=opus",
    "MODEL_TRIAGER=opus",
    "MODEL_TARGET_STEWARD=sonnet",
    "MODEL_SCRIBE=sonnet",
]
# The claude driver's own preflight needs `claude agents --json` to succeed, a login and a trusted repo.
FAKE_CLAUDE = """\
import sys

if sys.argv[1:2] == ["agents"]:
    print("[]")
if sys.argv[1:] == ["--version"]:
    print("2.1.300 (Claude Code)")
if sys.argv[1:2] == ["auth"]:
    print('{"loggedIn": true}')
"""
PROBE_STUB = """\
import os
import sys

# a file per probe: probes run together, and Windows loses a line when two append to one file
with open(os.path.join(os.environ["PROBE_LOG"], str(os.getpid())), "a", encoding="utf-8") as log:
    log.write(f"{sys.argv[1]} {sys.argv[2]}\\n")
print(f"ADVISOR ON {sys.argv[2]}")
"""


def write_tool(bin_dir, name, source):
    """A fake CLI in `bin_dir` that is run by path rather than looked up on PATH; returns that path."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    write_fake(bin_dir, name, source)
    return Path(shutil.which(name, path=str(bin_dir)))


class PreflightCase(unittest.TestCase):
    """team-preflight.py against a hand-written team.env, a git checkout and an ADVISOR_PROBE stub that logs."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.team = self.root / "team"
        self.team.mkdir()
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        git = ["git", "-C", str(self.repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "config", "user.email", "test@example.com"], check=True)
        subprocess.run([*git, "config", "user.name", "Test"], check=True)
        self.log = self.root / "probe-log"
        self.log.mkdir()
        self.stub = write_tool(self.root / "probe-bin", "probe-stub", PROBE_STUB)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "claude", FAKE_CLAUDE)
        trusted = {"projects": {str(self.repo): {"hasTrustDialogAccepted": True}}}
        (self.home / ".claude.json").write_text(json.dumps(trusted))

    def team_env(self, *lines, model="sonnet", advisor="opus", roles=DEFAULT_ROLES, harness="claude"):
        body = [
            f"HARNESS={harness}",
            f"REPO={self.repo}",
            "REQUIRED_TOOLS=git",
            "MODE=single",
            f"MODEL={model}",
            f"ADVISOR={advisor}",
            "REQUIRE_ROLE=1",
            *roles,
            *lines,
        ]
        (self.team / "team.env").write_text("\n".join(body) + "\n")

    def run_preflight(self, probe=True, claudecode="1", **extra):
        # Without CLAUDECODE, detect-harness.py prints nothing and no probe starts at all.
        env = {
            "PATH": f"{self.bin}{os.pathsep}{BASE_PATH}",
            "HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "PROBE_LOG": str(self.log),
            "CLAUDECODE": claudecode,
            **host_env(self.home),
        }
        if not claudecode:
            del env["CLAUDECODE"]
        if probe:
            env["ADVISOR_PROBE"] = str(self.stub)
        env.update(extra)
        return subprocess.run(
            [sys.executable, str(PREFLIGHT), str(self.team)],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=120,
        )

    def probed(self):
        """(run-dir, model) for every probe the stub logged, sorted."""
        lines = (line for log in self.log.iterdir() for line in log.read_text(encoding="utf-8").splitlines())
        return sorted(tuple(line.rsplit(" ", 1)) for line in lines)

    def lines(self, done, prefix):
        return [line for line in done.stdout.splitlines() if line.startswith(prefix)]
