---
"jasonbuffin-skills": minor
---

agent-teammates: the Codex driver's `preflight.py` now runs two commands through `codex sandbox` and fails, printing one fix, when read-only lets a write through or a workspace-write run can't start. It also fails when `codex login status` does, naming `codex login --device-auth` and the `--with-api-key` pipe. It never runs `sudo`, logs in or writes config.

commodore's Codex reference gains the Linux prerequisites for these checks.
