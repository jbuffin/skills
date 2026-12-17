#!/usr/bin/env python3
"""usage: copilot_lib.py supervise <team-dir> <session-id> <prompt>"""

import contextlib
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import supervisor
from team_env import Team, child_env, main, read_env_file, transcript_activity, usage, utf8_stdio

__all__ = ["Team", "main", "transcript_activity", "usage", "utf8_stdio"]

SCRIPTS = str(Path(__file__).resolve().parents[2])
READ_ONLY_NOTE = " Your final message is your report: write no files; the driver saves it."
REPORT_NAME = re.compile(r"[A-Za-z0-9._-]+")
SKILL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
START_WAIT = 10
SUPERVISE_ARGS = 4
PREFLIGHT_SCRIPTS = Path(__file__).resolve().parents[4] / "run-preflight" / "scripts"
SECRET_RUN = PREFLIGHT_SCRIPTS / "secret-run.py"
TOKEN_ITEM = "agent-team/copilot/github-token"
TOKEN_VAR = "COPILOT_GITHUB_TOKEN"
STORED = "stored"
MISSING = "missing"
# `secret-backend.py present`'s exit code for no such item
NOT_STORED = 3


def setting(team, key):
    """team.env's value, else the environment's; no defaults, so an unset MODEL means no --model."""
    return team.values[key] if key in team.values else os.environ.get(key, "")


def copilot_env(team):
    """A `copilot` call's environment: as sourcing did, team.env replaces a COPILOT_HOME the caller exports."""
    key = "COPILOT_HOME"
    over = {key: team.values[key]} if key in team.values and key in os.environ else {}
    # copilot has no flag that sets a variable, so the value rides the supervisor's environment into its shell
    backend = team.secret_backend()
    if backend:
        over["AGENT_TEAM_SECRET_BACKEND"] = backend
    return child_env(over)


def token_state(team):
    """STORED or MISSING when this Windows session has no Credential Manager and exports no token, else ""."""
    if sys.platform != "win32" or os.environ.get(TOKEN_VAR):
        return ""
    probe = [sys.executable, str(PREFLIGHT_SCRIPTS / "secret_win.py"), "probe"]
    try:
        done = subprocess.run(probe, stdin=subprocess.DEVNULL, capture_output=True, check=False)
        # any other answer, a failed probe included, leaves the call as it is
        if done.returncode or done.stdout.strip() != b"dpapi":
            return ""
        present = [sys.executable, str(PREFLIGHT_SCRIPTS / "secret-backend.py"), "present", TOKEN_ITEM]
        found = subprocess.run(
            present, env=copilot_env(team), stdin=subprocess.DEVNULL, capture_output=True, check=False
        )
    except OSError:
        return ""
    # any other failure means the store can't be read, which says nothing about the token
    return {0: STORED, NOT_STORED: MISSING}.get(found.returncode, "")


def with_token(argv, state, cwd=None):
    """argv, run by secret-run.py with the stored token in its environment when `state` is STORED."""
    if state != STORED:
        return argv
    # secret-run.py finds only .exe and .com by name, so it gets the program already resolved
    program, *args = supervisor.command(argv, cwd)
    program = shutil.which(program) or program
    return [sys.executable, str(SECRET_RUN), TOKEN_ITEM, TOKEN_VAR, "--", program, *args]


def run_repo(team):
    """The run's repository: REPO, or WORKTREE from an old team.env."""
    return setting(team, "REPO") or setting(team, "WORKTREE")


def home_dir():
    return os.path.expanduser("~")


def copilot_home(team):
    return setting(team, "COPILOT_HOME") or os.path.join(home_dir(), ".copilot")


def state_path(team_dir, session_id):
    return os.path.join(str(team_dir), f"copilot-{session_id}")


def state_get(path, key):
    """The last `key=` line's value in a state file, or ""."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    value = ""
    for line in text.split("\n"):
        name, sep, rest = line.partition("=")
        if sep and name == key:
            value = rest
    return value


def state_num(path, key):
    """A state file's integer, or None: a writer can edit the file, so only digits reach arithmetic or a signal."""
    value = state_get(path, key)
    return int(value) if value.isascii() and value.isdigit() else None


def state_put(path, key, value):
    try:
        lines = [ln for ln in Path(path).read_text(encoding="utf-8", errors="replace").split("\n") if ln]
    except OSError:
        lines = []
    lines = [ln for ln in lines if not ln.startswith(key + "=")] + [f"{key}={value}"]
    write_atomic(path, "\n".join(lines) + "\n")


def write_atomic(path, text):
    tmp = f"{path}.tmp"
    Path(tmp).write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def session_files(team_dir):
    """State files, not their .out, .err, .rc or .tmp sidecars."""
    return sorted(
        p
        for p in glob.glob(os.path.join(glob.escape(str(team_dir)), "copilot-*"))
        if "." not in os.path.basename(p) and os.path.isfile(p)
    )


def events_path(session_id):
    return os.path.join(home_dir(), ".copilot", "session-state", session_id, "events.jsonl")


def mtime(path):
    return int(os.stat(path).st_mtime)


def job_of(state):
    """The record of the Job Object a session's turns run in on Windows."""
    return {"name": supervisor.job_name(os.path.basename(state)[len("copilot-") :])}


def alive(state):
    """Is the recorded process still alive and still the leader of the recorded group?"""
    if supervisor.WINDOWS:
        return supervisor.alive(job_of(state))
    pid, pgid = state_num(state, "pid"), state_num(state, "pgid")
    if pid is None or pgid is None or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return os.getpgid(pid) == pgid
    except (OSError, OverflowError):
        return False


def signal_group(pgid, sig):
    with contextlib.suppress(OSError, OverflowError):
        os.killpg(pgid, sig)


def exit_code(returncode):
    return 128 - returncode if returncode < 0 else returncode


def extra_dirs(team_env):
    """The scripts dir, then each existing absolute PREFLIGHT_SCRIPTS and TEAM_SCRIPTS of team.env, once each."""
    values = read_env_file(team_env)
    dirs = [SCRIPTS]
    for key in ("PREFLIGHT_SCRIPTS", "TEAM_SCRIPTS"):
        found = values.get(key, "")
        if found.startswith("/") and os.path.isdir(found) and found not in dirs:
            dirs.append(found)
    return dirs


READ_COMMANDS = ("git log", "git show", "git diff", "git status", "gh pr view", "gh pr diff", "gh issue view")
# Copilot on Windows has no bash tool
SHELL_TOOL = "powershell" if sys.platform == "win32" else "bash"


def python_name():
    """The bare interpreter name when PATH resolves it to the running one, else its path."""
    name = "python" if SHELL_TOOL == "powershell" else "python3"
    found = shutil.which(name)
    try:
        if found and os.path.samefile(found, sys.executable):
            return name
    except OSError:
        pass
    return sys.executable


def python_command(argv):
    """A command line running the script argv[0] with this Python, for PowerShell on Windows."""
    program = python_name()
    if SHELL_TOOL != "powershell":
        return shlex.join([program, *argv])
    # PowerShell runs a quoted path only after "&", and a bare word only unquoted
    head = f"& {powershell_quote(program)}" if program == sys.executable else program
    return " ".join([head, *map(powershell_quote, argv)])


def powershell_quote(arg):
    # any of these quotes ends a PowerShell single-quoted string unless doubled
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", arg) + "'"


READ_ONLY_TOOL_FLAGS = ("--available-tools", SHELL_TOOL, "view", "glob", "grep", "--deny-tool=write", "--allow-tool")
READ_ONLY_TOOL_FLAGS += tuple(f"shell({c})" for c in READ_COMMANDS)


def flags(read_only, session_id, model="", effort="", dirs=()):
    """The `copilot` flags before -p: anything but "0" fails closed to read-only. Variadic flags come last."""
    out = ["--no-ask-user", "-s", "--session-id", session_id]
    if model and model != "-":
        out += ["--model", model]
    if effort:
        out += ["--reasoning-effort", effort]
    if dirs:
        out += ["--add-dir", dirs[0]]
    if read_only != "0":
        return [*out, *READ_ONLY_TOOL_FLAGS]
    for found in dirs[1:]:
        if found != dirs[0]:
            out += ["--add-dir", found]
    out += ["--available-tools", SHELL_TOOL, "view", "edit", "create", "glob", "grep"]
    out += ["--allow-all-tools", "--deny-tool"]
    return out + [f"shell({c}:*)" for c in ("git push", "gh pr merge", "gh pr create", "gh api", "gh issue")]


def report(events, output):
    """A read-only turn's final message: the last one after the last session.resume, else the output."""
    message = ""
    try:
        text = Path(events).read_text(encoding="utf-8", errors="replace")
        entries = [json.loads(line) for line in text.split("\n") if line.strip()]
        if all(isinstance(e, dict) or e is None for e in entries):
            start = max((i for i, e in enumerate(entries) if e and e.get("type") == "session.resume"), default=0)
            for entry in entries[start:]:
                data = entry.get("data") if entry else None
                content = data.get("content") if isinstance(data, dict) else None
                if entry and entry.get("type") == "assistant.message" and isinstance(content, str) and content:
                    message = content
    except (OSError, ValueError):
        message = ""
    if not message:
        try:
            message = Path(output).read_text(encoding="utf-8", errors="replace")
        except OSError:
            message = ""
    return message.rstrip("\n")


def run_turn(team, argv, cwd, out, err):
    """Runs copilot to its end, its output in two files: its exit code, 127 when it can't start, None without cwd."""
    try:
        done = subprocess.run(
            with_token(supervisor.command(["copilot", *argv], cwd), token_state(team)),
            cwd=cwd,
            env=copilot_env(team),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            check=False,
        )
    except OSError as problem:
        if not os.path.isdir(cwd):
            return None
        err.write(f"{problem}\n".encode())
        return 127
    return exit_code(done.returncode)


def supervise(team_dir, session_id, prompt):
    """Runs one turn; a read-only session's final message becomes its report, then .rc says the turn ended."""
    team = Team(team_dir, prepare=False)
    state = state_path(team.dir, session_id)
    name, workdir, read_only = (state_get(state, k) for k in ("name", "workdir", "ro"))
    dirs = [str(team.dir), *extra_dirs(team.dir / "team.env")]
    argv = flags(read_only, session_id, state_get(state, "model"), state_get(state, "effort"), dirs)
    if not os.path.isdir(workdir):
        return 1
    with open(f"{state}.out", "wb") as out, open(f"{state}.err", "wb") as err:
        code = run_turn(team, [*argv, "-p", prompt], workdir, out, err)
    if code is None:
        return 1
    if read_only != "0" and code == 0 and REPORT_NAME.fullmatch(name) and not name.startswith("."):
        message = report(events_path(session_id), f"{state}.out")
        if message:
            with contextlib.suppress(OSError):
                write_atomic(f"{team.reports / name}.md", message + "\n")
                Path(f"{team.reports / name}.done").touch()
    write_atomic(f"{state}.rc", f"{code}\n")
    return code


def start(team, session_id, prompt, resume=False):
    """Starts a turn as a detached supervisor; False, after saying why, when copilot exits at once."""
    state = state_path(team.dir, session_id)
    before = Path(state).read_text(encoding="utf-8", errors="replace") if supervisor.WINDOWS else ""
    state_put(state, "stopped", "")
    Path(f"{state}.rc").unlink(missing_ok=True)
    argv = [sys.executable, str(Path(__file__).resolve()), "supervise", str(team.dir), session_id, prompt]
    if supervisor.WINDOWS:
        try:
            with open(f"{state}.err", "wb") as err:
                proc = supervisor.spawn(argv, job_of(state)["name"], None, env=copilot_env(team), stderr=err)
        except supervisor.NoBreakaway:
            write_atomic(state, before)
            raise
        except OSError as problem:
            first = Path(f"{state}.err").read_text(encoding="utf-8", errors="replace").split("\n")[0]
            print(f"couldn't start copilot: {first or problem}")
            return False
    else:
        proc = subprocess.Popen(
            argv,
            env=copilot_env(team),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    state_put(state, "pid", proc.pid)
    state_put(state, "pgid", proc.pid)
    state_put(state, "started", int(time.time()))
    if resume:
        state_put(state, "resumed", int(time.time()))
    for _ in range(START_WAIT):
        if os.path.exists(f"{state}.rc"):
            break
        time.sleep(0.1)
    code = ""
    if os.path.exists(f"{state}.rc"):
        code = Path(f"{state}.rc").read_text(encoding="utf-8", errors="replace").strip()
        if code == "0":
            return True
    else:
        proc.poll()
        if alive(state):
            return True
    first = ""
    if os.path.exists(f"{state}.err"):
        first = Path(f"{state}.err").read_text(encoding="utf-8", errors="replace").split("\n")[0]
    print(f"copilot exited at once{f' with {code}' if code else ''}: {first}")
    return False


def prompt_for(name, message_file, read_only):
    note = READ_ONLY_NOTE if read_only else ""
    return f"You are teammate {name}. Read {message_file} and do exactly what it says.{note}"


def one_level(pattern):
    return sorted(p for p in glob.glob(pattern) if os.path.isfile(p))


def version_key(version, path):
    """`sort -t. -k1,1n -k2,2n -k3,3n` of `<version> <path>`, then the whole line."""
    line = f"{version} {path}"
    fields = [*line.split(".", 2), "", ""]
    numbers = [int(m.group(0)) if (m := re.match(r"\s*\d+", f)) else 0 for f in fields[:3]]
    return (*numbers, line)


def skill_list(team, repo):
    """(name, file or "-") pairs, unsorted, a name possibly repeated; built-in agents such as /security-review count."""
    ch = glob.escape(copilot_home(team))
    pairs = []
    bases = [os.path.join(ch, "skills"), os.path.join(glob.escape(home_dir()), ".agents", "skills")]
    if repo:
        bases += [os.path.join(glob.escape(repo), d, "skills") for d in (".github", ".agents", ".claude")]
    for base in bases:
        pairs += [(Path(f).parent.name, f) for f in one_level(os.path.join(base, "*", "SKILL.md"))]
    # older versions stay under pkg/<platform>/<version> after an upgrade
    versions = [Path(p).parent for p in glob.glob(os.path.join(ch, "pkg", "*", "*", "definitions")) if os.path.isdir(p)]
    if not versions:
        return pairs
    newest = max(versions, key=lambda v: version_key(v.name, str(v)))
    for entry in sorted(glob.glob(os.path.join(glob.escape(str(newest)), "builtin-skills", "*"))):
        skill = os.path.join(entry, "SKILL.md")
        pairs.append((os.path.basename(entry), skill if os.path.isfile(skill) else "-"))
    for agent in sorted(glob.glob(os.path.join(glob.escape(str(newest)), "definitions", "*.agent.yaml"))):
        pairs.append((os.path.basename(agent).rsplit(".", 1)[0].rsplit(".", 1)[0], agent))
    return pairs


def run(argv):
    if len(argv) == SUPERVISE_ARGS and argv[0] == "supervise":
        return supervise(argv[1], argv[2], argv[3])
    return usage(__doc__)


if __name__ == "__main__":
    main(run)
