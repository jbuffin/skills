---
"jasonbuffin-skills": patch
---

On Windows, `agent-teammates` now reads the caller's own token before a launch or re-task and exits 2 with `NO_BG:` when the caller runs in a Codex sandbox (`mxc`, `unelevated` or `elevated`), instead of exiting 1 from a failed start. Outside a sandbox, on other platforms and inside an Admiral ship nothing changes.
