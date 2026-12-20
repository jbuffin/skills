---
"jasonbuffin-skills": minor
---

`commodore` now puts merge steps in every stacked PR. A PR whose base is another unit's branch starts its body with a `## How to merge` section, written for a gh stack or for plain stacked branches, and `pr-ready.py` won't mark it ready without one. Before, an engineer told only "merge #A, then #B" could merge an upper PR into the branch below instead of the trunk. `references/modes.md` also says how to ship a stack as plain branches when `gh stack` is missing or refused, as it is in an Admiral autopilot ship, and how to rebase after a squash merge.
