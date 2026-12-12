---
"jasonbuffin-skills": minor
---

agent-teammates: teammates inherit the run's recorded secret backend. When `team.env` records `SECRET_BACKEND`, every plain claude, codex and copilot teammate and every Admiral codex boat sees the value in its shell as `AGENT_TEAM_SECRET_BACKEND`, on launch and after each re-task, so run-preflight's secret helpers use the same backend. The launcher never passes on a bare `SECRET_BACKEND`, even one the caller exports, because libsecret reads it as its own setting. A name that isn't a secret backend exits 5 on launch and re-task. Admiral claude and copilot boats don't get it and launch as before, because `admiral crew launch` has no way to set a boat's environment.
