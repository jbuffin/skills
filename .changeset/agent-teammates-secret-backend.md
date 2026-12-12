---
"jasonbuffin-skills": minor
---

agent-teammates: teammates inherit the run's recorded secret backend. When `team.env` has `SECRET_BACKEND`, every plain claude, codex and copilot teammate and every Admiral codex boat sees it in its shell, on launch and after each re-task, so run-preflight's secret helpers use the same backend. A name that isn't a secret backend exits 5 on launch and re-task. Admiral claude and copilot boats don't get it and launch as before, because `admiral crew launch` has no way to set a boat's environment.
