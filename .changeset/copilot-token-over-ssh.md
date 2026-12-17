---
"jasonbuffin-skills": minor
---

`agent-teammates`: in a Windows session with no Credential Manager (key-auth SSH), Copilot teammates and preflight use the `agent-team/copilot/github-token` secret, unless `COPILOT_GITHUB_TOKEN` is already set; without either, a failed preflight turn names both. `run-preflight`: in such a session the `gh not authenticated` failure says to set `GH_TOKEN`.
