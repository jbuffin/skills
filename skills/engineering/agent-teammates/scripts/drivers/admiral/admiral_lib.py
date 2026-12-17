"""Shared by the Admiral driver's operations: the `admiral` CLI, harness operations and the launch helpers."""

import calendar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[1] / "codex"))
sys.path.append(str(Path(__file__).resolve().parents[1] / "copilot"))

import drv
from admiral_dock import dock_env
from advisor_family import advisor_same_family
from codex_lib import secret_args
from copilot_lib import READ_ONLY_TOOL_FLAGS, SHELL_TOOL
from platform_paths import exe
from team_env import DRIVERS, HARNESS_NAME, SCRIPTS, Refusal, Team, column, main, usage

__all__ = [
    "MEMBER_RULE",
    "NAME_RE",
    "NAME_RULE",
    "NO_MEMBER_ADMIRAL",
    "OLD_ADMIRAL",
    "READ_ONLY_TOOL_FLAGS",
    "SHELL_TOOL",
    "Refusal",
    "Team",
    "advisor_same_family",
    "column",
    "dock_env",
    "exe",
    "main",
    "secret_args",
    "usage",
]

USAGE = 5
MISSING_OP = 127
NAME_RULE = "lowercase letters and digits, with '-' inside (not first)"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
RFC3339 = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)")
MEMBER_RULE = "lowercase letters and digits, with '-' inside (not first or last), up to 64 characters"
OLD_ADMIRAL = "admiral crew launch has no --arg: Admiral newer than 0.3.0 is needed (main at 992f678 or later)"
NO_MEMBER_ADMIRAL = "admiral crew launch has no --member: a newer Admiral is needed to launch a crew member"
UNSAFE_QUOTE = re.compile(r"[^A-Za-z0-9_.,/:+=%@~\u0080-\U0010ffff-]")


def on_path():
    return shutil.which("admiral") is not None


def ship_arg(team):
    """`--ship` for an `admiral` call. Under autopilot Admiral refuses it unless the caller's own env has the ship."""
    if team.ship and (os.environ.get("ADMIRAL_SHIP") or team.get("ADMIRAL_AUTOPILOT") != "1"):
        return ["--ship", team.ship]
    return []


def autopilot_refusal(team):
    """Why this teammate can't be a crew boat under autopilot on Windows, else None."""
    th = team.driver.th
    if sys.platform != "win32" or team.get("ADMIRAL_AUTOPILOT") != "1" or th not in ("codex", "copilot"):
        return None
    return (
        f"Admiral doesn't accept {th} crew boats under autopilot on Windows yet (jbuffin/admiral#1152): "
        "use a claude teammate"
    )


def admiral_text(args):
    """(exit code, stdout and stderr together) of an `admiral` call; 127 when it can't start."""
    try:
        done = subprocess.run(
            [exe("admiral"), *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return MISSING_OP, ""
    return done.returncode, done.stdout


def crew_list(team):
    """`admiral crew list --json` stdout for the ship, or None when the call fails."""
    try:
        done = subprocess.run(
            [exe("admiral"), "crew", "list", "--json", *ship_arg(team)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def crew_usage():
    """Admiral has no version flag and 0.3.0 lacks --arg, so the undocumented usage text is what tells."""
    return admiral_text(["crew"])[1]


def crew_takes(flag):
    """Without a `crew launch` line in the usage text, give Admiral the benefit of the doubt."""
    text = crew_usage()
    return "crew launch" not in text or flag in text


def replace_file(path, text):
    """Write `path` by rename: a writer can plant a symlink in the team dir, and a plain write would follow it."""
    handle, temp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
        out.write(text)
    os.replace(temp, path)


def epoch(stamp):
    """An RFC 3339 time as epoch seconds, else None. 3.9's fromisoformat takes neither Z nor Go's fractions."""
    found = RFC3339.fullmatch(stamp or "")
    if not found:
        return None
    base = calendar.timegm(time.strptime(found.group(1), "%Y-%m-%dT%H:%M:%S"))
    zone = found.group(3)
    offset = 0 if zone == "Z" else (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return base - offset + float(found.group(2) or 0)


def boats_named(listing, name):
    """The boats of a `crew list --json` listing called `name`; ValueError for anything but a list of objects."""
    boats = json.loads(listing)
    if not isinstance(boats, list):
        raise ValueError("not a list")
    found = []
    for boat in boats:
        if boat is None:
            continue
        if not isinstance(boat, dict):
            raise ValueError("not a boat")
        if boat.get("name") == name:
            found.append(boat)
    return found


def harness_driver(directory):
    """The run harness's driver. team.env is read and never prepared, so the run dir is untouched."""
    h = Team(directory, prepare=False).harness
    if not HARNESS_NAME.fullmatch(h):
        print(f"invalid HARNESS '{h}' in {directory}/team.env: use lowercase letters, digits and '-'", file=sys.stderr)
        sys.exit(USAGE)
    if h == "admiral":
        print(
            "admiral is a host driver, not a harness: set HARNESS to the harness and ADMIRAL_SHIP to the ship",
            file=sys.stderr,
        )
        sys.exit(USAGE)
    return DRIVERS / h


def hop(driver, op, args, *, capture=False, merge=False, env=None):  # noqa: PLR0913
    """Run a harness driver's operation; returns (exit code, stdout or ""). 127 when it has neither <op>.py nor <op>."""
    argv = drv.command(driver, op)
    if argv is None:
        return MISSING_OP, ""
    sys.stdout.flush()
    done = subprocess.run(
        [*argv, *map(str, args)],
        env=env,
        stdout=subprocess.PIPE if capture or merge else None,
        stderr=subprocess.STDOUT if merge else None,
        text=True,
        errors="replace",
        check=False,
    )
    return done.returncode, done.stdout or ""


def hop_exec(driver, op, args):
    """Replace this process with the harness driver's operation, so its exit code and stderr are the caller's own."""
    argv = drv.command(driver, op)
    if argv is None:
        sys.exit(MISSING_OP)
    sys.stdout.flush()
    sys.stderr.flush()
    argv += map(str, args)
    if sys.platform == "win32":
        # Windows' execv ends this process before the new one finishes, which loses its exit code
        sys.exit(subprocess.run(argv, check=False).returncode)
    os.execv(argv[0], argv)


def run_harness_op(op, doc):
    """has-skill, list-skills and advisor-probe: the crew boats run the run harness in the coordinator's environment."""
    argv = sys.argv[1:]
    if not argv or not os.path.isdir(argv[0]):
        print(doc.strip())
        sys.exit(USAGE)
    hd = harness_driver(argv[0])
    if op == "advisor-probe" and drv.command(hd, op) is None:
        print(f"ADVISOR n/a ({hd.name})")
        sys.exit(0)
    hop_exec(hd, op, argv)


def toml_str(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def cp_get(path, key):
    """The raw value after `=` on the last `key=` line of a team.env, read as data: no quotes or comments stripped."""
    value = ""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return value
    for line in text.split("\n"):
        name, sep, rest = line.partition("=")
        if sep and name == key:
            value = rest
    return value


def cp_extra_dirs(team_env_file):
    """The scripts dir, plus PREFLIGHT_SCRIPTS and TEAM_SCRIPTS from team.env when each is an absolute directory."""
    dirs = [str(SCRIPTS)]
    for key in ("PREFLIGHT_SCRIPTS", "TEAM_SCRIPTS"):
        value = cp_get(team_env_file, key)
        if os.path.isabs(value) and os.path.isdir(value) and value not in dirs:
            dirs.append(value)
    return dirs


def zsh_quote(value):
    """The text as zsh's `${(q-)value}` writes it: single quotes only around what needs them."""
    parts = value.split("'")
    return "\\'".join(f"'{p}'" if UNSAFE_QUOTE.search(p) or (not p and len(parts) == 1) else p for p in parts)
