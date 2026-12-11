#!/usr/bin/env python3
"""usage: preflight.py <run-dir>   (see ../CONTRACT.md)"""

import json
import os
import shutil
import sys
from pathlib import Path

from claude_lib import Team, claude_env, config_dir, quiet, run_repo

ARGS = 2


def trusted(repo, cfg):
    """Is `repo`, or a folder above it, marked trusted in Claude Code's config?"""
    repo = os.path.realpath(repo)
    for path in (os.path.join(cfg, ".claude.json"), os.path.expanduser("~/.claude.json")):
        try:
            projects = json.loads(Path(path).read_text(encoding="utf-8")).get("projects", {})
        except (OSError, ValueError, AttributeError):
            continue
        for folder, value in projects.items():
            covers = repo == folder or repo.startswith(folder.rstrip("/") + "/")
            if isinstance(value, dict) and value.get("hasTrustDialogAccepted") and covers:
                return True
    return False


def main():
    if len(sys.argv) != ARGS or not os.path.isfile(os.path.join(sys.argv[1], "team.env")):
        print(__doc__)
        return 5
    team = Team(sys.argv[1], prepare=False)
    repo = run_repo(team)
    failed = False

    def line(kind, text):
        nonlocal failed
        failed = failed or kind == "FAIL"
        print(f"{kind.ljust(5)} {text}")

    if shutil.which("claude"):
        line("OK", "claude found")
    else:
        line("FAIL", "claude not on PATH")
    if quiet(["claude", "agents", "--json"], env=claude_env(team)) == 0:
        line("OK", "claude background sessions available (claude agents)")
    else:
        line(
            "FAIL",
            "claude agents --json failed; background sessions unavailable; teammates would fall back to in-process"
            " subagents",
        )
    if trusted(repo, config_dir(team)):
        line("OK", "repository is trusted for background sessions")
    else:
        line(
            "WARN",
            f"repository not marked trusted; run `claude` once in {repo} and accept the prompt, or launches fail"
            " with 'Workspace not trusted'",
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
