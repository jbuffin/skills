---
"jasonbuffin-skills": patch
---

`agent-teammates`: a Claude teammate the daemon retires under memory pressure now reads `retired` in `status`, and the watchdog prints `GONE <name> <id> retired`. `GONE` also fires after a fresh `.done` marker. `retask.py` resumes a retired Claude teammate with `claude --bg --resume` in its workdir and the flags its launch used, instead of telling the lead to use SendMessage.
