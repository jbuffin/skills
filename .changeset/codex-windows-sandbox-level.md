---
"jasonbuffin-skills": minor
---

On Windows, `agent-teammates`' Codex driver now reads its Windows sandbox level (`windows.sandbox`). Preflight fails when there is none, warns on `unelevated`, and names `mxc` or `elevated`. A `--read-only` launch or re-task is refused when there is no sandbox, with a line naming the fix, and warns on `unelevated`. The sandbox flags are unchanged, and macOS and Linux behave as before.
