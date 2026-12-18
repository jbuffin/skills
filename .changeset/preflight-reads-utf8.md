---
"jasonbuffin-skills": patch
---

`run-preflight` on Windows now reads and rewrites the settings file (including the `SECRET_BACKEND` record it appends) and reads the CI workflow file in `ci-branch-check.py` as UTF-8. It used the system's ANSI code page before, so a non-ASCII character in a settings or workflow file was misread or failed the branch check.
