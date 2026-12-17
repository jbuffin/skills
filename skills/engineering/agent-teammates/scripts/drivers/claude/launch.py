#!/usr/bin/env python3
"""usage: launch.py <team-dir> <name> <workdir> <model> <prompt-file> <read-only: 0|1>   (see ../CONTRACT.md)"""

import json
import os
import re
import shutil
import subprocess
import sys

from claude_lib import (
    TOKEN,
    Team,
    advisor_same_family,
    bg_id,
    credential,
    list_agents,
    live_named,
    main,
    run_claude,
    strip_ansi,
    usage,
)
from platform_paths import edit_deny_root

ARGS = 6
BAD_ARGS = 5
NO_BG = 2
SHOWN = 5
BG_WARNING = "warning: --bg manages the session id"


def viewer(team, session_id):
    """Opens a pane attached to the session when VIEWER asks for one; returns its ref or ""."""
    if sys.platform == "win32":
        return ""
    attach = f"claude attach {session_id}"
    kind = team.get("VIEWER")
    try:
        if kind == "cmux":
            if sys.platform != "darwin":
                return ""
            workspace, surface = team.get("CMUX_WORKSPACE"), team.get("CMUX_SURFACE")
            if not (os.access(team.cmux, os.X_OK) and workspace):
                return ""
            target = ["--workspace", workspace, *(["--surface", surface] if surface else [])]
            out = subprocess.run(
                [team.cmux, "new-split", "right", *target, "--focus", "false", "--command", attach],
                capture_output=True,
                text=True,
                check=False,
            ).stdout
            found = re.search(r"surface:[0-9A-Za-z-]*", out)
            return found.group(0) if found else ""
        if kind == "tmux" and team.get("TMUX"):
            return subprocess.run(
                ["tmux", "split-window", "-d", "-h", "-P", "-F", "#{pane_id}", attach],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
    except OSError:
        pass
    return ""


class Launch:
    def __init__(self, argv):
        self.team = Team(argv[0])
        self.name, self.workdir, self.chosen, self.prompt = argv[1:5]
        self.read_only = argv[5] == "1"

    def refused(self):
        """The exit code when no session may start, after saying why; None to go ahead."""
        # not NO_BG: the in-process fallback couldn't be kept from editing either
        if self.read_only and edit_deny_root(self.workdir) is None:
            print(f"can't deny a read-only teammate edits in a network folder; use a local disk, not {self.workdir}")
            return BAD_ARGS
        if not shutil.which("claude"):
            print("claude is not on PATH")
            return 1
        live = list_agents(self.team)
        if live is None:
            print(f"couldn't list live sessions (claude agents --json failed); retry before launching {self.name}")
            return 1
        if live_named(live, self.name):
            print(f"a live session is already named {self.name}; close it first or pick another name")
            return 5
        return None

    def argv(self):
        w, team = self.workdir, self.team
        # --disallowedTools takes several values, so it goes before another flag, never right before the prompt.
        root = edit_deny_root(w) if self.read_only else None
        if self.read_only and root is None:
            raise ValueError(f"no rule denies edits in {w}")
        deny = ["--disallowedTools", f"Edit({root}/**)", f"NotebookEdit({root}/**)"] if self.read_only else []
        advisor = team.get("ADVISOR")
        # a refused advisor pairing is dropped silently, with no error
        adv = ["--advisor", advisor] if advisor != "none" and not advisor_same_family(self.chosen, advisor) else []
        model = ["--model", self.chosen] if self.chosen else []
        # a --bg session takes the daemon's environment, so the secret backend goes in as settings
        backend = team.secret_backend()
        settings = ["--settings", json.dumps({"env": {"AGENT_TEAM_SECRET_BACKEND": backend}})] if backend else []
        prompt = f"You are teammate {self.name}. Read {self.prompt} and do exactly what it says."
        mode = ["--permission-mode", team.get("PERMISSION_MODE")]
        return ["--bg", "-n", self.name, *deny, *settings, *adv, *model, *mode, prompt]

    def no_bg(self, clean):
        """The launch failed: show why and name the in-process fallback."""
        print("\n".join([ln for ln in clean.splitlines() if not ln.startswith(BG_WARNING)][:SHOWN]))
        if "not trusted" in clean:
            print(
                "the folder isn't trusted: run `claude` once in the repository and accept the prompt"
                " (worktrees inside it inherit trust)"
            )
        ro = f", read-only (no edits in {self.workdir})" if self.read_only else ""
        print(
            f"NO_BG: run {self.name} as an in-process subagent with model={self.chosen}, working in {self.workdir}{ro},"
            f" task: read {self.prompt}. It inherits the coordinator's configured advisor, if any."
        )
        return NO_BG

    def start(self):
        refused = self.refused()
        if refused is not None:
            return refused
        # the launch that starts the daemon hands it the token; every later teammate inherits the daemon's environment
        token = credential(self.team) == TOKEN
        rc, out = run_claude(self.team, self.argv(), cwd=self.workdir, token=token)
        clean = strip_ansi(out).rstrip("\n")
        session_id = bg_id(clean)
        if rc != 0:
            return self.no_bg(clean)
        # Started, but the id didn't parse: a session may be running, so don't fall back to a second, in-process copy.
        if not session_id:
            print("\n".join(clean.splitlines()[:SHOWN]))
            print(
                f"claude --bg succeeded but printed no session id; find {self.name} in claude agents before relaunching"
            )
            return 1
        ref = viewer(self.team, session_id)
        print(f"{session_id} {ref or '-'}")
        print(f"  watch: claude agents   ·   attach: claude attach {session_id}   ·   output: claude logs {session_id}")
        return 0


def run(argv):
    if len(argv) != ARGS or argv[5] not in ("0", "1"):
        return usage(__doc__)
    return Launch(argv).start()


if __name__ == "__main__":
    main(run)
