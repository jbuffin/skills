---
"jasonbuffin-skills": patch
---

On Windows, the `agent-teammates` and `commodore` scripts now write plain ASCII for their own text, so hint lines and usage read the same in PowerShell and Git Bash. Every `agent-teammates` entry point writes UTF-8 to stdout and stderr, so a teammate's text with characters outside the console code page prints instead of crashing, and a driver op's captured output is read as UTF-8.
