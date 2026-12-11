---
"jasonbuffin-skills": patch
---

Commodore treats every red check as a bug to fix at its cause: finding cards no longer offer a rerun, a run ships
only on green CI with no named exceptions, and `watch-ci.sh` watches every check on the branch's head commit instead
of one workflow.

`watch-ci.sh` stays zsh (the Python port is out of scope here). It exits 3 when no check or run appears, and 1 on a red
check or one still pending after `WATCH_CI_CEILING` seconds; a repository with no workflows and no required checks is
profiled `ci: none` and skips the watch. `CI_WORKFLOW` no longer affects `watch-ci.sh`, which narrows to one workflow's
runs only by its third argument; `run-preflight` still reads it to check that the workflow runs on the run's branches.
