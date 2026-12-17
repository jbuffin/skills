---
"jasonbuffin-skills": minor
---

commodore: reports each teammate's harness and, inside an Admiral ship, its access in Admiral's words, through the new `scripts/crew-access.py`. Access comes from `admiral crew list --json`, never from the role or `--read-only`; outside a ship the report shows the harness only. After launching a reading role in a ship, the coordinator runs it. A reviewer, security reviewer, brief checker, triager or fix checker launched as a writer doesn't count as a review: the coordinator closes it and launches it once more `--read-only`, and if that one is flagged too, the build mission sends the unit's review to a human. The build unit summary gains a `Crew:` line.
