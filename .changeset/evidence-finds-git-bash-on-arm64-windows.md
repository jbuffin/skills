---
"jasonbuffin-skills": patch
---

`evidence.py` on Windows on Arm now finds Git's own bash when `git.exe` sits in Git for Windows' `clangarm64\bin` folder, and in its `clang64\bin` and `mingw32\bin` folders. It reported "no shell to run the proof" there before, so a declared proof never ran.
