#!/usr/bin/env python3
"""usage: preflight.py <dir-or-env-file>
Static pre-flight checks for an unattended run. Reads settings from <dir>/team.env, <dir>/preflight.env, or the
env file given. Prints OK / WARN / FAIL per check; exits 1 if any FAIL. The live checks (each gated action
performed once, as the run's agents will perform it) are the probe's job (see SKILL.md).

The file is read as KEY=value lines and never executed or expanded. A key it doesn't set comes from the environment.
Settings (all optional; set what the run needs):
  REQUIRED_TOOLS  space-separated commands that must be on PATH (default: git)
  REPO            the repository (default: WORKTREE); BASE_BRANCH its base; BRANCH_PREFIX the run's branch prefix
  MODE            stack: CI must run on PRs based on BRANCH_PREFIX branches; anything else: on PRs based on BASE_BRANCH
  CI_WORKFLOW     workflow file or name; checked to run on PRs based on BRANCH_PREFIX branches
  TARGET_URL      a URL that must answer
  SECRETS         secret store service names that must exist (never the values)
  SCAN_DIR        a directory to scan for plaintext secrets (defaults to the settings dir)
"""

from __future__ import annotations

import glob
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS_NAMES = ("team.env", "preflight.env")
ASSIGNMENT = re.compile(r"\s*(?:export\s+)?([A-Za-z_]\w*)=(.*)")
SECRET_LITERAL = re.compile(rb"(password|passwd|secret|token)\s*[=:]\s*[^\s<$]{6,}")
NO_PR_TRIGGER = 2  # ci-branch-check.py's exit code
failures: list[str] = []


def ok(message: str) -> None:
    print(f"OK    {message}")


def warn(message: str) -> None:
    print(f"WARN  {message}")


def bad(message: str) -> None:
    failures.append(message)
    print(f"FAIL  {message}")


def run(*argv: str, stderr: int = subprocess.DEVNULL) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=stderr, errors="replace", check=False)
    except OSError:
        return subprocess.CompletedProcess(argv, 127, "", "")


def parse_value(raw: str) -> str:
    quote = raw[:1]
    if quote in ("'", '"') and quote in raw[1:]:
        return raw[1 : raw.index(quote, 1)]
    return re.split(r"\s+#", raw)[0].strip()


def read_settings(path: str) -> dict[str, str]:
    lines = Path(path).read_text(errors="replace").splitlines()
    return {m[1]: parse_value(m[2]) for m in map(ASSIGNMENT.match, lines) if m}


def check_repo(repo: str, base: str) -> None:
    if not os.path.isdir(repo):
        bad(f"repository {repo} missing")
        return
    ok(f"repository {repo}")
    if run("git", "-C", repo, "config", "user.email").stdout.strip():
        ok("git identity set")
    else:
        bad("git user.email not set")
    if base:
        if run("git", "-C", repo, "rev-parse", "--verify", "-q", f"origin/{base}").returncode:
            bad(f"base origin/{base} not found (git fetch?)")
        else:
            ok(f"base origin/{base} exists")


def find_workflow(folder: str, wanted: str) -> str:
    """Return the workflow file named or called `wanted`, or an empty string."""
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.y*ml"))):
        try:
            text = Path(path).read_text(errors="replace")
        except OSError:
            continue
        # compare names as literal strings: a name like "CI (iOS)" isn't a regex
        name = re.search(r"^name:(.*)$", text, re.M)
        if name and re.sub(r"^[\"']|[\"']$", "", name[1].strip()) == wanted:
            return path
    for path in (os.path.join(folder, wanted), os.path.join(folder, f"{wanted}.yml")):
        if os.path.isfile(path):
            return path
    return ""


def check_ci(folder: str, wanted: str, base: str, mode: str, prefix: str) -> None:
    workflow = find_workflow(folder, wanted)
    if not workflow:
        warn(f"CI workflow {wanted} not found in the repo (fine if the run adds it)")
        return
    name = os.path.basename(workflow)
    # Stacked PRs target the branch below them, so a filter naming only the base skips every PR above the first.
    stacked = mode == "stack" and prefix
    if not (stacked or base):
        ok(f"CI workflow {name} present")
        return
    branch, on = (f"{prefix}example", "the run's branches") if stacked else (base, base)
    done = run(sys.executable, str(HERE / "ci-branch-check.py"), workflow, branch, stderr=subprocess.STDOUT)
    message = done.stdout.rstrip("\n")
    # match the verdict too: a Python traceback also exits 1
    if done.returncode == 0:
        ok(f"CI {name}: {message}")
    elif done.returncode == 1 and message.startswith("NOT covered"):
        bad(f"CI {name}: {message}; PRs based on {on} would get no CI; fix the triggers first")
    elif done.returncode == NO_PR_TRIGGER and message.startswith("no pull_request trigger"):
        warn(f"CI {name}: {message}; check that its push trigger covers the run's branches")
    else:
        last = message.split("\n")[-1]
        bad(f"CI {name}: the branch check itself failed, so CI coverage is unknown: {last}")


def check_target(url: str) -> None:
    code = run("curl", "-s", "-o", os.devnull, "-w", "%{http_code}", "--max-time", "15", url).stdout
    if code.startswith(("2", "3")) or code in ("401", "403"):
        ok(f"target {url} reachable (HTTP {code})")
    else:
        bad(f"target {url} not reachable (HTTP {code})")


def check_secrets(services: list[str]) -> None:
    if run(sys.executable, str(HERE / "secret-backend.py")).returncode:
        bad("no secret backend on this machine, so the SECRETS items can't be checked")
        return
    store = shlex.quote(str(HERE / "secret-store.py"))
    for service in services:
        if run("security", "find-generic-password", "-s", service).returncode:
            command = f"python3 {store} {shlex.quote(service)}"
            bad(f"Keychain item {service} missing; the engineer runs, in their own terminal: {command}")
        else:
            ok(f"Keychain item {service} present")


def scan(folder: str, settings_arg: str) -> None:
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.env"))):
        name = os.path.basename(path)
        if name not in SETTINGS_NAMES and os.path.realpath(path) != settings_arg:
            bad(f"plaintext env file {name} in {folder}; move its secrets to the Keychain and delete it")
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            path = os.path.join(root, name)
            if not name.endswith((".md", ".env", ".txt")) or os.path.islink(path):
                continue
            try:
                data = Path(path).read_bytes()
            except OSError:
                continue
            if b"\0" not in data and any(map(SECRET_LITERAL.search, data.split(b"\n"))):
                warn(f"possible secret literal in {os.path.relpath(path, folder)}; check it")


def load(target: str) -> tuple[dict[str, str], str] | None:
    """Return the settings and the default scan folder, or None when `target` doesn't exist."""
    if os.path.isdir(target):
        found = [p for p in (os.path.join(target, n) for n in SETTINGS_NAMES) if os.path.isfile(p)]
        return read_settings(found[0]) if found else {}, target
    if os.path.isfile(target):
        return read_settings(target), os.path.dirname(target)
    return None


def check_tools(tools: list[str]) -> None:
    for tool in tools:
        if shutil.which(tool):
            ok(f"{tool} found")
        else:
            bad(f"{tool} not on PATH")
    if "gh" in tools:
        if run("gh", "auth", "status").returncode:
            bad("gh not authenticated (gh auth login)")
        else:
            ok("gh authenticated")


def main() -> int:
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    target = os.path.realpath(arg) if arg else ""
    loaded = load(target)
    if loaded is None:
        print(__doc__, end="", file=sys.stderr)
        return 5
    settings, default_scan = loaded

    def setting(key: str) -> str:
        return settings.get(key, os.environ.get(key, ""))

    check_tools(setting("REQUIRED_TOOLS").split() or ["git"])
    repo, base = setting("REPO") or setting("WORKTREE"), setting("BASE_BRANCH")
    if repo:
        check_repo(repo, base)
    wanted, folder = setting("CI_WORKFLOW"), os.path.join(repo, ".github", "workflows")
    if wanted and repo and os.path.isdir(folder):
        check_ci(folder, wanted, base, setting("MODE"), setting("BRANCH_PREFIX"))
    if setting("TARGET_URL"):
        check_target(setting("TARGET_URL"))
    if setting("SECRETS").split():
        check_secrets(setting("SECRETS").split())
    scan(setting("SCAN_DIR") or default_scan, target)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
