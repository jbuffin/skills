---
"jasonbuffin-skills": minor
---

agent-teammates: the Copilot driver is Python 3.9 stdlib, so it runs on Linux without zsh, perl, jq or uuidgen. Run each operation as `python3 <teammates>/drivers/copilot/<op>.py`. Update allow rules that name the old paths:

| Old | New |
| --- | --- |
| `scripts/drivers/copilot/available` | `python3 scripts/drivers/copilot/available.py` |
| `scripts/drivers/copilot/has-skill` | `python3 scripts/drivers/copilot/has-skill.py` |
| `scripts/drivers/copilot/launch` | `python3 scripts/drivers/copilot/launch.py` |
| `scripts/drivers/copilot/list-skills` | `python3 scripts/drivers/copilot/list-skills.py` |
| `scripts/drivers/copilot/preflight` | `python3 scripts/drivers/copilot/preflight.py` |
| `scripts/drivers/copilot/send` | `python3 scripts/drivers/copilot/send.py` |
| `scripts/drivers/copilot/status` | `python3 scripts/drivers/copilot/status.py` |
| `scripts/drivers/copilot/stop` | `python3 scripts/drivers/copilot/stop.py` |
| `scripts/drivers/copilot/tail` | `python3 scripts/drivers/copilot/tail.py` |
| `scripts/drivers/copilot/lib.zsh` and `skills.zsh` (sourced) | `scripts/drivers/copilot/copilot_lib.py` (module) |

Sessions started on the zsh driver can be resumed: the state files keep their format. `team.env` is read literally, so `~` and `$VAR` are no longer expanded in the Copilot driver either, and `export KEY=` lines are ignored (the key is unset): write `KEY=value`.

`scripts/team-env.zsh` is removed: no driver sources it now.
