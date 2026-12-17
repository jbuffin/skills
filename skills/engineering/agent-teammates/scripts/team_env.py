"""A team directory's settings, driver selection and registry, shared by the agent-teammates scripts."""

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import drv

SCRIPTS = Path(__file__).resolve().parent
DRIVERS = SCRIPTS / "drivers"
USAGE = 5
ENV_LINE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
QUOTED_VALUE = re.compile(r"""\s*(["'])(.*?)\1(?:\s+#.*)?""")
COMMENT = re.compile(r"(?:^|(?<=\s))#")
HARNESS_NAME = re.compile(r"[a-z0-9-]+")
TEAMMATE_NAME = re.compile(r"[A-Za-z0-9._-]+")
SECRET_BACKENDS = ("keychain", "secret-service", "keyctl", "systemd-creds", "op", "pass", "bw", "wincred", "dpapi")
CMUX_DEFAULT = "/Applications/cmux.app/Contents/Resources/bin/cmux"
# The defaults of the team.env table in SKILL.md.
DEFAULTS = {
    "MODEL": "sonnet",
    "ADVISOR": "opus",
    "STALL_MIN": "10",
    "PERMISSION_MODE": "auto",
    "VIEWER": "none",
    "LAUNCH_WAIT": "90",
    "LAUNCH_POLL": "2",
}


class Refusal(Exception):
    """A refused call: the message goes to stdout and the script exits with `code`."""

    def __init__(self, message, code=USAGE):
        super().__init__(message)
        self.code = code


def env_value(raw):
    """The text after `KEY=`, without a `#` comment that starts it or follows whitespace, or its outer quotes."""
    quoted = QUOTED_VALUE.fullmatch(raw)
    return quoted.group(2) if quoted else COMMENT.split(raw, maxsplit=1)[0].strip()


def read_env_file(path):
    """`KEY=value` lines, parsed and never sourced: no expansion."""
    values = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        match = ENV_LINE.match(line.strip())
        if not match:
            continue
        values[match.group(1)] = env_value(match.group(2))
    return values


def driver_value(driver_dir, key):
    """The value of the first `KEY=` line in a driver.env, or None when the file or the line is missing."""
    try:
        lines = (Path(driver_dir) / "driver.env").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith(key + "="):
            return line.split("=")[1]
    return None


def valid_name(name):
    if not TEAMMATE_NAME.fullmatch(name) or name.startswith("."):
        raise Refusal(f"invalid name '{name}': use letters, digits, '.', '_' and '-', not starting with '.'")


def last_line_fields(path, match):
    """The fields of the last whitespace-split line of `path` that `match(fields)` accepts, or []."""
    found = []
    for fields in rows_of(path):
        if match(fields):
            found = fields
    return found


def rows_of(path):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.split() for line in text.splitlines()]


def column(fields, n):
    return fields[n - 1] if len(fields) >= n else ""


def git_toplevel(directory):
    try:
        done = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def quiet(argv, **kw):
    """Run argv with its output dropped; returns the exit code, 127 when it can't start."""
    try:
        return subprocess.run(
            argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, check=False, **kw
        ).returncode
    except OSError:
        return 127


def transcript_activity(record, path):
    """A transcript's last activity, None without one: the later of its mtime and when its size was seen to change."""
    try:
        now = os.stat(path)
    except OSError:
        return None
    mtime, size = int(now.st_mtime), now.st_size
    seen = read_size_record(record)
    if seen and seen["path"] == str(path) and seen["size"] == size:
        return max(mtime, seen["changed"])
    # a first sight takes the mtime, so a restarted watchdog can't make a stale session look fresh
    changed = int(time.time()) if seen and seen["path"] == str(path) else mtime
    write_size_record(record, {"path": str(path), "size": size, "changed": changed})
    return max(mtime, changed)


def read_size_record(record):
    """The record as data, or None when it is missing or malformed."""
    try:
        data = json.loads(Path(record).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    kinds = {"path": str, "size": int, "changed": int}
    if not isinstance(data, dict) or any(type(data.get(key)) is not kind for key, kind in kinds.items()):
        return None
    return data


def write_size_record(record, data):
    """Best effort: a lost size change is restamped later. No fixed temp name, since teammates write the team dir."""
    with contextlib.suppress(OSError):
        handle, tmp = tempfile.mkstemp(
            dir=os.path.dirname(record), prefix=f"{os.path.basename(record)}.", suffix=".tmp"
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(data, out)
            os.replace(tmp, record)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def find_program(name, path, pathext):
    """name under path's absolute entries only: Windows' own search tries the current directory first."""
    for entry in path.split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not folder.is_absolute():
            continue
        for extension in pathext.split(os.pathsep):
            found = folder / f"{name}{extension.lower()}"
            try:
                if extension and found.is_file():
                    return str(found)
            except OSError:
                # Windows refuses to look through some junctions; shutil.which passes over them too
                continue
    return None


def child_env(over):
    """The caller's environment plus `over`, for a harness call; None when the caller's needs no change."""
    # libsecret reads SECRET_BACKEND as its own setting, and secret-tool hangs on a name it doesn't know
    if not over and "SECRET_BACKEND" not in os.environ:
        return None
    env = dict(os.environ, **over)
    env.pop("SECRET_BACKEND", None)
    return env


class Driver:
    """The driver the shared scripts call for a teammate on harness `th`, and that harness's own driver."""

    def __init__(self, th, own, path):
        self.th, self.own, self.path = th, own, path

    @property
    def is_admiral(self):
        return self.path.name == "admiral"


class Team:
    """A team directory. `prepare` selects the driver and creates reports/ and teammates.tsv, as every script needs."""

    def __init__(self, directory, prepare=True):
        self.dir = Path(os.path.realpath(directory))
        self.values = read_env_file(self.dir / "team.env")
        # HARNESS comes from team.env alone, never from the caller's environment
        self.harness = self.values.get("HARNESS") or "claude"
        self.ship = os.environ.get("ADMIRAL_SHIP") or self.values.get("ADMIRAL_SHIP", "")
        self.reg = self.dir / "teammates.tsv"
        self.reports = self.dir / "reports"
        self.driver = None
        if not prepare:
            return
        th = os.environ.get("TEAMMATE_HARNESS")
        if th:
            self.driver = self.select(th, "TEAMMATE_HARNESS")
        else:
            self.driver = self.select(self.harness, "HARNESS", str(self.dir / "team.env"))
        try:
            self.reports.mkdir(parents=True, exist_ok=True)
            self.reg.touch()
        except OSError:
            pass  # a writer's sandbox can't write here

    def get(self, key, default=""):
        """team.env's value, else the environment's; an empty value takes the default."""
        value = self.values[key] if key in self.values else os.environ.get(key, "")
        return value or DEFAULTS.get(key, default)

    def secret_backend(self):
        """The secret backend team.env records, "" without one; any other name is refused, never passed on."""
        value = self.values.get("SECRET_BACKEND", "")
        if value and value not in SECRET_BACKENDS:
            raise Refusal(
                f"SECRET_BACKEND '{value}' in {self.dir}/team.env is not a secret backend: use one of"
                f" {', '.join(SECRET_BACKENDS)}"
            )
        return value

    def number(self, key):
        try:
            return int(self.get(key))
        except ValueError:
            return int(DEFAULTS[key])

    @property
    def cmux(self):
        return self.get("CMUX") or self.get("CMUX_BUNDLED_CLI_PATH") or CMUX_DEFAULT

    def select(self, h, what="harness", where=""):
        """The Driver for harness `h`; a bad name raises a Refusal that says why."""
        if not HARNESS_NAME.fullmatch(h):
            place = f" in {where}" if where else ""
            raise Refusal(f"invalid {what} '{h}'{place}: use lowercase letters, digits and '-'")
        if h == "admiral":
            # as a harness, admiral would call itself
            raise Refusal(
                f"admiral is a host driver, not a harness: set {what} to the harness and ADMIRAL_SHIP to the ship"
            )
        own = DRIVERS / h
        if not own.is_dir():
            raise Refusal(f"no driver for harness {h} ({own})")
        return Driver(h, own, DRIVERS / "admiral" if self.ship else own)

    def drv(self, driver, op, *args, capture=False):
        return drv.run(driver.path, driver.th, op, [str(a) for a in args], capture=capture)

    def rows(self):
        return rows_of(self.reg)

    def field(self, name, n):
        """Column n of the last registry row for `name`."""
        return column(last_line_fields(self.reg, lambda f: column(f, 1) == name), n)

    def reg_harness(self, key):
        """(harness, raw column 6, Driver or None) for a teammate by name, else by id; a name wins over an id."""
        by_name = by_id = None
        for fields in self.rows():
            if column(fields, 1) == key:
                by_name = column(fields, 6)
            if column(fields, 2) == key:
                by_id = column(fields, 6)
        raw = by_name if by_name is not None else (by_id or "")
        h = raw or self.harness
        # column 6 is untrusted (a Copilot writer can write the team dir), so it goes through select
        try:
            return h, raw, self.select(h)
        except Refusal:
            return h, raw, None

    def open(self, name):
        """The open teammate `name`; refuses an unregistered or closed one."""
        mate = Teammate(name, self.field(name, 2), self.field(name, 4), self.field(name, 5))
        if not mate.id:
            raise Refusal(f"{name} is not registered in {self.reg}")
        if self.field(name, 3) == "closed":
            raise Refusal(f"{name} is closed; launch a new teammate instead")
        h, mate.hcol, mate.driver = self.reg_harness(name)
        if mate.driver is None:
            raise Refusal(f"bad harness '{h}' for {name} in the registry {self.reg}")
        return mate

    def append(self, *fields):
        with open(self.reg, "a", encoding="utf-8") as reg:
            reg.write(" ".join(fields) + "\n")

    def retasked(self, mate):
        """A new row resets the teammate's watchdog clock; a five-column row stays five columns."""
        extra = (mate.hcol,) if mate.hcol else ()
        self.append(mate.name, mate.id, str(int(time.time())), mate.viewer or "-", mate.workdir, *extra)
        print(f"{mate.name} re-tasked (session {mate.id})")


class Teammate:
    def __init__(self, name, session_id, viewer, workdir):
        self.name, self.id, self.workdir = name, session_id, workdir
        self.viewer = "" if viewer == "-" else viewer
        self.hcol = ""
        self.driver = None


def usage(doc):
    print(doc.strip())
    return USAGE


def utf8_stdio():
    """Windows gives a pipe the ANSI code page, which cannot encode a teammate's text."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and not stream.closed:
            stream.reconfigure(encoding="utf-8", errors=stream.errors)


def main(fn):
    """Run a script's main; a Refusal prints its message and exits with its code."""
    utf8_stdio()
    try:
        code = fn(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, flush=True)
        code = refusal.code
    sys.stdout.flush()
    sys.exit(code or 0)
