---
"jasonbuffin-skills": minor
---

agent-teammates' watchdog (`watch-teammates.py`) now exits after its first event, or after 30 polls, unless you pass `--stream`, so a coordinator that runs it as a background command is woken. On Claude Code, run it under the Monitor tool with `--stream`.
