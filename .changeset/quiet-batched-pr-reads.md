---
"jasonbuffin-skills": minor
---

Commodore reads and watches a batch of PRs with `pr-status.py`: one GraphQL request per 30 PRs, and on GitHub's hourly
limit it waits for the reset. A PR-feedback run now waits for checks with it, and a build's completion gate reads every
PR together.
