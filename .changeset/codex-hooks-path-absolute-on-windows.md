---
"jasonbuffin-skills": patch
---

The Codex preflight on Windows now treats a `core.hooksPath` like `C:\hooks` as an absolute path. It called every Windows path relative, so it never checked whether a writer could write to the hooks folder.
