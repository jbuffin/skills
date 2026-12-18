---
"jasonbuffin-skills": patch
---

`agent-teammates`: a re-task now restarts the watchdog's BLOCKED and STALL repeat limit and the BLOCKED count for that teammate. Before, a teammate that went BLOCKED again within ten minutes of its last alert got no alert for the new turn, so the lead never heard it had stopped.
