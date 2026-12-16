---
"jasonbuffin-skills": minor
---

`agent-teammates`, `commodore` and `crew`: inside an Admiral ship every teammate is now a crew boat, including read-only Codex and Copilot teammates and Codex and Copilot under `ADMIRAL_AUTOPILOT=1`, so `--member` works for them too. The watchdog saves a read-only Codex or Copilot boat's closing message as its report. A launch under a name a boat already holds says what to do next. A teammate that an earlier version launched headless inside a ship now reads as GONE: close it and launch it again; closing it doesn't stop a turn that is still running.
