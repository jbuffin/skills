#!/usr/bin/env python3
"""usage: allow-rules.py <rule-form> <skill-dir> <script>...
       allow-rules.py copilot <attended|unattended> <skill-dir> [--secrets]
<rule-form> is claude-bash, claude-powershell or codex.
"""

from __future__ import annotations

import json
import re
import sys

FORMS = {"claude-bash": "Bash", "claude-powershell": "PowerShell", "codex": "prefix_rule"}
MIN_ARGS = 3
COPILOT_MIN_ARGS = 2
DRIVE_LETTER = re.compile(r"[A-Za-z]:[\\/]")
# A rule on any of these would let an agent read or replace a secret.
NO_RULE = {
    "secret-run.py": "pin its rule by hand to one service, variable and consumer",
    "secret_win.py": "it gets no rule, since its read prints the secret",
    "secret-store.py": "it gets no rule, since only the engineer runs it, in their own terminal",
}


def refusal(script: str) -> str:
    """Return why the script gets no drafted rule, or an empty string."""
    if "/" in script or "\\" in script or ".." in script or not script.endswith(".py"):
        return f"{script!r} is not a bare .py file name"
    # Windows and default macOS volumes ignore case, so any casing runs the same file.
    name = script.casefold()
    if name in NO_RULE:
        return f"no rule for {script}: {NO_RULE[name]}"
    return ""


def rules(form: str, skill_dir: str, script: str) -> list[str]:
    windows = DRIVE_LETTER.match(skill_dir)
    interpreter = "python" if windows else "python3"
    path = skill_dir.replace("\\", "/").rstrip("/") + f"/scripts/{script}"
    if form == "codex":
        pattern = ", ".join(json.dumps(part, ensure_ascii=False) for part in (interpreter, path))
        return [f'prefix_rule(pattern=[{pattern}], decision="allow")']
    # Claude matches a rule only in its own quoting, and agents may quote a no-space Windows path.
    quoted = f'"{path}"'
    typed = [path, quoted] if windows else [path]
    if " " in path:
        typed = [quoted]
    return [f"{FORMS[form]}({interpreter} {spelling}:*)" for spelling in typed]


def copilot(args: list[str]) -> int:
    """Print an unattended lead's rule and its warnings; an attended lead gets none."""
    lead, skill_dir, *flags = args if len(args) >= COPILOT_MIN_ARGS else ("", "")
    if lead not in ("attended", "unattended") or skill_dir.startswith("-") or flags not in ([], ["--secrets"]):
        print(__doc__, end="", file=sys.stderr)
        return 5
    if lead == "attended":
        print("no rule: Copilot's own prompt handles it", file=sys.stderr)
        return 0
    rule = "shell(python)" if DRIVE_LETTER.match(skill_dir) else "shell(python3)"
    print(rule)
    print(f"WARN  {rule} lets any Python code run")
    if flags:
        print("WARN  the Copilot lead can read every secret in the run, not only through the pinned consumers")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["copilot"]:
        return copilot(args[1:])
    if len(args) < MIN_ARGS or args[0] not in FORMS:
        print(__doc__, end="", file=sys.stderr)
        return 5
    form, skill_dir, *scripts = args
    for script in scripts:
        reason = refusal(script)
        if reason:
            print(reason, file=sys.stderr)
            return 5
    # A Windows pipe defaults to a code page that can't hold every user folder name.
    sys.stdout.reconfigure(encoding="utf-8")
    for script in scripts:
        print(*rules(form, skill_dir, script), sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
