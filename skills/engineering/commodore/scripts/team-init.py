#!/usr/bin/env python3
"""usage: team-init.py <run-name> <repo>"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

from host_os import utf8_stdio
from team_env import CMUX_DEFAULT, read_env_file

USAGE = 5
ARGS = 2
MISSING_SKILL = 6
NO_HARNESS = 7
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
HARNESS_NAME = re.compile(r"[a-z0-9-]+")
DEPS = ("agent-teammates", "run-preflight", "target-evaluation")
BACKEND_TOOLS = {
    "keychain": "security",
    "secret-service": "secret-tool",
    "keyctl": "keyctl",
    "systemd-creds": "systemd-creds",
    "op": "op",
    "pass": "pass",
    "bw": "bw",
}
ADMIRAL_VARS = ("ADMIRAL_SHIP", "ADMIRAL_CREW_DIR", "ADMIRAL_RUN_CREW")

FALLBACK = (
    "# MODEL is the fallback for a teammate launched without --role. "
    "REQUIRE_ROLE=1 makes every launch pass --role or --model."
)
COPILOT_EFFORT = (
    "# EFFORT_<ROLE> is the reasoning effort for --role <role>; empty passes no --reasoning-effort "
    "(some models reject the flag); set it only for models that take it."
)
ADVISOR_NOTE = (
    "# Built-in advisor (none turns it off). A teammate whose model is in the same family as ADVISOR gets none, "
    "by design; any other\n# teammate model must rank at or below it."
)

CODEX_SETTINGS = """\
# Teammates are Codex sessions (agent-teammates), one turn at a time. Codex teammates have no viewer panes.
VIEWER=none
MODEL=gpt-6.1-sol
# Fill from the profile:
{fallback}
# MODEL_<ROLE> is the model for --role <role>; an empty one refuses that launch.
# EFFORT_<ROLE> is the reasoning effort for --role <role>.
REQUIRE_ROLE=1
MODEL_BRIEF_CHECKER=gpt-6-astra
EFFORT_BRIEF_CHECKER=high
MODEL_TEST_WRITER=gpt-6.1-sol
EFFORT_TEST_WRITER=medium
MODEL_IMPLEMENTER=gpt-6.1-sol
EFFORT_IMPLEMENTER=medium
MODEL_REVIEWER=gpt-6-astra
EFFORT_REVIEWER=high
MODEL_SECURITY_REVIEWER=gpt-6-astra
EFFORT_SECURITY_REVIEWER=high
MODEL_TRIAGER=gpt-6-astra
EFFORT_TRIAGER=high
MODEL_TARGET_STEWARD=gpt-6.1-sol
EFFORT_TARGET_STEWARD=medium
MODEL_SCRIBE=gpt-6-luna
EFFORT_SCRIBE=medium
MODEL_FIX_CHECKER=gpt-6.1-sol
EFFORT_FIX_CHECKER=medium"""

COPILOT_SETTINGS = """\
# Teammates are Copilot CLI sessions (agent-teammates), one turn at a time. Copilot teammates have no viewer panes.
VIEWER=none
MODEL=claude-sonnet-5.5
# Fill from the profile:
{fallback}
# MODEL_<ROLE> is the model for --role <role>; an empty one refuses that launch.
{copilot_effort}
REQUIRE_ROLE=1
MODEL_BRIEF_CHECKER=claude-opus-5.5
EFFORT_BRIEF_CHECKER=
MODEL_TEST_WRITER=claude-sonnet-5.5
EFFORT_TEST_WRITER=
MODEL_IMPLEMENTER=claude-sonnet-5.5
EFFORT_IMPLEMENTER=
MODEL_REVIEWER=claude-opus-5.5
EFFORT_REVIEWER=
MODEL_SECURITY_REVIEWER=claude-opus-5.5
EFFORT_SECURITY_REVIEWER=
MODEL_TRIAGER=claude-opus-5.5
EFFORT_TRIAGER=
MODEL_TARGET_STEWARD=claude-sonnet-5.5
EFFORT_TARGET_STEWARD=
MODEL_SCRIBE=claude-haiku-5.5
EFFORT_SCRIBE=
MODEL_FIX_CHECKER=claude-sonnet-5.5
EFFORT_FIX_CHECKER="""

CLAUDE_SETTINGS = """\
# Teammates are Claude Code background sessions (agent-teammates). VIEWER: {viewers}; optional panes that
# attach to each teammate; closing one never stops it.
VIEWER=none{cmux_settings}
MODEL=sonnet
{advisor_note}
ADVISOR=opus
PERMISSION_MODE=auto
CLAUDE_CONFIG_DIR={config_dir}
# Fill from the profile:
{fallback}
# MODEL_<ROLE> is the model for --role <role>; an empty one refuses that launch.
REQUIRE_ROLE=1
MODEL_BRIEF_CHECKER=opus
MODEL_TEST_WRITER=sonnet
MODEL_IMPLEMENTER=sonnet
MODEL_REVIEWER=opus
MODEL_SECURITY_REVIEWER=opus
MODEL_TRIAGER=opus
MODEL_TARGET_STEWARD=sonnet
MODEL_SCRIBE=sonnet
MODEL_FIX_CHECKER=sonnet"""

CMUX_SETTINGS = """
CMUX={cmux}
# For VIEWER=cmux: the pane to split from, from `cmux identify`. Fix by hand if wrong.
CMUX_WORKSPACE={workspace}
CMUX_SURFACE={surface}"""

TEAM_ENV = """\
# Read by every script in {skill}/scripts. Edit freely.
RUN={run}
HARNESS={harness}
# The repository (any checkout of it). Nobody works here: every unit gets its own worktree
# (scripts/unit-worktree.py), and teammates start in their unit's worktree.
REPO={repo}
WORKTREES_DIR={repo}/.claude/worktrees
SKILL={skill}
SKILLS_DIR={skills}
# Resolved script directories. Briefs and allow rules use these literal paths: a symlinked skills folder
# resolves to a different path, and an allow rule matches only the path typed.
TEAM_SCRIPTS={skill}/scripts
TEAMMATES_SCRIPTS={skills}/agent-teammates/scripts
PREFLIGHT_SCRIPTS={skills}/run-preflight/scripts
# Untracked files every unit worktree needs from the repository's checkout (git worktree add brings only tracked
# files): copy:<path> or clone:<path>, space separated, e.g. "copy:.env clone:node_modules". Fill from the profile.
WORKTREE_SETUP=""
# Ignored top-level names team-preflight.py shouldn't flag as missing from WORKTREE_SETUP
WORKTREE_SETUP_SKIP=".DS_Store .vscode .idea coverage"
# Checked by run-preflight's preflight.py: the tools the commodore scripts and teammates call.
REQUIRED_TOOLS="git gh {python}{backend_tool}"
{settings}
# Crew layers inside Admiral (crew.py reads these as text; the environment wins when it sets them)
{admiral}
MODE=            # single | stack | independent | pr
STACK_FALLBACK=  # stack mode only: the answered stack-fallback question item, as an absolute path (modes.md)
BASE_BRANCH=
BRANCH_PREFIX=
CI_WORKFLOW=
# Evaluation target (target-evaluation skill): set what applies
TARGET_TYPE=
TARGET_URL=
# Secret store service names the run needs, space separated (never the values)
SECRETS=""
"""

STATE_MD = """\
# Run state (read this first on every start)

## Mode, phase, current unit

ship: (set in phase 1: how units ship and wait on CI)

## Units (head is a snapshot; git is the source of truth)

| unit | branch | worktree | base | head (as of) | PR | reviewed SHA | status | notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Acceptance trace (criterion from the source of truth)

| criterion | unit | test or scenario | status | evidence |
| --- | --- | --- | --- | --- |

## Non-blocking findings (unfixed ones go in the final report)

| id | unit | severity | finding | status |
| --- | --- | --- | --- | --- |

## Ground rules (from the engineer)

## Decisions and assumptions (assumptions are reversible defaults taken without asking)

## Open questions for the engineer (with recommended default)

## Live teammates (name → session id → task)

## Review rounds per PR

## Carry-forward checks

## Misses (where a brief or decision was wrong)
"""


def refuse(message, code):
    print(message)
    return code


def supported_drivers(drivers):
    """Driver names, a driver counting only with its driver.env."""
    if not drivers.is_dir():
        return []
    return sorted(d.name for d in drivers.iterdir() if d.is_dir() and (d / "driver.env").is_file())


def choose_harness(drivers, supported):
    """The harness for a new run: HARNESS, else the one harness detected. Returns (name, "") or ("", refusal text)."""
    listed = ", ".join(supported)
    wanted = os.environ.get("HARNESS", "")
    if wanted:
        if HARNESS_NAME.fullmatch(wanted) and (drivers / wanted / "driver.env").is_file():
            return wanted, ""
        return "", f"{wanted}: not supported yet (supported: {listed})"
    detect = drivers.parent / "detect-harness.py"
    done = subprocess.run(
        [sys.executable, str(detect)], capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    detected = [line for line in done.stdout.splitlines() if line]
    if not detected:
        return (
            "",
            f"no supported harness detected (supported: {listed}). "
            "Start the run from one of them, for example Claude Code.",
        )
    if len(detected) > 1:
        return "", f"more than one harness detected ({', '.join(detected)}). Start the run from one of them."
    if not (drivers / detected[0] / "driver.env").is_file():
        return "", f"{detected[0]}: has no driver yet (supported: {listed})"
    return detected[0], ""


def cmux_pane(cmux_bin):
    """(workspace, surface) of the pane this session runs in, from `cmux identify`; empty when there is none."""
    if sys.platform == "win32" or not (os.path.isfile(cmux_bin) and os.access(cmux_bin, os.X_OK)):
        return "", ""
    try:
        done = subprocess.run(
            [cmux_bin, "identify"], capture_output=True, encoding="utf-8", errors="replace", check=False
        )
        data = json.loads(done.stdout)
        caller = data.get("caller") or data.get("focused") or {}
        return caller.get("workspace_ref", ""), caller.get("surface_ref", "")
    except (OSError, ValueError, AttributeError):
        return "", ""


def settings_for(harness):
    if harness == "codex":
        return CODEX_SETTINGS.format(fallback=FALLBACK)
    if harness == "copilot":
        return COPILOT_SETTINGS.format(fallback=FALLBACK, copilot_effort=COPILOT_EFFORT)
    viewers, cmux_settings = "none | tmux", ""
    if sys.platform == "darwin":
        # `cmux identify` beats CMUX_WORKSPACE_ID/CMUX_SURFACE_ID, which go stale in restored or background sessions.
        cmux_bin = os.environ.get("CMUX_BUNDLED_CLI_PATH") or CMUX_DEFAULT
        workspace, surface = cmux_pane(cmux_bin)
        viewers = "none | cmux | tmux"
        cmux_settings = CMUX_SETTINGS.format(cmux=cmux_bin, workspace=workspace, surface=surface)
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return CLAUDE_SETTINGS.format(
        fallback=FALLBACK,
        advisor_note=ADVISOR_NOTE,
        viewers=viewers,
        cmux_settings=cmux_settings,
        config_dir=config_dir,
    )


def admiral_lines():
    """The Admiral variables a resumed run must read the same crew layers from, as team.env lines."""
    if not os.environ.get("ADMIRAL_SHIP"):
        return ""
    lines = []
    for name in ADMIRAL_VARS:
        value = os.environ.get(name, "")
        if not value:
            continue
        if "'" in value or "\n" in value:
            print(f"warning: {name} has a quote or a line break, so it is not written to team.env", file=sys.stderr)
        else:
            lines.append(f"{name}='{value}'")
    return "\n".join(lines)


def backend_tool(skills):
    """Return " <cli>" for the secret backend run-preflight detects, or "" when there is none."""
    helper = skills / "run-preflight" / "scripts" / "secret-backend.py"
    try:
        done = subprocess.run(
            [sys.executable, str(helper)], capture_output=True, encoding="utf-8", errors="replace", check=False
        )
    except OSError:
        return ""
    tool = BACKEND_TOOLS.get(done.stdout.strip()) if done.returncode == 0 else None
    return f" {tool}" if tool else ""


def run(argv):
    if len(argv) < ARGS or not argv[0] or not argv[1]:
        return refuse("usage: team-init.py <run-name> <repo>", USAGE)
    name = argv[0]
    repo = os.path.realpath(argv[1])
    # The name ends up in the report's resume text, whose schema allows only these characters.
    if not NAME.fullmatch(name) or ".." in name:
        return refuse("bad run name: use letters, digits, . _ - (no ..)", USAGE)
    skill = Path(os.path.realpath(__file__)).parent.parent
    skills = skill.parent
    # The skills this one runs alongside sit next to it; without them the paths below point nowhere.
    missing = [dep for dep in DEPS if not (skills / dep / "SKILL.md").is_file()]
    if missing:
        print(f"missing skills next to {skill.name} in {skills}: {' '.join(missing)}")
        return refuse(
            "commodore needs agent-teammates, run-preflight and target-evaluation installed alongside it.",
            MISSING_SKILL,
        )
    teams = os.environ.get("AGENT_TEAMS_DIR") or os.path.join(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "teams"
    )
    run_dir = Path(teams) / name
    drivers = skills / "agent-teammates" / "scripts" / "drivers"
    supported = supported_drivers(drivers)
    team_env = run_dir / "team.env"
    harness = os.environ.get("HARNESS", "")
    # A run that already has a team.env keeps its harness, so a re-run needs no detection.
    if not team_env.is_file():
        harness, refusal = choose_harness(drivers, supported)
        if refusal:
            return refuse(refusal, NO_HARNESS)
    elif harness:
        kept = read_env_file(team_env).get("HARNESS") or "claude"
        if kept != harness:
            print(
                f"note: {run_dir} already exists and keeps HARNESS={kept} from its team.env; "
                f"ignoring HARNESS={harness}",
                file=sys.stderr,
            )
    for sub in ("prompts", "reports"):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    if not team_env.is_file():
        team_env.write_bytes(
            TEAM_ENV.format(
                skill=skill,
                skills=skills,
                run=run_dir,
                harness=harness,
                repo=repo,
                settings=settings_for(harness),
                python="python" if sys.platform == "win32" else "python3",
                backend_tool=backend_tool(skills),
                admiral=admiral_lines(),
            ).encode("utf-8")
        )
    state = run_dir / "state.md"
    if not state.is_file():
        state.write_bytes(STATE_MD.encode("utf-8"))
    (run_dir / "teammates.tsv").touch()
    profile = run_dir / "profile.md"
    if not profile.is_file():
        shutil.copyfile(skill / "references" / "profile-template.md", profile)
    values = read_env_file(team_env)
    for label, key in (
        ("run:       ", "RUN"),
        ("team:      ", "TEAM_SCRIPTS"),
        ("teammates: ", "TEAMMATES_SCRIPTS"),
        ("preflight: ", "PREFLIGHT_SCRIPTS"),
    ):
        print(label + (values[key] if key in values else os.environ.get(key, "")))
    return 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
