"""Shared by the Claude driver's operations: transcripts, `claude --bg` output and the skill search."""

import functools
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from admiral_dock import dock_env
from advisor_family import advisor_same_family
from platform_paths import edit_deny_root, exe
from team_env import Team, child_env, column, git_toplevel, main, quiet, read_env_file, rows_of, usage, utf8_stdio

__all__ = [
    "Team",
    "advisor_same_family",
    "column",
    "exe",
    "git_toplevel",
    "main",
    "quiet",
    "read_env_file",
    "rows_of",
    "usage",
    "utf8_stdio",
]

# The CLI's built-in skills have no SKILL.md; this list is from Claude Code 2.x, October 2026.
BUILTIN = (
    "code-review",
    "security-review",
    "simplify",
    "init",
    "loop",
    "schedule",
    "run",
    "claude-api",
    "update-config",
    "keybindings-help",
    "fewer-permission-prompts",
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
TOKEN_ITEM = "agent-team/claude/oauth-token"
TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"
CONFIG_KEY = "CLAUDE_CONFIG_DIR"
PREFLIGHT_SCRIPTS = Path(__file__).resolve().parents[4] / "run-preflight" / "scripts"
SECRET_RUN = PREFLIGHT_SCRIPTS / "secret-run.py"
LOGIN = "login"
TOKEN = "token"


@functools.cache
def _dock_config_dir(ship):
    return dock_env(ship, "claude", CONFIG_KEY)[0]


def explicit_config_dir(team):
    """The CLAUDE_CONFIG_DIR claude runs with, or None: inside a ship its dock's, else team.env's or the caller's."""
    # a ship on another harness has no CLAUDE_CONFIG_DIR of its own, but Admiral runs its claude boats with the dock's
    return (team.ship and _dock_config_dir(team.ship)) or team.get(CONFIG_KEY) or None


def config_dir(team):
    return explicit_config_dir(team) or os.path.join(os.path.expanduser("~"), ".claude")


def claude_env(team):
    """A `claude` call's environment: the dock's CLAUDE_CONFIG_DIR inside a ship, else team.env's over the caller's."""
    if team.ship and _dock_config_dir(team.ship):
        return child_env({CONFIG_KEY: _dock_config_dir(team.ship)})
    # never export one the caller didn't: even ~/.claude moves where claude keeps .claude.json
    if CONFIG_KEY in team.values and CONFIG_KEY in os.environ:
        return child_env({CONFIG_KEY: team.values[CONFIG_KEY]})
    return child_env({})


def transcript_of(team, session_id):
    """A session's newest transcript; its mtime moves with every message and tool call, so it doubles as progress."""
    if not session_id:
        return ""
    pattern = os.path.join(glob.escape(config_dir(team)), "projects", "*", glob.escape(session_id) + "*.jsonl")
    found = [p for p in glob.glob(pattern) if os.path.isfile(p)]
    return max(found, key=os.path.getmtime) if found else ""


def strip_ansi(text):
    return ANSI.sub("", text)


def bg_id(text):
    """The id on `claude --bg`'s "backgrounded · <id> · <name>" line."""
    for line in text.splitlines():
        if line.startswith("backgrounded"):
            return column(line.split(), 3)
    return ""


def live_named(listing, name):
    """Does `claude agents --json` output list a live session named `name`?"""
    try:
        rows = json.loads(listing)
        return any(isinstance(r, dict) and r.get("name") == name for r in rows)
    except (ValueError, TypeError):
        return re.search(r'"name": *"' + re.escape(name) + '"', listing) is not None


def claude_argv(args, token=False):
    """`claude <args>`, or with token, the same call run by secret-run.py with the stored token in its environment."""
    if token:
        return [sys.executable, str(SECRET_RUN), TOKEN_ITEM, TOKEN_VAR, "--", "claude", *args]
    return [exe("claude"), *args]


def logged_in(team, token=False):
    """Does `claude auth status --json` say logged in, with the stored token when `token`?"""
    if token and not SECRET_RUN.is_file():
        return False
    try:
        done = subprocess.run(
            claude_argv(["auth", "status", "--json"], token),
            env=claude_env(team),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        status = json.loads(done.stdout)
    except (OSError, ValueError):
        return False
    return isinstance(status, dict) and status.get("loggedIn") is True


def credential(team):
    """LOGIN when Claude Code's own login works, else TOKEN when the stored token logs in, else None."""
    if logged_in(team):
        return LOGIN
    return TOKEN if logged_in(team, token=True) else None


def run_claude(team, args, cwd=None, token=False):
    """(exit code, stdout and stderr together) of a `claude` call; 127 with the reason when it can't start."""
    try:
        done = subprocess.run(
            claude_argv(args, token),
            cwd=cwd,
            env=claude_env(team),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as err:
        return 127, str(err)
    return done.returncode, done.stdout


def list_agents(team, *extra):
    """`claude agents --json` stdout, or None when it fails."""
    try:
        done = subprocess.run(
            [exe("claude"), "agents", "--json", *extra],
            env=claude_env(team),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def session_flags(team, workdir, model, advisor, read_only):
    """The flags a launch and a resume share, in launch order: denies, settings, advisor, model, permission mode."""
    # --disallowedTools takes several values, so it goes before another flag, never right before the prompt.
    root = edit_deny_root(workdir) if read_only else None
    if read_only and root is None:
        raise ValueError(f"no rule denies edits in {workdir}")
    deny = ["--disallowedTools", f"Edit({root}/**)", f"NotebookEdit({root}/**)"] if read_only else []
    # a --bg session takes the daemon's environment, so the secret backend goes in as settings
    backend = team.secret_backend()
    settings = ["--settings", json.dumps({"env": {"AGENT_TEAM_SECRET_BACKEND": backend}})] if backend else []
    adv = ["--advisor", advisor] if advisor else []
    mod = ["--model", model] if model else []
    return [*deny, *settings, *adv, *mod, "--permission-mode", team.get("PERMISSION_MODE")]


def state_path(team, session_id):
    return os.path.join(str(team.dir), f"claude-{session_id}.json")


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


def plugin_dirs(cfg, plugin, repo):
    """Install folders of the installed and synced plugins (only `plugin`'s when given) that apply to `repo`."""
    dirs = []
    installed = load_json(Path(cfg, "plugins", "installed_plugins.json"))
    entries = installed.get("plugins") if isinstance(installed, dict) else None
    for key, records in (entries or {}).items() if isinstance(entries, dict) else ():
        if plugin and key.split("@")[0] != plugin:
            continue
        for rec in records if isinstance(records, list) else ():
            if not isinstance(rec, dict) or not rec.get("installPath"):
                continue
            scoped = rec.get("scope") == "project"
            if not scoped or (repo and (repo + "/").startswith(str(rec.get("projectPath") or "") + "/")):
                dirs.append(str(rec["installPath"]))
    # a synced plugin's folder is its name, with `~g<generation>` when the manifest gives one
    for manifest in sorted(glob.glob(os.path.join(glob.escape(cfg), "plugins", "synced", "*", "manifest.json"))):
        data = load_json(manifest)
        listed = data.get("plugins") if isinstance(data, dict) else None
        for item in listed if isinstance(listed, list) else ():
            if not isinstance(item, dict) or (plugin and item.get("name") != plugin):
                continue
            generation = item.get("generation")
            suffix = f"~g{generation}" if generation is not None and generation is not False else ""
            dirs.append(os.path.join(os.path.dirname(manifest), f"{item.get('name')}{suffix}"))
    return dirs


def skills_below(root):
    """SKILL.md files at least one folder below `root`, without following links or entering dot folders."""
    found = []
    for here, subdirs, files in os.walk(root):
        subdirs[:] = sorted(d for d in subdirs if not d.startswith("."))
        if here != root and "SKILL.md" in files:
            found.append(os.path.join(here, "SKILL.md"))
    return found


def one_level(pattern):
    return sorted(p for p in glob.glob(pattern) if os.path.isfile(p))


def skill_list(team, repo, plugin=""):
    """(name, SKILL.md or "-") pairs, unsorted, a name possibly repeated; only `plugin`'s when given."""
    cfg = config_dir(team)
    pairs = []
    for install in plugin_dirs(cfg, plugin, repo):
        pairs += [(Path(f).parent.name, f) for f in skills_below(os.path.join(install, "skills"))]
    if plugin:
        return pairs
    escaped = glob.escape(cfg)
    files = one_level(os.path.join(escaped, "skills", "*", "SKILL.md"))
    files += one_level(os.path.join(escaped, "skills", "synced", "*", "*", "SKILL.md"))
    if repo:
        files += one_level(os.path.join(glob.escape(repo), ".claude", "skills", "*", "SKILL.md"))
    pairs += [(Path(f).parent.name, f) for f in files]
    pairs += [(name, "-") for name in BUILTIN]
    return pairs


def run_repo(team):
    """The run's repository: REPO, or WORKTREE from an old team.env."""
    return team.get("REPO") or team.get("WORKTREE")
