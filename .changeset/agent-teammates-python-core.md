---
"jasonbuffin-skills": minor
---

agent-teammates: the core scripts and the Claude driver are Python 3.9 stdlib, so they run on Linux without zsh. Run each script as `python3 <teammates>/<name>.py` (`python` on Windows). Update allow rules that name the old paths:

| Old | New |
| --- | --- |
| `scripts/launch-teammate.sh` | `python3 scripts/launch-teammate.py` |
| `scripts/close-teammate.sh` | `python3 scripts/close-teammate.py` |
| `scripts/retask.sh` | `python3 scripts/retask.py` |
| `scripts/retasked.sh` | `python3 scripts/retasked.py` |
| `scripts/watch-teammates.sh` | `python3 scripts/watch-teammates.py` |
| `scripts/verify-report.sh` | `python3 scripts/verify-report.py` |
| `scripts/evidence.sh` | `python3 scripts/evidence.py` |
| `scripts/teammate-tail.sh` | `python3 scripts/teammate-tail.py` |
| `scripts/detect-harness.sh` | `python3 scripts/detect-harness.py` |
| `scripts/harness-available.sh` | `python3 scripts/harness-available.py` |
| `scripts/team-env.zsh` (sourced) | `scripts/team_env.py` (module; `team-env.zsh` stays for the Codex, Copilot and Admiral drivers) |
| `scripts/advisor-family.zsh` (sourced) | `scripts/advisor_family.py` (module; the `.zsh` stays for commodore's `team-preflight.sh`) |
| `scripts/drivers/claude/<op>` | `python3 scripts/drivers/claude/<op>.py` (`advisor-probe`, `available`, `has-skill`, `launch`, `list-skills`, `preflight`, `status`, `stop`, `tail`) |

`team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded.

`evidence.py` runs a declared proof with the first of `zsh`, `bash` and `sh` on `PATH`, where `evidence.sh` always used `zsh`.
