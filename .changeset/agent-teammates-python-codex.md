---
"jasonbuffin-skills": minor
---

agent-teammates: the Codex driver is Python 3.9 stdlib, so it runs on Linux without zsh. Run each operation as `python3 <teammates>/drivers/codex/<op>.py`. Update allow rules that name the old paths:

| Old | New |
| --- | --- |
| `scripts/drivers/codex/available` | `python3 scripts/drivers/codex/available.py` |
| `scripts/drivers/codex/has-skill` | `python3 scripts/drivers/codex/has-skill.py` |
| `scripts/drivers/codex/launch` | `python3 scripts/drivers/codex/launch.py` |
| `scripts/drivers/codex/list-skills` | `python3 scripts/drivers/codex/list-skills.py` |
| `scripts/drivers/codex/preflight` | `python3 scripts/drivers/codex/preflight.py` |
| `scripts/drivers/codex/send` | `python3 scripts/drivers/codex/send.py` |
| `scripts/drivers/codex/status` | `python3 scripts/drivers/codex/status.py` |
| `scripts/drivers/codex/stop` | `python3 scripts/drivers/codex/stop.py` |
| `scripts/drivers/codex/tail` | `python3 scripts/drivers/codex/tail.py` |
| `scripts/drivers/codex/turn` | `python3 scripts/drivers/codex/turn.py` |
| `scripts/drivers/codex/lib.zsh`, `skills.zsh` (sourced) | `scripts/drivers/codex/codex_lib.py` (private module) |

`team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded. The session state file `codex-<thread>.state` is now JSON and the new scripts don't read the old zsh-written files, so close Codex teammates before upgrading. `team-env.zsh` now serves only the Copilot driver.

Two behaviors differ for callers: `launch` and `send` leave out `-m` when the teammate has no model (the zsh passed a bare `-m`), `tail` requires a numeric line count, printing its usage and exiting 5 otherwise, and `send` exits 1 and records nothing when the teammate's working directory is gone (the zsh exited 0 and the failure surfaced later as `BLOCKED`).
