#!/usr/bin/env python3
"""usage: preflight.py <team-dir>   (see ../CONTRACT.md)
The run harness's preflight, minus its background-session lines (a crew boat is interactive, so its NO_BG premise is
false here), plus Admiral's: `admiral` on PATH, `crew launch` takes --arg, and `crew list --json` works for the ship.
"""

import json
import os
import re
import shutil
import subprocess
import sys

from admiral_lib import OLD_ADMIRAL, Team, crew_list, crew_takes, harness_driver, hop, main, on_path

FLEET_COLUMNS = 3
BG_LINES = re.compile(r"(OK|FAIL) +claude (agents|background sessions)")


def say(status, text):
    print(f"{status:<6}{text}")


def real(path):
    return os.path.realpath(path)


def repo_root(team):
    """REPO, else the main checkout of the current repository (a linked worktree's own path is not enough)."""
    repo = team.get("REPO")
    if not repo:
        try:
            common = subprocess.run(
                ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
        except OSError:
            common = ""
        if common:
            repo = os.path.dirname(common.rstrip("/"))
    return real(repo) if repo else repo


def covers(repo, entry):
    entry = real(entry)
    return repo == entry or repo.startswith(entry.rstrip("/") + "/")


def codex_home(ship):
    """The CODEX_HOME and where it came from: the ship's dock in Admiral's config, else the environment, else ~."""
    try:
        ships = subprocess.run(["admiral", "ships"], capture_output=True, text=True, check=False).stdout
        # tab-separated NAME SESSION FLEET ...; the ship matches by its name or its session name
        fleet = next(
            (
                c[2]
                for c in (row.split("\t") for row in ships.splitlines())
                if len(c) >= FLEET_COLUMNS and ship in (c[0], c[1])
            ),
            None,
        )
        with open(os.path.join(os.path.expanduser("~"), ".admiral", "config.json")) as config:
            cfg = json.load(config)
        # Admiral stores a ~ as typed
        home = os.path.expanduser(cfg["fleets"][fleet]["codex"]["env"]["CODEX_HOME"])
        if home:
            return home, f"the dock of fleet {fleet} (~/.admiral/config.json)"
    except Exception:
        pass
    if os.environ.get("CODEX_HOME"):
        return os.environ["CODEX_HOME"], "the coordinator's CODEX_HOME"
    return os.path.join(os.path.expanduser("~"), ".codex"), "the default ~/.codex"


def trusted_projects(text):
    """Top-level tables only matter here: [projects."<path>"] with trust_level = "trusted"."""
    trusted, table = [], None
    for raw in text.splitlines():
        line = raw.strip()
        found = re.match(r"\[(.+)\]$", line)
        if found:
            pm = re.match(r"projects\.(\"(?:[^\"\\]|\\.)*\"|'[^']*')$", found.group(1))
            table = json.loads(pm.group(1)) if pm and pm.group(1)[0] == '"' else (pm.group(1)[1:-1] if pm else None)
        elif table and re.match(r"trust_level\s*=\s*[\"']trusted[\"']\s*(#.*)?$", line):
            trusted.append(table)
    return trusted


def warn(harness, text):
    print(f"WARN  {harness}: {text}")


def check_codex(repo, ship):
    home, source = codex_home(ship)
    path = os.path.join(home, "config.toml")
    print(f"OK    codex trust is read from {path}, {source}")
    try:
        with open(path) as handle:
            text = handle.read()
    except OSError:
        text = ""
    if not repo:
        warn("codex", "folder-trust check skipped: REPO is unset and the current directory is in no git repository")
    elif not any(covers(repo, t) for t in trusted_projects(text)):
        warn(
            "codex",
            f"{repo} isn't trusted in {path} ({source}): run codex in it with that CODEX_HOME and trust the "
            "folder once, or a writer launch times out at the folder-trust prompt",
        )
    if not re.search(r"(?m)^\s*\[hooks\.state\.", text):
        warn(
            "codex",
            f"no [hooks.state] tables in {path}, so no hook trust is recorded there (any such table satisfies this "
            "check, not Admiral's hooks in particular); run codex once with that CODEX_HOME and approve the hook "
            "review, "
            "or a writer launch times out",
        )


def check_copilot(repo):
    path = os.path.join(
        os.environ.get("COPILOT_HOME") or os.path.join(os.path.expanduser("~"), ".copilot"), "config.json"
    )
    try:
        # the file starts with // comment lines, which json can't read
        with open(path) as handle:
            lines = handle.read().splitlines()
        while lines and lines[0].lstrip().startswith("//"):
            lines.pop(0)
        folders = json.loads("\n".join(lines))["trustedFolders"]
        problem = None
    except (OSError, ValueError, KeyError, TypeError) as error:
        folders, problem = [], f"can't read trustedFolders from {path} ({type(error).__name__})"
    if not repo:
        warn("copilot", "folder-trust check skipped: REPO is unset and the current directory is in no git repository")
        if problem:
            # still true without a repo root
            warn("copilot", f"{path} isn't readable as trustedFolders: {problem}")
    elif problem or not any(isinstance(f, str) and covers(repo, f) for f in folders):
        detail = f" ({problem})" if problem else ""
        warn(
            "copilot",
            f"{repo} isn't in trustedFolders of {path}{detail}: run copilot in it and trust the folder once, "
            "or a writer launch times out at the folder-trust prompt",
        )


def run(argv):
    if len(argv) != 1 or not os.path.isfile(os.path.join(argv[0], "team.env")):
        print(__doc__.strip())
        return 5
    team = Team(argv[0])
    failed = False
    # the claude driver exits on its own FAIL lines, so drop the two about `claude agents` and count what is left
    _, text = hop(harness_driver(argv[0]), "preflight", [team.dir], merge=True)
    kept = [line for line in text.split("\n") if not BG_LINES.match(line)]
    out = "\n".join(kept).rstrip("\n")
    print(out)
    if any(line.startswith("FAIL") for line in out.split("\n")):
        failed = True

    if on_path():
        say("OK", "admiral found")
        if crew_takes("--arg"):
            say("OK", "admiral crew launch takes --arg")
        else:
            say("FAIL", OLD_ADMIRAL)
            failed = True
        if crew_list(team) is not None:
            say("OK", f"ship {team.ship} lists its crew (admiral crew list)")
        else:
            say(
                "FAIL",
                f"admiral crew list --json failed for ship '{team.ship}'; "
                "check the ship name and that Admiral is running",
            )
            failed = True
    else:
        say("FAIL", "admiral not on PATH")
        failed = True

    # startup-prompt checks are WARNs: they read config files that only the harness itself fully understands
    th = team.driver.th
    if th in ("codex", "copilot") and shutil.which(th):
        sys.stdout.flush()
        repo = repo_root(team)
        if th == "codex":
            check_codex(repo, team.ship)
        else:
            check_copilot(repo)
    return 1 if failed else 0


if __name__ == "__main__":
    main(run)
