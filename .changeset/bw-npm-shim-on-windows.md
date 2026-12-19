---
"jasonbuffin-skills": patch
---

run-preflight: on Windows, the `bw` secret backend starts the Bitwarden CLI that npm installs as a `.cmd` shim. It runs node on the shim's script, so a service name never passes through cmd.exe. The `op` and `bw` CLIs are now looked up only in the absolute folders on `PATH`, never in the working directory.
