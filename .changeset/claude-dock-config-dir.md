---
"jasonbuffin-skills": patch
---

agent-teammates: inside an Admiral ship the Claude driver runs `claude` with the fleet dock's `CLAUDE_CONFIG_DIR` (`fleets.<fleet>.claude.env` in `~/.admiral/config.json`). A Copilot or Codex ship has no `CLAUDE_CONFIG_DIR` of its own, so since the login check of #320 the preflight checked login and trust under `~/.claude` and failed with "claude is not logged in" for a fleet whose Claude login lives elsewhere. The login `FAIL` now names the config dir it checked.
