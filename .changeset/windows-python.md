---
"jasonbuffin-skills": minor
---

On Windows, `agent-teammates`, `commodore`, `crew`, `retro`, `run-preflight` and `setup-commodore` run `python` in place of `python3`. When Python is missing or is the Microsoft Store stub, the agent stops, tells you to run `winget install Python.Python.3.13`, and doesn't try `py -3`. `run-preflight` now fails on a missing or stub Python, and Commodore's pre-flight checks for `python` on Windows.
