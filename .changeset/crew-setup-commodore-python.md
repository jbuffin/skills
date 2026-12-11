---
"jasonbuffin-skills": minor
---

crew and setup-commodore: `context` and `crew-draft` are Python 3.9 stdlib, so they run on Linux without zsh, and crew-draft no longer needs `jq`. Run each as `python3 <skill>/scripts/<name>.py`. Update allow rules that name the old commands:

| Old | New |
| --- | --- |
| `zsh crew/scripts/context.sh` | `python3 crew/scripts/context.py` |
| `zsh setup-commodore/scripts/crew-draft.sh` | `python3 setup-commodore/scripts/crew-draft.py` |
