---
"jasonbuffin-skills": minor
---

On Windows, `agent-teammates` now runs each Codex and Copilot turn in a named Job Object, so status reports a live turn, stop ends the turn and every process it started, and a stopped session can be resumed. A sandbox that refuses to let a process leave its job gets `NO_BG:` with exit 2. macOS and Linux behave as before.
