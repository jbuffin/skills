---
"jasonbuffin-skills": minor
---

commodore: the run scripts are Python 3.9 stdlib, so they run on Linux without zsh. Run each as `python3 <team>/<name>.py`. Update allow rules that name the old paths:

| Old | New |
| --- | --- |
| `scripts/state-set.sh` | `python3 scripts/state-set.py` |
| `scripts/review-round.sh` | `python3 scripts/review-round.py` |
| `scripts/push-branch.sh` | `python3 scripts/push-branch.py` |
| `scripts/pr-ready.sh` | `python3 scripts/pr-ready.py` |
| `scripts/admiral-io.sh` | `python3 scripts/admiral-io.py` |
| `scripts/watch-ci.sh` | `python3 scripts/watch-ci.py` |
| `scripts/unit-worktree.sh` | `python3 scripts/unit-worktree.py` |
| `scripts/team-init.sh` | `python3 scripts/team-init.py` |
| `scripts/team-preflight.sh` | `python3 scripts/team-preflight.py` |
| `scripts/advisor-probe.sh` | `python3 scripts/advisor-probe.py` |
| `skills/engineering/agent-teammates/scripts/advisor-family.zsh` | `skills/engineering/agent-teammates/scripts/advisor_family.py` (imported, not run) |

`team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded. `pr-ready` no longer needs `jq`. A new `team.env` sets `REQUIRED_TOOLS="git gh python3 security"`: `jq` and `curl` are no longer required. An existing `team.env` keeps its value. agent-teammates' `advisor-family.zsh` is gone; `advisor_family.py` replaces it.
