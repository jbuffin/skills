---
"jasonbuffin-skills": minor
---

`run-preflight` drafts `--add-dir` flags for an unattended Copilot CLI lead: `allow-rules.py copilot unattended` now takes one or more skill directories and requires `--run-dir <run-dir>`, and prints an `--add-dir` line for each directory with a warning that the lead can read and write there. The probe for an unattended Copilot lead runs a skill script under exactly those settings, so a missing directory shows as DENIED before the run.
