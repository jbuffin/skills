#!/usr/bin/env python3
"""usage: launch.py <team-dir> <name> <workdir> <model> <prompt-file> <read-only: 0|1>   (see ../CONTRACT.md)"""

import json
import os
import re
import subprocess
import time

from admiral_lib import (
    MEMBER_RULE,
    NAME_RULE,
    NO_MEMBER_ADMIRAL,
    OLD_ADMIRAL,
    Team,
    advisor_same_family,
    boats_named,
    cp_extra_dirs,
    crew_list,
    crew_takes,
    drv,
    hop,
    main,
    on_path,
    ship_arg,
    toml_str,
    usage,
    zsh_quote,
)

ARGS = 6
BAD_ARGS = 5
NO_FALLBACK = 2
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
MEMBER_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?")
POLL_RE = re.compile(r"[0-9]+(\.[0-9]+)?")
EFFORT_RE = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
COPILOT_TOOLS = ["bash", "view", "edit", "create", "glob", "grep"]
COPILOT_DENIED = [
    "shell(git push:*)",
    "shell(gh pr merge:*)",
    "shell(gh pr create:*)",
    "shell(gh api:*)",
    "shell(gh issue:*)",
]


def delegate_read_only(team, argv):
    """A read-only Codex or Copilot teammate runs headless on its own driver, which keeps it read-only."""
    th = team.driver.th
    member = os.environ.get("TEAMMATE_MEMBER", "")
    if member:
        print(
            f"crew member {member} needs an Admiral crew boat, "
            f"and a read-only {th} teammate runs headless on its own driver"
        )
        return BAD_ARGS
    driver = team.driver.own
    if drv.command(driver, "launch") is None:
        print(f"harness {th} has no launch operation ({driver})")
        return BAD_ARGS
    code, out = hop(driver, "launch", argv, capture=True)
    # a host driver never exits 2: there is no background-session fallback inside a ship
    if code == NO_FALLBACK:
        code = BAD_ARGS
    out = out.rstrip("\n")
    print(out)
    if code == 0:
        first = out.split("\n", 1)[0].split(" ", 1)[0]
        with open(team.dir / "admiral-delegated", "a", encoding="utf-8") as marks:
            marks.write(first + "\n")
    return code


def validate(team, name, role, member):
    wait, poll = team.get("LAUNCH_WAIT"), team.get("LAUNCH_POLL")
    where = "set in team.env or the environment; team.env wins"
    if not re.fullmatch(r"[0-9]+", wait):
        return f"invalid LAUNCH_WAIT '{wait}': use whole seconds ({where})"
    if not POLL_RE.fullmatch(poll):
        return f"invalid LAUNCH_POLL '{poll}': use a non-negative number of seconds ({where})"
    if not NAME_RE.fullmatch(name):
        return f"invalid teammate name '{name}': Admiral accepts {NAME_RULE} only"
    if role and not NAME_RE.fullmatch(role):
        return f"invalid role '{role}': Admiral accepts {NAME_RULE} only"
    if member and not MEMBER_RE.fullmatch(member):
        return f"invalid crew member '{member}': Admiral accepts {MEMBER_RULE} only"
    return None


def harness_flags(team, workdir, chosen, read_only):  # noqa: PLR0912
    """The harness's own flags, or an error message."""
    # Admiral puts the last --arg right before the prompt, so each list ends on a single-value flag: one that takes
    # several (claude --disallowedTools, copilot --available-tools and --deny-tool) would read the prompt as a value
    th, d = team.driver.th, str(team.dir)
    effort = os.environ.get("TEAMMATE_EFFORT", "")
    if th == "claude":
        raw = []
        if read_only:
            raw += ["--disallowedTools", f"Edit(/{workdir}/**)", f"NotebookEdit(/{workdir}/**)"]
        advisor = team.get("ADVISOR")
        backend = team.secret_backend()
        if backend:
            raw += ["--settings", json.dumps({"env": {"SECRET_BACKEND": backend}})]
        if chosen and advisor != "none" and not advisor_same_family(chosen, advisor):
            raw += ["--advisor", advisor]
        if chosen:
            raw += ["--model", chosen]
        # under autopilot the boat inherits the dock's mode: Admiral refuses a looser one, the default blocks it
        if team.get("ADMIRAL_AUTOPILOT") != "1":
            raw += ["--permission-mode", team.get("PERMISSION_MODE")]
        return raw, None
    if th == "codex":
        # the interactive flags (`codex --help`), not exec's; no trust or -C override: the dock settled its prompts
        raw = [
            "-s",
            "workspace-write",
            "-c",
            "sandbox_workspace_write.network_access=true",
            "--add-dir",
            f"{d}/reports",
        ]
        if chosen:
            raw += ["-m", chosen]
        if effort:
            raw += ["-c", f"model_reasoning_effort={toml_str(effort)}"]
        backend = team.secret_backend()
        if backend:
            raw += ["-c", f"shell_environment_policy.set.SECRET_BACKEND={toml_str(backend)}"]
        # the boat has no one to answer an approval prompt; the sandbox still denies writes outside the workspace
        return [*raw, "-a", "never"], None
    if th == "copilot":
        # the value becomes a flag value, so no leading '-' and no odd characters
        if effort and not EFFORT_RE.fullmatch(effort):
            return None, (
                f"effort {zsh_quote(effort)} has the wrong shape: use letters, digits, . _ - only, "
                "not starting with -; "
                "'copilot --help' lists the values; fix EFFORT_<ROLE> in team.env"
            )
        extra = cp_extra_dirs(f"{d}/team.env")
        raw = [
            "--no-ask-user",
            "--allow-all-tools",
            "--available-tools",
            *COPILOT_TOOLS,
            "--deny-tool",
            *COPILOT_DENIED,
        ]
        if effort:
            raw += ["--reasoning-effort", effort]
        for path in [d, *[e for e in extra if e != d]]:
            raw += ["--add-dir", path]
        if chosen:
            raw += ["--model", chosen]
        return raw, None
    return None, f"Admiral crew boats run claude, codex or copilot; harness is '{th}'"


def quietly(args):
    subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def wait_for_activity(team, name, workdir, ships):
    """Poll until the boat shows activity. Returns an (exit code, message) to stop with, or None once it is live."""
    wait, poll = int(team.get("LAUNCH_WAIT")), float(team.get("LAUNCH_POLL"))
    start = time.monotonic()
    while True:
        row = boat_row(crew_list(team), name)
        if row == "missing" or row.startswith("anchored"):
            quietly(["admiral", "crew", "close", name, *ships])
            return 1, f"{name} exited during startup; board or check `admiral crew list`"
        # an empty row is a listing that failed this time, and a trailing '-' is a boat with no activity yet
        if row and not row.endswith(" -"):
            return None
        if time.monotonic() - start >= wait:
            quietly(["admiral", "crew", "close", name, *ships])
            return BAD_ARGS, (
                f"{name} showed no activity within {wait}s: the harness is probably waiting at a startup prompt "
                "(folder trust, or a hook review on Codex). Run the dock's harness once in "
                f"{workdir}'s repository, settle the prompt, and launch again."
            )
        time.sleep(poll)


def boat_row(listing, name):
    """`<state> <last_activity or ->` of the boat, "missing" without one, "" when the listing can't be read."""
    try:
        boats = boats_named(listing, name)
        if not boats:
            return "missing"
        return (boats[0].get("state") or "") + " " + (boats[0].get("last_activity") or "-")
    except Exception:
        return ""


def run(argv):  # noqa: PLR0911, PLR0912
    if len(argv) != ARGS:
        return usage(__doc__)
    team = Team(argv[0])
    name, workdir, chosen, prompt = argv[1], argv[2], argv[3], argv[4]
    read_only = argv[5] == "1"
    if read_only and team.driver.th != "claude":
        return delegate_read_only(team, argv)
    role, member = os.environ.get("TEAMMATE_ROLE", ""), os.environ.get("TEAMMATE_MEMBER", "")
    problem = validate(team, name, role, member)
    if problem:
        print(problem)
        return BAD_ARGS
    if not on_path():
        print("admiral is not on PATH")
        return 1
    if not crew_takes("--arg"):
        print(OLD_ADMIRAL)
        return BAD_ARGS
    if member and not crew_takes("--member"):
        print(NO_MEMBER_ADMIRAL)
        return BAD_ARGS
    raw, problem = harness_flags(team, workdir, chosen, read_only)
    if problem:
        print(problem)
        return BAD_ARGS
    ships = ship_arg(team)
    command = ["admiral", "crew", "launch", "--name", name, "--dir", workdir, "--harness", team.driver.th, *ships]
    if role:
        command += ["--role", role]
    if member:
        command += ["--member", member]
    for flag in raw:
        command += ["--arg", flag]
    command += ["--", f"You are teammate {name}. Read {prompt} and do exactly what it says."]
    started = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if started.returncode != 0:
        print(started.stdout.rstrip("\n"))
        return BAD_ARGS if started.returncode in (5, 2) else 1
    stop = wait_for_activity(team, name, workdir, ships)
    if stop:
        print(stop[1])
        return stop[0]
    print(f"{name} -")
    print(
        f"  board: admiral attach {team.ship} {name}   ·   list: admiral crew list --ship {team.ship}   ·   "
        "output: teammate-tail.py"
    )
    for line in started.stdout.split("\n"):
        if line.startswith("warning:"):
            print(line)
    return 0


if __name__ == "__main__":
    main(run)
