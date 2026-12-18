#!/usr/bin/env python3
"""usage: preflight.py <run-dir>   (see ../CONTRACT.md)"""

import ast
import glob
import itertools
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from codex_lib import (
    LEVEL_FIX,
    Team,
    codex_env,
    codex_on_path,
    detected_level,
    detector_failure_note,
    home_dir,
    read_env_file,
    toml_str,
    utf8_stdio,
)
from supervisor import command as runnable

ARGS = 2
# the command prefixes writers need, as prefix_rule patterns; rules are user-level (~/.codex/rules). An allow rule runs
# its command outside the sandbox, so read-only roles run with --ignore-rules and need none.
NEEDED = [("writers", ["git", "add"]), ("writers", ["git", "commit"])]
STRICT = {"allow": 0, "prompt": 1, "forbidden": 2}
NO_RULE = -1
FORBIDDEN = 2
PROMPT = 1
DOCS = "https://developers.openai.com/codex/sandboxing"
PANIC_HEADER = re.compile(r"thread '.*panicked at ")
MAX_STDERR = 300
INSTALL_BWRAP = "`apt install bubblewrap` or `dnf install bubblewrap`"


def strip_comments(text):
    """The text without # comments (a # inside a string stays)."""
    out, quote, i = [], None, 0
    while i < len(text):
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
            out.append(c)
        elif c == "#":
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


def close_paren(text, i):
    """Index of the ')' that closes the '(' before i, or -1."""
    depth, quote = 1, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def rules_in(text):
    """(pattern, decision) for every prefix_rule(...) call; a pattern element that lists alternatives is expanded."""
    text, found = strip_comments(text), []
    for m in re.finditer(r"\bprefix_rule\s*\(", text):
        end = close_paren(text, m.end())
        if end < 0:
            continue
        try:
            call = ast.parse("f(" + text[m.end() : end] + ")", mode="eval").body
            kw = {k.arg: k.value for k in call.keywords}
            pat = ast.literal_eval(kw["pattern"])
            dec = ast.literal_eval(kw["decision"]) if "decision" in kw else "allow"
        except Exception:
            continue
        if dec not in STRICT or not isinstance(pat, (list, tuple)):
            continue
        opts = [[x] if isinstance(x, str) else list(x) for x in pat if isinstance(x, (str, list, tuple))]
        found += [(list(c), dec) for c in itertools.product(*opts)]
    return found


def quoted(words):
    return ", ".join(f'"{w}"' for w in words)


def check_rules(directory):
    """Prints the rules verdict; returns 1 when a rule writers need is missing, prompts or is forbidden."""
    rules = []
    for path in sorted(glob.glob(os.path.join(glob.escape(directory), "*.rules"))):
        try:
            with open(path, encoding="utf-8") as rule_file:
                rules += rules_in(rule_file.read())
        except Exception:
            pass
    fail, broad = 0, {}
    for who, need in NEEDED:
        covering = [(r, dec) for r, dec in rules if len(r) <= len(need) and need[: len(r)] == r]
        worst = max((STRICT[dec] for _, dec in covering), default=NO_RULE)
        line = f'prefix_rule(pattern=[{quoted(need)}], decision="allow")'
        command = " ".join(need)
        if worst == FORBIDDEN:
            r = next(r for r, dec in covering if dec == "forbidden")
            print(
                f'FAIL  codex: {who} need `{command}`, but prefix_rule(pattern=[{quoted(r)}], decision="forbidden")'
                " forbids it; remove or narrow that rule (rules are user-level)"
            )
            fail = 1
        elif worst == PROMPT:
            r = next(r for r, dec in covering if dec == "prompt")
            print(
                f'FAIL  codex: {who} need `{command}`, but prefix_rule(pattern=[{quoted(r)}], decision="prompt")'
                f" asks first, which stops an unattended run; make it: {line}"
            )
            fail = 1
        elif worst == NO_RULE:
            print(
                f"FAIL  codex: {who} need `{command}`; add this line to a *.rules file in ~/.codex/rules,"
                f" or $CODEX_HOME/rules (rules are user-level): {line}"
            )
            fail = 1
        elif need not in [r for r, _ in covering]:
            broad.setdefault(tuple(covering[0][0]), []).append(command)
    for r, needs in broad.items():
        print(
            f'WARN  codex: prefix_rule(pattern=[{quoted(r)}], decision="allow") is broader than needed;'
            f" it covers {', '.join(needs)}"
        )
    if not fail and not broad:
        print("OK    codex rules cover what writers need (read-only roles run without rules)")
    return fail


def git_config(repo, *args):
    """(exit code, stdout and stderr together) of `git -C repo config ...`."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, "config", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as err:
        return 127, str(err)
    return done.returncode, done.stdout.rstrip("\n")


def writable_roots(run_dir, values):
    """The roots a writer can write; the run's own checkout (REPO) isn't one, since writers never work there."""
    roots = [os.path.join(run_dir, "reports")]
    if values.get("WORKTREES_DIR"):
        roots.append(values["WORKTREES_DIR"])
    try:
        with open(os.path.join(run_dir, "worktrees.tsv"), encoding="utf-8", errors="replace") as listing:
            roots += [f.split()[2] for f in (line.split() for line in listing) if len(f) >= 3]  # noqa: PLR2004
    except OSError:
        pass
    return roots


def check_hooks_path(run_dir):
    """The core.hooksPath check; returns 1 when a writer could edit a hook and run it outside the sandbox."""
    # The git add and commit rules run outside the sandbox, so Codex writers run with the engineer's permissions; this
    # closes only the core.hooksPath route, as defense in depth.
    values = read_env_file(os.path.join(run_dir, "team.env"))
    repo = values.get("REPO") or values.get("WORKTREE")
    if not repo:
        print("WARN  codex: team.env sets neither REPO nor WORKTREE, so core.hooksPath wasn't checked")
        return 0
    code, cfg = git_config(repo, "--type=path", "--show-origin", "core.hooksPath")
    if code == 1 and not cfg:  # unset
        return 0
    if code != 0:
        print(f"WARN  codex: core.hooksPath wasn't checked; git -C {repo} config failed: {cfg.split(chr(10))[0]}")
        return 0
    origin, _, hooks = cfg.partition("\t")
    if git_config(repo, "--local", "core.hooksPath")[0] == 0:
        fix = f"unset it (git -C {repo} config --unset core.hooksPath)"
    else:
        fix = f"it is set in {origin}; change it there"
    why = ""
    if not hooks.startswith("/"):
        why = f"is the relative path '{hooks}', so each worktree has its own tracked hooks"
    else:
        hooks = os.path.realpath(hooks)
        for root in writable_roots(run_dir, values):
            real = os.path.realpath(root) if root else ""
            if root and (hooks == real or hooks.startswith(real + "/")):
                why = f"is {hooks}, inside {root}, which a writer can write"
                break
    if not why:
        return 0
    print(
        f"FAIL  codex: core.hooksPath in {repo} {why}, so a writer can edit a hook and run it outside the sandbox"
        f" through the git commit rule. Fix: {fix}, or point it at an absolute path outside the repo and every"
        " worktree. This narrows the tracked-hooks route only; it doesn't cover every writable root (/tmp and $TMPDIR"
        " aren't checked), and the git add and git commit rules still give a writer unsandboxed code execution"
        " (see #66)"
    )
    return 1


def run(argv, env=None):
    """(exit code, stdout, stderr) of argv; 127 when it can't start."""
    try:
        done = subprocess.run(
            runnable(argv),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as err:
        return 127, "", str(err)
    return done.returncode, done.stdout, done.stderr


def codex_sandbox(env, mode, *command):
    return run(["codex", "sandbox", "-c", f"sandbox_mode={toml_str(mode)}", "--", *command], env)


def sysctl(key):
    """The key's value, or None when it can't be read (macOS, a kernel without it)."""
    code, out, _ = run(["sysctl", "-n", key])
    return out.strip() if code == 0 else None


def sandbox_fix(stderr):
    userns_off = "0" in (sysctl("kernel.unprivileged_userns_clone"), sysctl("user.max_user_namespaces"))
    no_bwrap = shutil.which("bwrap") is None
    if userns_off and no_bwrap:
        return f"install bubblewrap: {INSTALL_BWRAP}"
    # never suggest lifting the restriction: that would lift it for every program on the machine
    if sysctl("kernel.apparmor_restrict_unprivileged_userns") == "1":
        step = f"install bubblewrap ({INSTALL_BWRAP}), then " if no_bwrap else ""
        return (
            f"AppArmor restricts user namespaces; {step}add the AppArmor profile for the bwrap Codex uses, from {DOCS}"
        )
    first = error_line(stderr)
    return f"{first} (see {DOCS})" if first else f"see {DOCS}"


def error_line(stderr):
    # the line reaches a terminal and an agent, so no control sequences
    lines = ("".join(c for c in line if c.isprintable()).strip() for line in stderr.splitlines())
    return next((line for line in lines if line and not PANIC_HEADER.match(line)), "")[:MAX_STDERR]


def check_windows_sandbox(env):
    """The detected level and a real writer run; returns 1 when there's no sandbox or writers can't start."""
    level, failure = detected_level(env)
    rw_code, _, rw_err = codex_sandbox(env, "workspace-write", sys.executable, "-c", "pass")
    broken = []
    if level is None:
        # the failure is the detector's, so no `windows.sandbox` fix even when the writer run fails too
        quote = detector_failure_note(failure) or "no output"
        broken.append(f"the sandbox level detector run failed ({quote}), so read-only roles can't be checked")
        if rw_code != 0:
            broken.append(f"a workspace-write run exited {rw_code}, so writers can't start: {error_line(rw_err)}")
        print(
            f"FAIL  codex sandbox: {'; '.join(broken)}. Fix: the level can't be read over SSH; "
            "run preflight from a console session"
        )
        return 1
    if level == "none":
        broken.append("the Windows sandbox level is none, so read-only roles aren't isolated")
    elif level == "unelevated":
        print(
            "WARN  codex sandbox: the Windows sandbox level is unelevated, a restricted token with no job or"
            " AppContainer"
        )
    if rw_code != 0:
        broken.append(f"a workspace-write run exited {rw_code}, so writers can't start: {error_line(rw_err)}")
    if broken:
        fix = LEVEL_FIX if level == "none" else f"see {DOCS}"
        print(f"FAIL  codex sandbox: {'; '.join(broken)}. Fix: {fix}")
        return 1
    if level != "unelevated":
        print(f"OK    codex sandbox: the Windows sandbox level is {level} and workspace-write runs")
    return 0


def check_sandbox(env):
    """Two real runs through codex's sandbox; returns 1 when read-only lets a write through or writers can't start."""
    if sys.platform == "win32":
        return check_windows_sandbox(env)
    with tempfile.TemporaryDirectory() as tmp:
        probe = os.path.join(tmp, "probe")
        ro_code, _, ro_err = codex_sandbox(env, "read-only", "sh", "-c", f"touch {shlex.quote(probe)}")
        read_only_open = ro_code == 0 or os.path.exists(probe)
    rw_code, _, rw_err = codex_sandbox(env, "workspace-write", "true")
    broken = []
    if read_only_open:
        broken.append("read-only isn't enforced (a write wasn't refused), so read-only roles could write")
    if rw_code != 0:
        broken.append(f"a workspace-write run exited {rw_code}, so writers can't start")
    if not broken:
        print("OK    codex sandbox: read-only refuses a write and workspace-write runs")
        return 0
    # workspace-write first: a read-only run that let the write through usually says nothing
    failed = [err for bad, err in ((rw_code != 0, rw_err), (read_only_open, ro_err)) if bad]
    fix = sandbox_fix("\n".join(failed))
    print(f"FAIL  codex sandbox: {'; '.join(broken)}. Fix: {fix}")
    return 1


def check_login(env):
    """Returns 1 when codex has no login; preflight never logs in."""
    if run(["codex", "login", "status"], env)[0] == 0:
        print("OK    codex logged in")
        return 0
    print(
        "FAIL  codex: not logged in. Fix: `codex login --device-auth` (works over SSH) or"
        " `printenv OPENAI_API_KEY | codex login --with-api-key`"
    )
    return 1


def main():
    utf8_stdio()
    if len(sys.argv) != ARGS or not os.path.isfile(os.path.join(sys.argv[1], "team.env")):
        print(__doc__)
        return 5
    fail = 0
    if codex_on_path():
        print("OK    codex found")
    else:
        print("FAIL  codex not on PATH")
        fail = 1
    # codex loads every *.rules file under its rules directory; there's no command to ask it, so they are read as text.
    codex_home = os.environ.get("CODEX_HOME") or os.path.join(home_dir(), ".codex")
    fail |= check_rules(os.path.join(codex_home, "rules"))
    fail |= check_hooks_path(sys.argv[1])
    if codex_on_path():
        # team.env is read, never prepared, so the run dir is untouched
        env = codex_env(Team(sys.argv[1], prepare=False))
        fail |= check_sandbox(env)
        fail |= check_login(env)
    return fail


if __name__ == "__main__":
    sys.exit(main())
