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

`team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded. `pr-ready` no longer needs `jq`.
