---
"jasonbuffin-skills": minor
---

`agent-teammates`, `commodore` and `crew`: inside an Admiral ship every teammate is now a crew boat, including read-only Codex and Copilot teammates and Codex and Copilot under `ADMIRAL_AUTOPILOT=1`, so `--member` works for them too. The watchdog saves a read-only Codex or Copilot boat's closing message as its report. A launch under a name a boat already holds says what to do next. Before you upgrade, close the teammates still running from an earlier version: nothing watches or stops a read-only teammate that it launched headless inside a ship (an `admiral-delegated` file in the team directory lists them). Such a teammate reads as GONE afterwards, and closing it then doesn't stop a turn that is still running.
