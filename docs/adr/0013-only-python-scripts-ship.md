# Only Python scripts ship, and Windows runs them with `python`

Every script a skill ships is Python 3.9 stdlib, thin wrappers included. bash is no longer a script language for the skills: on Windows, Codex and Copilot always run tool calls in PowerShell, where a bare `bash` isn't on PATH or resolves to WSL's `System32\bash.exe`, so a bash script would need a `bash.exe` finder everywhere it is called. `validate.sh` fails on any `.sh` or `.zsh` under `skills/`.

**One command text in every shell.** A `SKILL.md` writes `python3 <skill-dir>/scripts/<name>.py <args>`, with forward slashes in `<skill-dir>`. Every skill that ships scripts carries one line: "On Windows, run `python` in place of `python3`." On Windows, `python3` is the Microsoft Store stub in both shells. The supported install is python.org's from WinGet (`Python.Python.3.x`, Admiral's dependency and the README's line), which puts `python.exe` on PATH ahead of the stub. The python.org installer on its own adds only `py` to PATH. Store-only Python isn't supported. When `python` is missing, or is the stub (exit 9009, or 49 in Git Bash, with "Python was not found"), the agent tells the user to install Python 3.9+ with WinGet and doesn't try another spelling. The same text runs in Git Bash and PowerShell, so a Claude lead outside Admiral works with either shell tool.

**No interpreter lookup at runtime.** A script runs another script, or a driver operation, as `[sys.executable, <path>.py, ...]`. `drv` is a Python module in agent-teammates that runs `<op>.py`; "missing operation" means `<op>.py` doesn't exist.

**Allow rules are one prefix rule per script,** never a bare `python` or `python3`: Claude `Bash(python <skill-dir>/scripts/<name>.py:*)` (and the same as `PowerShell(...)` when that tool is on), Codex the prefix rule `["python","<skill-dir>/scripts/<name>.py"]` (what `proposedExecpolicyAmendment` holds inside the `pwsh -Command` wrapper). A matching Codex rule also runs the script outside Codex's sandbox. Copilot's allow rules never match past the command and its first subcommand, so Copilot has no per-script rule. An unattended Copilot lead gets `shell(python)`, which lets any Python code run, and run-preflight says so when it proposes it. An attended lead answers Copilot's prompt. Copilot writers keep `--allow-all-tools` with their denies, and read-only teammates never get `shell(python)`. Decided in [#287](https://github.com/jbuffin/skills/issues/287). On macOS and Linux, `python3` replaces `python`.

Supersedes ADR 0012's "bash 3.2 for thin wrappers", its `bash scripts/x.sh` spelling and its rule that `drv` picks the interpreter from the extension. Decided in [#252](https://github.com/jbuffin/skills/issues/252). The Windows spelling changed from `py -3` to `python` in [#266](https://github.com/jbuffin/skills/issues/266), after a probe ([#286](https://github.com/jbuffin/skills/issues/286)) showed that `py -3` finds no per-user Python inside the MXC sandbox (Copilot `--sandbox`, Codex `windows.sandbox=mxc`) and bare `python` does.

## Considered options

- **Python entry points with bash kept as internal glue**: rejected. Two languages plus a finder for `bash.exe` next to `git.exe`.
- **bash entry points, with PowerShell leads calling Git Bash by path**: rejected. The command differs per shell, and allow rules must match an install-dependent `bash.exe` path.
- **A Copilot hook that allows exact script commands**: rejected. A hook's allow beats `--deny-tool`, so the writer denies would depend on our hook code. It also needs a hook install and folder trust.
- **A `.ps1` shim next to each script**: rejected. Doubles the files, and Codex and Copilot rules must match `pwsh -File`.
- **`python` everywhere**: rejected. The macOS Command Line Tools ship only `python3`.
- **`py -3` on Windows**: rejected. The launcher finds installs only in the registry, and an AppContainer can't read a per-user install's `HKCU` key, so `py -3` exits 112 in MXC. An all-users install might work there, but it needs admin.

## Consequences

The zsh port rewrites wrappers in Python rather than bash. Codex and Copilot leads on Windows get their own minimum version: the release where commodore, crew and agent-teammates ship only Python and the Copilot driver uses the `powershell` tool.
