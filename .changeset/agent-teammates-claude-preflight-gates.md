---
"jasonbuffin-skills": minor
---

agent-teammates: the Claude driver's `preflight.py` now fails, printing the fix, on each first-run gate of `claude --bg`: no login (`claude auth status`), an untrusted repository (formerly a WARN), and, under `PERMISSION_MODE=bypassPermissions`, an unaccepted bypass disclaimer. It never writes `~/.claude.json`.

When Claude Code has no login of its own, teammates use a `claude setup-token` token stored as `agent-team/claude/oauth-token` (run-preflight's `secret-store.py`). `launch.py` passes it to the daemon through `secret-run.py`. With the stored token, preflight fails while a claude daemon is already running and prints the stop command; it never stops the daemon. Inside an Admiral ship the daemon line is dropped, like the other `claude --bg` lines.
