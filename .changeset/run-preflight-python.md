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
Keychain, and existing items keep working. `secret-store.py` replaces an existing item and keeps its account. It
stores values longer than 128 characters, and refuses a value that isn't printable ASCII (no tab or carriage return)
or is too long for one `security` command (about 2,000 characters), and a service name with spaces, quotes or
backslashes. It fails when it can't reuse the existing item's account, or when the service holds more than one item;
delete the old items, then store again. Usage and error messages now go to stderr. `preflight.py` reads the settings
file as `KEY=value` lines and never runs it, so `$VAR` and `~` in a value stay literal.
