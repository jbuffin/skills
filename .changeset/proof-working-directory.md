---
"jasonbuffin-skills": patch
---

The `agent-teammates` contract now says where to run `evidence.py`: from the worktree root, unless the command needs another folder. `evidence.py` runs its command in the shell's current directory, so a teammate that had left its shell in another folder could fail a proof or check the wrong one.
