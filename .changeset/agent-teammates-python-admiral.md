---
"jasonbuffin-skills": minor
---

agent-teammates: the Admiral driver is Python 3.9 stdlib, so it runs on Linux without zsh, `jq` or `/usr/bin/python3`. Run each operation as `python3 <teammates>/drivers/admiral/<op>.py`. Update allow rules that name the old paths:

| Old | New |
| --- | --- |
| `scripts/drivers/admiral/advisor-probe` | `python3 scripts/drivers/admiral/advisor-probe.py` |
| `scripts/drivers/admiral/available` | `python3 scripts/drivers/admiral/available.py` |
| `scripts/drivers/admiral/has-skill` | `python3 scripts/drivers/admiral/has-skill.py` |
| `scripts/drivers/admiral/launch` | `python3 scripts/drivers/admiral/launch.py` |
| `scripts/drivers/admiral/list-skills` | `python3 scripts/drivers/admiral/list-skills.py` |
| `scripts/drivers/admiral/preflight` | `python3 scripts/drivers/admiral/preflight.py` |
| `scripts/drivers/admiral/send` | `python3 scripts/drivers/admiral/send.py` |
| `scripts/drivers/admiral/status` | `python3 scripts/drivers/admiral/status.py` |
| `scripts/drivers/admiral/stop` | `python3 scripts/drivers/admiral/stop.py` |
| `scripts/drivers/admiral/tail` | `python3 scripts/drivers/admiral/tail.py` |
| `scripts/drivers/admiral/lib.zsh` (sourced) | `scripts/drivers/admiral/admiral_lib.py` (module) |

`team-env.zsh` stays for the Codex and Copilot drivers.
