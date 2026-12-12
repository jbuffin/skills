---
"jasonbuffin-skills": minor
---

run-preflight: the secret helpers work on Linux. They detect the secret backend (macOS Keychain, then `secret-tool`, `keyctl`, `systemd-creds`), and `op`, `pass` and `bw` are used through `AGENT_SECRET_BACKEND`. `preflight.py` checks the backend on every run, fails naming `libsecret-tools` and `keyutils` when there is none, and records `SECRET_BACKEND` in the run's settings file. A process gets the recorded name as `AGENT_TEAM_SECRET_BACKEND`, ranked below `AGENT_SECRET_BACKEND`, because libsecret reads `SECRET_BACKEND` itself. See `references/secret-backends.md`.

commodore: a new `team.env` sets `REQUIRED_TOOLS` to the tool of the detected secret backend instead of `security`. An existing `team.env` keeps its value.
