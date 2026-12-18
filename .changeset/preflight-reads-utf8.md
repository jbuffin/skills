---
"jasonbuffin-skills": patch
---

`run-preflight` on Windows now reads the settings file, the scanned files and the CI workflow as UTF-8. It decoded them with the console code page before, so a non-ASCII character in a secret name or a workflow file was misread.
