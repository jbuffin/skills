# Scripts are bash 3.2 glue or Python 3.9 stdlib, never zsh

The scripts the skills ship must run on macOS, Linux and native Windows, so zsh goes, and the language is picked per script by what it does. **Python 3.9 stdlib** handles anything with logic, state, timing, JSON, process control or platform-specific calls. **bash 3.2** is only for thin wrappers around one or two CLI calls. If a script would need a BSD/GNU split, a bash-4 feature or a lock, it is Python. The floors are what macOS ships (`/bin/bash` and the Command Line Tools' `python3`). No logic moves into skill prose: deterministic steps stay scripts. `jq` is not a dependency; `gh --jq` or Python takes its place.

**Invocation names the interpreter.** Shebangs are `#!/usr/bin/env bash` and `#!/usr/bin/env python3`, and every command in a `SKILL.md` is written `bash scripts/x.sh` or `python3 scripts/x.py`, so nothing depends on the exec bit or shebang handling. How Windows spells those calls is decided separately.

**The driver contract keeps its shape.** Operation names, arguments, exit codes, stdout lines, `teammates.tsv`, `team.env` and `driver.env` don't change. Each operation file carries an extension (`launch.sh` or `launch.py`), and `drv` picks the interpreter from it; "missing operation" means neither file exists. `team.env` and `driver.env` stay plain `KEY=value` lines with no quoting, expansion or command substitution. They are parsed, never sourced, so bash and Python read them the same way and the file can't run code.

**No code is shared across skills.** Skills install one at a time, so a skill may share a module inside its own `scripts/`, but it reaches another skill only by running that skill's scripts or reading its declared files.

Decided in [#85](https://github.com/jbuffin/skills/issues/85). Superseded in part by ADR 0013: only Python ships, and `drv` runs `.py` operations only.

## Considered options

- **Keep zsh as a stated requirement**: rejected. Debian, Ubuntu and the CI runners don't ship it, shellcheck can't lint it, and it doesn't run natively on Windows.
- **POSIX sh**: rejected. Too weak for the logic, and bash is present wherever sh matters.
- **Python everywhere**: rejected. One-line CLI wrappers gain nothing from it.
- **bash everywhere**: rejected. bash 3.2 lacks associative arrays and locks, external tools still split BSD/GNU, and Codex and Copilot on Windows run PowerShell, not bash.

## Consequences

Each skill is ported in its own slice, so the tree is mixed for a while. `validate.sh` blocks new zsh scripts and fails on any left at the end.
