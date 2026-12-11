---
"jasonbuffin-skills": patch
---

agent-teammates' watchdog now exits after its first event, or after 30 polls, unless you pass `--stream`, so a coordinator that runs it as a background command is woken. Run it under the Monitor tool with `--stream`.
