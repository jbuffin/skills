---
"jasonbuffin-skills": patch
---

`agent-teammates`: re-tasking a retired Claude teammate resumes it with its full `sessionId`, looked up in `claude agents --json --all`, instead of its short id, which started a new session. `resume.py` exits 0 only once the original session is live again under its name. Otherwise it exits 1, stops the session the resume started in its place, and `retask.py` records nothing.
