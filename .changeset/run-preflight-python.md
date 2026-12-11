---
"jasonbuffin-skills": minor
---

run-preflight's scripts are now Python, and it gains a secret backend and a command that stores secrets. Allow rules
name the script paths, so update yours:

- `run-preflight/scripts/preflight.sh` → `run-preflight/scripts/preflight.py`
- `run-preflight/scripts/secret-run.sh` → `run-preflight/scripts/secret-run.py`
- new: `run-preflight/scripts/secret-backend.py`
- new: `run-preflight/scripts/secret-store.py`

Run each as `python3 <skill-dir>/scripts/<name>.py` (`python` on Windows). The only secret backend is the macOS
Keychain, and existing items keep working. Usage and error messages now go to stderr. `preflight.py` reads the settings
file as `KEY=value` lines and never runs it, so `$VAR` and `~` in a value stay literal.
