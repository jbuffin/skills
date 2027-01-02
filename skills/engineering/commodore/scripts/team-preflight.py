#!/usr/bin/env python3
"""usage: team-preflight.py <run-dir>    (run in the background: the advisor probes take 15 s to 5 min)
The team checks (runtime, mode, gh-stack, advisor, worktrees, role skills, each locked member's harness), then
run-preflight's. Prints OK / WARN / FAIL; exits 1 if any FAIL. An advisor that is off is a WARN, never a FAIL.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

import drv
import stack_fallback
from advisor_family import advisor_same_family
from host_os import exe, utf8_stdio, which
from team_env import Team

SKILLS = Path(os.path.realpath(__file__)).parent.parent.parent
TEAMMATES = SKILLS / "agent-teammates" / "scripts"
USAGE = 5
TERMINATED = 143
MIN_STACK = (0, 2, 0)
HARNESS_NAME = re.compile(r"[a-z0-9-]+")
MODEL_LINE = re.compile(r"MODEL_([A-Za-z0-9_]+)=")
CAST_ROLES = (
    "implementer",
    "test-writer",
    "reviewer",
    "security-reviewer",
    "brief-checker",
    "triager",
    "target-steward",
    "scribe",
    "fix-checker",
)
# crew.py cast's lines that are not the reason for a failure: its issue lines and the usage text of a bad call.
NOT_A_REASON = ("WARN", "ERROR", "UNAVAILABLE", "usage:", "labels:", "--admiral")
DEFAULT_SETUP_SKIP = ".DS_Store .vscode .idea coverage"


class Report:
    def __init__(self):
        self.failed = False

    def ok(self, text):
        print(f"OK    {text}", flush=True)

    def warn(self, text):
        print(f"WARN  {text}", flush=True)

    def bad(self, text):
        print(f"FAIL  {text}", flush=True)
        self.failed = True


def lines_of(text):
    """The lines of `text` without its trailing line breaks."""
    return text.rstrip("\n").split("\n") if text.rstrip("\n") else []


def last_line(text):
    return text.split("\n")[-2 if text.endswith("\n") else -1] if text else ""


def captured(argv, env=None):
    """(exit code, stdout and stderr together) of argv; 127 when it can't start."""
    try:
        done = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            env=env,
            check=False,
        )
    except OSError as err:
        return 127, f"{err}\n"
    return done.returncode, done.stdout


def quiet_ok(argv):
    try:
        done = subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except OSError:
        return False
    return done.returncode == 0


def stack_version():
    """gh-stack's version from `gh extension list`, as a tuple of numbers, or None when it isn't installed."""
    gh = which("gh")
    rc, out = captured([gh, "extension", "list"]) if gh else (127, "")
    found = ""
    for line in out.splitlines() if rc == 0 else []:
        if "gh-stack" in line and line.split():
            found = line.split()[-1].replace("v", "")
    numbers = re.findall(r"\d+", found)
    return tuple(int(n) for n in numbers) if found else None


def check_harness(team, run_arg, out):
    """Run the harness's preflight op; returns (harness, driver dir), the driver None when the harness is unusable."""
    harness = team.values.get("HARNESS") or "claude"
    if not HARNESS_NAME.fullmatch(harness):
        out.bad(f"invalid HARNESS '{harness}' in team.env: use lowercase letters, digits and '-'")
        return harness, None
    driver = TEAMMATES / "drivers" / harness
    done = subprocess.run(
        [sys.executable, str(TEAMMATES / "detect-harness.py")],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    detected = [line for line in done.stdout.splitlines() if line]
    if not (driver / "driver.env").is_file():
        out.bad(f"HARNESS={harness} in team.env has no driver (looked in {driver})")
        return harness, None
    if harness not in detected:
        found = " ".join(detected) or "no supported harness"
        out.bad(
            f"HARNESS={harness} in team.env, but this environment is {found}; start the run from {harness}, "
            "or fix HARNESS in team.env"
        )
        return harness, None
    if drv.command(driver, "preflight") is not None and drv.run(driver, harness, "preflight", [run_arg])[0]:
        out.failed = True
    return harness, driver


def locked_harnesses(team, harness):
    """{locked harness: [roles]} in the order of first use, for the roles whose HARNESS_<ROLE> names another harness."""
    locked = {}
    for role in CAST_ROLES:
        lh = team.values.get("HARNESS_" + role.upper().replace("-", "_"), "")
        if lh and lh != harness:
            locked.setdefault(lh, []).append(role)
    return locked


def check_locked(run_arg, locked, out):
    """Each locked harness gets its own driver's preflight, never the Admiral host driver's, even inside a ship."""
    for lh, roles in locked.items():
        lfail = False
        driver = TEAMMATES / "drivers" / lh
        if not HARNESS_NAME.fullmatch(lh) or lh == "admiral" or not (driver / "driver.env").is_file():
            print(f"[{lh}] FAIL  no driver for harness '{lh}'", flush=True)
            lfail = True
        else:
            argv = drv.command(driver, "preflight")
            if argv is not None:
                rc, text = captured([*argv, run_arg], env=dict(os.environ, TEAMMATE_HARNESS=lh))
                lfail = lfail or rc != 0
                show(lh, text)
            rc, text = captured([sys.executable, str(TEAMMATES / "harness-available.py"), run_arg, lh])
            lfail = lfail or rc != 0
            show(lh, text)
        if lfail:
            out.bad(f"locked harness {lh} (roles: {', '.join(roles)}) failed preflight: put it in the decision batch")


def show(prefix, text):
    for line in lines_of(text):
        print(f"[{prefix}] {line}", flush=True)


def check_viewer(team, out):
    viewer = team.get("VIEWER")
    if viewer == "cmux" and sys.platform != "darwin":
        out.warn("VIEWER=cmux but cmux is macOS-only; set VIEWER=tmux or none. Teammates run without panes")
    elif viewer == "cmux":
        cmux, workspace = team.get("CMUX"), team.get("CMUX_WORKSPACE")
        if workspace and os.access(cmux, os.X_OK) and quiet_ok([cmux, "list-panes", "--workspace", workspace]):
            out.ok(f"cmux viewer: workspace {workspace} found")
        else:
            out.warn(
                f"VIEWER=cmux but workspace '{workspace}' not found (cmux identify); "
                "teammates still run, just without panes"
            )
    elif viewer == "tmux":
        if team.get("TMUX"):
            out.ok("tmux viewer: inside tmux")
        else:
            out.warn("VIEWER=tmux but this session isn't inside tmux; teammates still run, just without panes")


def check_mode(team, repo, out):
    mode = team.get("MODE")
    if not mode:
        out.warn("MODE not set in team.env (single / stack / independent / pr)")
    if mode != "stack":
        return
    version = stack_version()
    if version is not None and version >= MIN_STACK:
        out.ok(f"gh-stack {'.'.join(map(str, version))} (shares stack tracking across worktrees)")
    else:
        problem = (
            "gh stack missing (gh extension install github/gh-stack)"
            if version is None
            else f"gh-stack {'.'.join(map(str, version))} keeps stack tracking per worktree; "
            "one worktree per unit needs >= 0.2.0 (gh extension upgrade gh-stack)"
        )
        approved = stack_fallback.resolve(team.dir, team.values)[0]
        if approved:
            out.warn(f"{problem}; {approved}")
        else:
            out.bad(problem)
    done = subprocess.run(
        [exe("git"), "-C", repo, "config", "rerere.enabled"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.stdout.strip() == "true":
        out.ok("rerere enabled")
    else:
        out.warn("git rerere off (git config rerere.enabled true helps stack rebases)")


def probe_models(team, run_file, harness):
    """[(model, roles)] to check: the default model, then each MODEL_<ROLE> the team.env sets, locked roles aside."""
    models = {}
    out_of_scope = []

    def add(model, role):
        models[model] = [*models.get(model, []), role]

    add(team.get("MODEL"), "default")
    seen = []
    for line in run_file.read_text(encoding="utf-8", errors="replace").splitlines():
        match = MODEL_LINE.match(line)
        if match and match.group(1) not in seen:
            seen.append(match.group(1))
    for var in seen:
        role = var.lower().replace("_", "-")
        lh = team.values.get("HARNESS_" + var, "")
        if lh and lh != harness:
            out_of_scope.append(f"ADVISOR n/a ({role} locked to {lh})")
            continue
        model = team.get("MODEL_" + var)
        if model:
            add(model, role)
    return models, out_of_scope


def run_probes(argv_for, models, harness):
    """Start one probe per model in parallel, then collect each one's last output line and exit code in order."""
    workdir = tempfile.mkdtemp()
    procs = []

    def stop(_signum, _frame):
        live = [proc for proc in procs if proc is not None]
        for proc in live:
            proc.terminate()
        for proc in live:
            proc.wait()
        shutil.rmtree(workdir, ignore_errors=True)
        sys.exit(TERMINATED)

    signals = [signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGHUP", None)]
    for sig in filter(None, signals):
        signal.signal(sig, stop)
    results = []
    try:
        for i, model in enumerate(models):
            path = Path(workdir) / str(i)
            try:
                with open(path, "w", encoding="utf-8") as sink:
                    procs.append(
                        subprocess.Popen(
                            argv_for(model),
                            stdout=sink,
                            stderr=subprocess.STDOUT,
                            env=dict(os.environ, TEAMMATE_HARNESS=harness),
                        )
                    )
            except OSError:
                procs.append(None)
        for i, proc in enumerate(procs):
            rc = proc.wait() if proc is not None else 127
            text = (Path(workdir) / str(i)).read_text(encoding="utf-8", errors="replace")
            results.append((last_line(text), rc))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        for sig in filter(None, signals):
            signal.signal(sig, signal.SIG_DFL)
    return results


def check_advisor(team, run_arg, harness, driver, out):
    """The advisor comes on silently or not at all in a background session, so probe each distinct teammate model."""
    advisor = team.get("ADVISOR")
    seam = team.get("ADVISOR_PROBE")
    if advisor == "none":
        out.ok("advisor check skipped (ADVISOR=none)")
        return
    if driver is None:
        return
    op = drv.command(driver, "advisor-probe")
    if not seam and op is None:
        out.ok(f"ADVISOR n/a ({harness})")
        return
    models, skipped = probe_models(team, team.dir / "team.env", harness)
    for line in skipped:
        out.ok(line)
    to_probe = []
    for model, roles in models.items():
        if advisor_same_family(model, advisor):
            out.ok(f"no advisor for {model} ({', '.join(roles)}): same family as ADVISOR={advisor}, by design")
        else:
            to_probe.append(model)
    base = [seam] if seam else op
    results = run_probes(lambda model: [*base, run_arg, model], to_probe, harness)
    for model, (line, rc) in zip(to_probe, results):
        roles = ", ".join(models[model])
        if line.startswith("ADVISOR ON "):
            out.ok(f"advisor on for {model} ({roles})")
        elif not line:
            out.warn(f"ADVISOR OFF: {model} ({roles}): probe printed nothing (exit {rc})")
        else:
            prefix = f"ADVISOR OFF {model}: "
            out.warn(f"ADVISOR OFF: {model} ({roles}): {line[len(prefix) :] if line.startswith(prefix) else line}")


def top_level_ignored(repo):
    """Top-level ignored files and directories of the checkout, directories without their trailing slash."""
    done = subprocess.run(
        [exe("git"), "-C", repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    names = []
    for line in done.stdout.splitlines() if done.returncode == 0 else []:
        if "/" not in line:
            names.append(line)
        elif line.endswith("/") and line.count("/") == 1:
            names.append(line[:-1])
    return names


def normal(path):
    """`path` with one spelling of its separators and, on Windows, of its case."""
    return os.path.normcase(os.path.normpath(path))


def check_worktrees(team, repo, out):
    worktrees = team.get("WORKTREES_DIR") or f"{repo}/.claude/worktrees"
    if normal(worktrees).startswith(normal(repo) + os.sep):
        below = os.path.normpath(worktrees)[len(os.path.normpath(repo)) + 1 :].replace(os.sep, "/")
        git = which("git")
        if git and quiet_ok([git, "-C", repo, "check-ignore", "-q", below + "/probe"]):
            out.ok("worktrees dir is git-ignored")
        else:
            out.warn(
                f"worktrees dir {worktrees} is inside the repo but not git-ignored; "
                "it will show as untracked in the engineer's checkout"
            )
    # git worktree add brings only tracked files, so ignored files the build reads must be listed.
    if not os.path.isdir(repo):
        return
    setup = team.get("WORKTREE_SETUP")
    for entry in setup.split():
        path = entry.split(":", 1)[-1]
        if os.path.exists(f"{repo}/{path}"):
            out.ok(f"WORKTREE_SETUP {entry} present in the checkout")
        else:
            out.bad(f"WORKTREE_SETUP {entry}: {repo}/{path} missing")
    # Unlike the other settings, an empty WORKTREE_SETUP_SKIP means skip nothing.
    skip = team.values.get("WORKTREE_SETUP_SKIP", os.environ.get("WORKTREE_SETUP_SKIP", DEFAULT_SETUP_SKIP))
    unlisted = [
        name
        for name in top_level_ignored(repo)
        if name
        and name != ".claude"
        and not normal(f"{repo}/{name}").startswith(normal(worktrees))
        and f" {name} " not in f" {skip} "
        and f":{name} " not in f" {setup} "
    ]
    if unlisted:
        out.warn(
            f"ignored in the checkout, so absent from new worktrees: {', '.join(unlisted)}. "
            "Add each one the build or tests read to WORKTREE_SETUP (copy: or clone:)"
        )


def check_cast(run_arg, out):
    """crew.py cast's warnings pass through; its errors, and any other failure, fail the preflight."""
    done = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "crew.py"), "cast", "--run", run_arg],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    lines = [line for line in done.stderr.splitlines() if line]
    for line in lines:
        if line.startswith("WARN"):
            print(line, flush=True)
    if not done.returncode:
        return
    errors = [line for line in lines if line.startswith("ERROR")]
    for line in errors:
        out.bad(f"crew: {line.removeprefix('ERROR ')}")
    # A bad call prints its reason, then the usage text: report the first line that isn't usage.
    reasons = [line for line in lines if not (line.startswith(NOT_A_REASON) or line[0].isspace())]
    # exit 4: a locked harness is unavailable; the first UNAVAILABLE line is the reason
    unavailable = [line for line in lines if line.startswith("UNAVAILABLE")]
    if unavailable:
        out.bad(f"crew: {unavailable[0]}")
    if not errors and not unavailable:
        out.bad(f"crew: {reasons[0] if reasons else f'crew.py cast exited {done.returncode}'}")


def run(argv):
    if len(argv) < 1 or not argv[0] or not os.path.isfile(os.path.join(argv[0], "team.env")):
        print(__doc__.strip())
        return USAGE
    sys.stdout.reconfigure(line_buffering=True)
    run_arg = argv[0]
    # HARNESS and HARNESS_<ROLE> come from team.env alone, never from the caller's environment.
    # Not a preparing Team: that would create teammates.tsv and reports/ in the run directory.
    team = Team(run_arg, prepare=False)
    out = Report()
    repo = team.get("REPO") or team.get("WORKTREE")
    harness, driver = check_harness(team, run_arg, out)
    check_locked(run_arg, locked_harnesses(team, harness), out)
    check_viewer(team, out)
    check_mode(team, repo, out)
    check_advisor(team, run_arg, harness, driver, out)
    check_worktrees(team, repo, out)
    check_cast(run_arg, out)
    skills = team.get("SKILLS_DIR") or str(SKILLS)
    sys.stdout.flush()
    done = subprocess.run([sys.executable, f"{skills}/run-preflight/scripts/preflight.py", run_arg], check=False)
    return 1 if out.failed or done.returncode else 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
