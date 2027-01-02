---
'jasonbuffin-skills': minor
---

Commodore now enforces a real stack in stack mode: `unit-worktree.py new` refuses, the new `stack-check.py` verifies that each PR is based on the branch below and that the unmerged ones are one GitHub stack on the run's base branch, and `pr-ready.py` runs that check. Shipping without a stack takes the engineer's answer to a `stack-fallback` question, recorded in `STACK_FALLBACK`. With that approval, pre-flight only warns about a missing or old gh-stack.
