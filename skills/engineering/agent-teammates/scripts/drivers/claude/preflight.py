#!/usr/bin/env python3
"""usage: preflight.py <run-dir>   (see ../CONTRACT.md)"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from claude_lib import (
    LOGIN,
    PREFLIGHT_SCRIPTS,
    TOKEN,
    TOKEN_ITEM,
    Team,
    claude_env,
    config_dir,
    credential,
    exe,
    explicit_config_dir,
    quiet,
    run_claude,
    run_repo,
    utf8_stdio,
)
from platform_paths import covers, real

ARGS = 2
BYPASS = "bypassPermissions"
WINDOWS_FLOOR = (2, 1, 257)


def load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def global_configs(cfg):
    """Claude Code's .claude.json: in CLAUDE_CONFIG_DIR when one is set, else in the home folder."""
    return [load(os.path.join(cfg, ".claude.json")), load(os.path.expanduser("~/.claude.json"))]


def global_config_path(team):
    cfg = explicit_config_dir(team)
    return os.path.join(cfg, ".claude.json") if cfg else os.path.expanduser("~/.claude.json")


def main_checkout(repo):
    """The main checkout behind a linked worktree, or "" when `repo` is none."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    common = done.stdout.strip()
    return os.path.dirname(common) if done.returncode == 0 and os.path.basename(common) == ".git" else ""


def trusted(repo, cfg):
    """Is `repo`, or a folder above it, marked trusted in Claude Code's config?"""
    # Claude Code keeps a linked worktree's trust with its main checkout
    paths = {real(p) for p in (repo, main_checkout(repo)) if p}
    for config in global_configs(cfg):
        projects = config.get("projects")
        for folder, value in projects.items() if isinstance(projects, dict) else ():
            accepted = isinstance(value, dict) and value.get("hasTrustDialogAccepted")
            # on win32 a key may lack the drive that realpath gave the repo
            key = real(folder) if sys.platform == "win32" else folder
            if accepted and any(covers(key, p) for p in paths):
                return True
    return False


def bypass_accepted(cfg):
    """Has the engineer accepted the bypassPermissions disclaimer, in .claude.json or in user settings?"""
    if any(config.get("bypassPermissionsModeAccepted") is True for config in global_configs(cfg)):
        return True
    return load(os.path.join(cfg, "settings.json")).get("skipDangerousModePermissionPrompt") is True


def daemon_pid(team):
    """None when no claude daemon runs; else its pid, or "?" when `claude daemon status` names none."""
    rc, out = run_claude(team, ["daemon", "status"])
    if rc != 0 or out.lstrip().lower().startswith("not running"):
        return None
    found = re.search(r"\bpid\D{0,3}(\d+)", out)
    return found.group(1) if found else "?"


def login_fixes():
    login = "run `claude` over `ssh -t` and /login"
    if quiet([sys.executable, str(PREFLIGHT_SCRIPTS / "secret-backend.py")]) == 0:
        store = f"python3 {PREFLIGHT_SCRIPTS / 'secret-store.py'} {TOKEN_ITEM}"
        fixes = f"run `claude setup-token` and store the token with `{store}`, or {login}"
    else:
        fixes = f"{login} (no secret backend here to store a token in)"
    if os.environ.get("ANTHROPIC_API_KEY"):
        fixes += "; ANTHROPIC_API_KEY is set but unused: approve it in /config (Use custom API key) or use the token"
    return fixes


def version_check(team):
    rc, out = run_claude(team, ["--version"])
    # warnings share the output and can name versions; the lookbehind stops a long digit run matching by its tail
    found = re.search(r"(?<!\d)(\d{1,9})\.(\d{1,9})\.(\d{1,9})[ \t]*\(Claude Code\)", out) if rc == 0 else None
    floor = ".".join(map(str, WINDOWS_FLOOR))
    if not found:
        return "FAIL", f"claude --version couldn't be read; Windows needs Claude Code {floor} or later"
    version = ".".join(found.groups())
    if tuple(map(int, found.groups())) < WINDOWS_FLOOR:
        return "FAIL", f"claude {version} is too old; Windows needs {floor} or later: run `claude update`"
    return "OK", f"claude {version}"


def cli_checks(team):
    yield ("OK", "claude found") if shutil.which("claude") else ("FAIL", "claude not on PATH")
    # the floor is for `claude --bg`, which a ship never uses
    if sys.platform == "win32" and not team.ship and shutil.which("claude"):
        yield version_check(team)
    if quiet([exe("claude"), "agents", "--json"], env=claude_env(team)) == 0:
        yield "OK", "claude background sessions available (claude agents)"
    else:
        yield (
            "FAIL",
            "claude agents --json failed; background sessions unavailable; teammates would fall back to in-process"
            " subagents",
        )


def login_checks(team):
    cred = credential(team)
    if cred == LOGIN:
        yield "OK", "claude is logged in"
        return
    if cred != TOKEN:
        yield (
            "FAIL",
            f"claude is not logged in under {config_dir(team)}, and no stored token {TOKEN_ITEM} logs in:"
            f" {login_fixes()}",
        )
        return
    yield "OK", f"claude logs in with the stored token {TOKEN_ITEM}"
    pid = daemon_pid(team)
    if pid:
        yield (
            "FAIL",
            f"a claude daemon is already running (pid {pid}) without the stored token; teammates use its"
            " environment. Stop it with `claude daemon stop --any` (this ends its background sessions), then"
            " rerun preflight",
        )


def setting_checks(team, repo):
    viewer = team.get("VIEWER")
    # inside a ship Admiral is the viewer, so the setting is ignored there
    if sys.platform == "win32" and not team.ship and viewer in ("cmux", "tmux"):
        yield "FAIL", f"VIEWER={viewer} opens no pane on Windows: set VIEWER=none in team.env"
    cfg = config_dir(team)
    if trusted(repo, cfg):
        yield "OK", "repository is trusted for background sessions"
    else:
        yield (
            "FAIL",
            f"repository not trusted, so launches fail with 'Workspace not trusted': run `claude` once in {repo}"
            f' and accept the prompt, or with no TTY set projects["{repo}"].hasTrustDialogAccepted: true in'
            f" {global_config_path(team)}",
        )
    if team.get("PERMISSION_MODE") != BYPASS:
        return
    if bypass_accepted(cfg):
        yield "OK", "bypassPermissions disclaimer accepted"
    else:
        yield (
            "FAIL",
            "PERMISSION_MODE=bypassPermissions but its disclaimer isn't accepted: run"
            " `claude --dangerously-skip-permissions` once over a TTY and accept it",
        )


def main():
    utf8_stdio()
    if len(sys.argv) != ARGS or not os.path.isfile(os.path.join(sys.argv[1], "team.env")):
        print(__doc__)
        return 5
    team = Team(sys.argv[1], prepare=False)
    lines = [*cli_checks(team), *login_checks(team), *setting_checks(team, run_repo(team))]
    for kind, text in lines:
        print(f"{kind.ljust(5)} {text}")
    return 1 if any(kind == "FAIL" for kind, _ in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
