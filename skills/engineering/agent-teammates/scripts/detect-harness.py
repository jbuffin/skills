#!/usr/bin/env python3
"""usage: detect-harness.py"""

import os

from team_env import utf8_stdio

utf8_stdio()

# CODEX_THREAD_ID is exact: match no *CODEX* pattern, since cmux sets CMUX_CODEX_* in ordinary shells.
if os.environ.get("CLAUDECODE") == "1":
    print("claude")
if os.environ.get("CODEX_THREAD_ID"):
    print("codex")
# COPILOT_CLI=1 is exact. Copilot passes its parent's environment through, so one started from a Claude Code shell
# prints both lines; no signal wins.
if os.environ.get("COPILOT_CLI") == "1":
    print("copilot")
