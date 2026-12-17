---
"jasonbuffin-skills": minor
---

`run-preflight` drafts its script allow rules with a new helper, `allow-rules.py`, for Claude Code's Bash and PowerShell tools and for Codex. On Windows all three use `python` and one `C:/…` forward-slash path, and a Claude rule for a path with no space comes as an unquoted and quoted pair, so rules drafted before may need redrafting. The probe's secret read and wait loop no longer assume a Unix shell.
