# Only Python scripts ship, and Windows runs them with `py -3`

Every script a skill ships is Python 3.9 stdlib, thin wrappers included. bash is no longer a script language for the skills: on Windows, Codex and Copilot always run tool calls in PowerShell, where a bare `bash` isn't on PATH or resolves to WSL's `System32\bash.exe`, so a bash script would need a `bash.exe` finder everywhere it is called. `validate.sh` fails on any `.sh` or `.zsh` under `skills/`.

**One command text in every shell.** A `SKILL.md` writes `python3 <skill-dir>/scripts/<name>.py <args>`, with forward slashes in `<skill-dir>`. Every skill that ships scripts carries one line: "On Windows, run `py -3` in place of `python3`." In Git Bash, `python3` is usually the Microsoft Store stub, and the python.org installer (what WinGet and the README install) adds only `python.exe` and `py.exe`. Store-only Python isn't supported. The same text runs in Git Bash and PowerShell, so a Claude lead outside Admiral works with either shell tool.

**No interpreter lookup at runtime.** A script runs another script, or a driver operation, as `[sys.executable, <path>.py, ...]`. `drv` is a Python module in agent-teammates that runs `<op>.py`; "missing operation" means `<op>.py` doesn't exist.

**Allow rules are one prefix rule per script,** never a bare `py` or `python3`: Claude `Bash(py -3 <skill-dir>/scripts/<name>.py:*)` (and the same as `PowerShell(...)` when that tool is on), Codex the prefix rule `["py","-3","<skill-dir>/scripts/<name>.py"]` (what `proposedExecpolicyAmendment` holds inside the `pwsh -Command` wrapper), Copilot `shell(py -3 <skill-dir>/scripts/<name>.py)`. On macOS and Linux, `python3` replaces `py -3`.

Supersedes ADR 0012's "bash 3.2 for thin wrappers", its `bash scripts/x.sh` spelling and its rule that `drv` picks the interpreter from the extension. Decided in [#252](https://github.com/jbuffin/skills/issues/252).

## Considered options

- **Python entry points with bash kept as internal glue**: rejected. Two languages plus a finder for `bash.exe` next to `git.exe`.
- **bash entry points, with PowerShell leads calling Git Bash by path**: rejected. The command differs per shell, and allow rules must match an install-dependent `bash.exe` path.
- **A `.ps1` shim next to each script**: rejected. Doubles the files, and Codex and Copilot rules must match `pwsh -File`.
- **`python` everywhere**: rejected. The macOS Command Line Tools ship only `python3`.

## Consequences

The zsh port rewrites wrappers in Python rather than bash. Codex and Copilot leads on Windows get their own minimum version: the release where commodore, crew and agent-teammates ship only Python and the Copilot driver uses the `powershell` tool.
