---
"jasonbuffin-skills": minor
---

On Windows, `agent-teammates` now runs each Codex and Copilot turn in a named Job Object, so status reports a live turn, stop ends the turn and the processes it started (one that escaped the Job Object, as under the Store `pwsh.exe`, is tracked while the turn runs and ended with it, unless its parent started it and exited between two checks, or Windows refused to move it into the Job Object and the supervisor was then killed), and a stopped session can be resumed. A sandbox that refuses to let a process leave its job gets `NO_BG:` with exit 2. macOS and Linux behave as before.
