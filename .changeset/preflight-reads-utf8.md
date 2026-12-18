---
"jasonbuffin-skills": patch
---

`run-preflight` on Windows now reads the settings file, the scanned files and the CI workflow as UTF-8. It decoded them with the system's ANSI code page before, so a non-ASCII character in a settings or workflow file was misread or failed the branch check.
