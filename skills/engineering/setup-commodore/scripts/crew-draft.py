#!/usr/bin/env python3
"""usage: crew-draft.py init <user|repo> [harness] | skills <run> | check <run> | save <run>     (run it from the repo)
  init   makes the run dir, its team.env and <run>/draft/, and copies the target's role-named members into the draft
         (a symlink or a file outside the target is skipped with a WARN on stderr). Prints the run dir, `FROM <dir>`
         or `NEW <dir>`, `ROLESJSON <file>` when the target holds a roles.json, then `ROLES <roles.md>`.
  skills prints `<name><TAB><file><TAB><description>` per skill the harness can load, `-` for no file or description.
  check  casts the crew with the draft as the run layer. Prints the cast table, SHADOWED, OUTRANKED and UNSET lines,
         then `CLEAN` or `NOT CLEAN: <n> warnings`; WARN lines go to stderr.
  save   copies the draft into the target and removes the role-named member of a role the draft leaves out. Prints
         `SAVED <file>` or `REMOVED <file>`; refuses with exit 1, changing nothing, on a symlinked dir or member file.
Exits 1 when cast, list-skills or save fails, 3 when the harness has no list-skills, 5 on a bad call.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
ROLES = (
    "implementer",
    "test-writer",
    "reviewer",
    "security-reviewer",
    "brief-checker",
    "triager",
    "target-steward",
    "scribe",
)  # the fix checker has no members to draft
USAGE, FAILED, NO_LIST_SKILLS = 5, 1, 3


class Exit(Exception):
    def __init__(self, code, message=None):
        super().__init__(message)
        self.code, self.message = code, message


def bad_call():
    raise Exit(USAGE, __doc__.strip())


def find_skills_dir():
    """commodore and agent-teammates: siblings when installed, under skills/engineering in this repo's checkout."""
    root = os.path.dirname(os.path.dirname(HERE))
    for sk in (root, os.path.join(os.path.dirname(root), "skills", "engineering")):
        if os.path.isfile(os.path.join(sk, "commodore", "scripts", "crew.py")):
            return sk
    raise Exit(USAGE, f"can't find commodore's crew.py next to {os.path.dirname(HERE)}")


def target_dir(target, repo):
    if target == "user":
        return os.path.join(
            os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "commodore", "crew"
        )
    if target == "repo":
        if not repo:
            raise Exit(USAGE, "the repo target needs a git repo: run this from the repo")
        return os.path.join(repo, ".commodore", "crew")
    return bad_call()


def read_text(path):
    with open(path, "rb") as f:
        # a kept \r breaks the frontmatter match, and Windows prints it as \r\r\n
        return f.read().decode("utf-8", "replace").replace("\r\n", "\n")


def env_value(run, key):
    match = re.search(rf"^{key}='(.*?)'\r?$", read_text(os.path.join(run, "team.env")), re.M)
    return match.group(1) if match else ""


def load_run(arg):
    if not (arg and os.path.isfile(os.path.join(arg, "team.env")) and os.path.isdir(os.path.join(arg, "draft"))):
        raise Exit(USAGE, f"{arg} isn't a run dir from crew-draft.py init")
    run = os.path.realpath(arg)
    harness = env_value(run, "HARNESS")
    if not re.fullmatch(r"[a-z0-9-]+", harness):
        raise Exit(USAGE, f"{arg}/team.env names no valid harness")
    return run, harness, env_value(run, "REPO"), env_value(run, "TARGET")


def draft_names(run):
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(run, "draft", "*.md")))


def git_exe():
    """git from an absolute PATH entry: a bare name or shutil.which searches the current folder on Windows."""
    suffixes = os.environ.get("PATHEXT", "").lower().split(";") if sys.platform == "win32" else [""]
    for folder in os.environ.get("PATH", os.defpath).split(os.pathsep):
        for suffix in suffixes:
            path = os.path.join(folder, "git" + suffix)
            if os.path.isabs(folder) and os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def git_top():
    git = git_exe()
    if not git:
        return ""
    try:
        done = subprocess.run([git, "rev-parse", "--show-toplevel"], capture_output=True, encoding="utf-8", check=False)
    except OSError:
        return ""
    return os.path.normpath(done.stdout.rstrip("\n")) if done.returncode == 0 else ""


def init(args, sk):
    if not 1 <= len(args) <= 2:  # noqa: PLR2004
        bad_call()
    repo = git_top()
    d = target_dir(args[0], repo)
    harness = (args[1] if len(args) == 2 else "") or detect_harness(sk)  # noqa: PLR2004
    if not re.fullmatch(r"[a-z0-9-]+", harness):
        said = harness.replace("\n", ", ")
        raise Exit(
            USAGE,
            f"can't tell the harness (detect-harness.py said '{said}'): "
            f"name it, e.g. crew-draft.py init {args[0]} claude",
        )
    if "'" in repo or "\n" in repo:
        raise Exit(USAGE, f"the repo path has a quote or a line break in it: {repo}")
    try:
        run = tempfile.mkdtemp(prefix="setup-commodore.")
        with open(os.path.join(run, "team.env"), "w", newline="\n") as f:
            f.write(f"HARNESS='{harness}'\nREPO='{repo}'\nTARGET='{args[0]}'\n")
        os.mkdir(os.path.join(run, "draft"))
    except OSError as e:
        raise Exit(FAILED, str(e)) from None
    for role in ROLES:
        f = os.path.join(d, f"{role}.md")
        if os.path.islink(f):
            print(f"WARN  {f} is a symlink; not copied", file=sys.stderr)
        elif os.path.isfile(f):
            if not os.path.realpath(f).startswith(os.path.realpath(d) + os.sep):
                print(f"WARN  {f} resolves outside {d}; not copied", file=sys.stderr)
            else:
                shutil.copy(f, os.path.join(run, "draft", f"{role}.md"))
    print(run)
    print(f"FROM {d}" if os.path.isdir(d) else f"NEW {d}")
    roles_json = os.path.join(os.path.dirname(d), "roles.json")
    if os.path.isfile(roles_json):
        print(f"ROLESJSON {roles_json}")
    print(f"ROLES {os.path.join(sk, 'commodore', 'references', 'roles.md')}")
    return 0


def detect_harness(sk):
    done = subprocess.run(
        [sys.executable, os.path.join(sk, "agent-teammates", "scripts", "detect-harness.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.rstrip("\n")


def description(path):
    """The first top-level `description:`, within the frontmatter when there is one; a >/| block joins its lines."""
    fence = re.compile(r"---[ \t]*")
    desc, frontmatter, block = "", False, False
    for number, line in enumerate(read_text(path).split("\n")):
        if number == 0 and fence.fullmatch(line):
            frontmatter = True
        elif frontmatter and fence.fullmatch(line):
            break
        elif block:
            if line[:1] not in (" ", "\t"):
                break
            desc += ("" if desc == "" else " ") + line.lstrip(" \t")
        elif line.startswith("description:"):
            value = re.sub(r"^description:[ \t]*", "", line)
            if value == "" or re.fullmatch(r"[>|][-+]?", value):
                block = True
                continue
            desc = value
            break
    if len(desc) >= 2 and desc[0] == desc[-1] and desc[0] in "\"'":  # noqa: PLR2004
        desc = desc[1:-1]
    return desc


def skills(args, sk):
    if len(args) != 1:
        bad_call()
    run, harness, _, _ = load_run(args[0])
    driver = os.path.join(sk, "agent-teammates", "scripts", "drivers", harness, "list-skills.py")
    if not os.path.isfile(driver):
        raise Exit(NO_LIST_SKILLS, f"harness {harness} has no list-skills: ask the engineer which skills to use")
    # a driver prints in the locale's encoding unless told otherwise
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, driver, run], env=env, stdout=subprocess.PIPE, encoding="utf-8", check=False)
    if done.returncode:
        raise Exit(FAILED, f"list-skills failed on {harness}")
    for line in done.stdout.rstrip("\n").split("\n"):
        parts = re.split(r"\t+", line.strip("\t"), maxsplit=1)
        name, path = parts[0], parts[1].rstrip("\t") if len(parts) > 1 else ""
        if not name:
            continue
        desc = description(path) if path != "-" and os.path.isfile(path) else "-"
        print(f"{name}\t{path}\t{desc or '-'}")
    return 0


def run_crew(sk, *args, **kw):
    drop = ("ADMIRAL_SHIP", "ADMIRAL_CREW_DIR", "ADMIRAL_RUN_CREW")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    return subprocess.run(
        [sys.executable, os.path.join(sk, "commodore", "scripts", "crew.py"), *args], env=env, check=False, **kw
    )


def outranking(sk, repo):
    """Resolved members of the repo crew as (role, name), or none when resolve fails."""
    layer = "repo=" + os.path.join(repo, ".commodore", "crew")
    done = run_crew(sk, "resolve", "--layer", layer, stdout=subprocess.PIPE, encoding="utf-8")
    try:
        members = json.loads(done.stdout)["members"]
        return [(m.get("role"), m["name"]) for m in members if isinstance(m.get("name"), str)]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []


def link_crew(run):
    """<run>/crew is a link to the draft; where links can't be made (Windows without the right), a fresh copy."""
    crew, draft = os.path.join(run, "crew"), os.path.join(run, "draft")
    if os.path.islink(crew) and not os.path.exists(crew):
        os.unlink(crew)
    if os.path.islink(crew):
        return
    if not os.path.lexists(crew):
        try:
            os.symlink("draft", crew)
            return
        except OSError:
            pass
    shutil.rmtree(crew, ignore_errors=True)
    shutil.copytree(draft, crew)


def check(args, sk):
    if len(args) != 1:
        bad_call()
    run, _, repo, target = load_run(args[0])
    target_dir(target, repo)
    # The draft is the run layer, so each role it holds is pinned and the rest are cast as in this repo today.
    link_crew(run)
    # The Admiral variables would swap in the fleet and run layers, so the check runs without them.
    err_path = os.path.join(run, "check.err")
    with open(err_path, "w") as err:
        done = run_crew(sk, "cast", "--run", run, stdout=subprocess.PIPE, stderr=err, encoding="utf-8")
    errors = read_text(err_path)
    if done.returncode:
        sys.stderr.write(errors)
        raise Exit(done.returncode)
    print(done.stdout.rstrip("\n"))
    drafted = [name[:-3] for name in draft_names(run)]
    n = 0
    for w in errors.split("\n"):
        if w.startswith("WARN"):
            print(w, file=sys.stderr)
            if not w.startswith("WARN  security-reviewer has no role skill"):
                n += 1
    ranked = outranking(sk, repo) if drafted else []
    for r in drafted:
        shadow = os.path.join(repo, ".commodore", "crew", f"{r}.md")
        if target == "user" and os.path.isfile(shadow):
            print(f"SHADOWED {r}: {shadow} has the same name, so this member does nothing in this repo")
        for role, name in ranked:
            if role == r and name != r:
                print(f"OUTRANKED {r}: {name}")
    for r in ROLES:
        if r in drafted:
            continue
        decides = (
            "each engineer's user-global crew decides, else the built-in"
            if target == "repo"
            else "the repo's crew decides, else the built-in"
        )
        print(f"UNSET {r}: {decides}")
    print(f"NOT CLEAN: {n} warnings" if n else "CLEAN")
    return 0


def save(args, _sk):
    if len(args) != 1:
        bad_call()
    run, _, repo, target = load_run(args[0])
    d = target_dir(target, repo)
    # Refuse before any write: a symlink in the target path or at a member file would send the write elsewhere.
    for p in (os.path.dirname(d), d):
        if os.path.islink(p):
            raise Exit(FAILED, f"{p} is a symlink; nothing saved")
    names = draft_names(run)
    for name in [f"{r}.md" for r in ROLES] + names:
        if os.path.islink(os.path.join(d, name)):
            raise Exit(FAILED, f"{os.path.join(d, name)} is a symlink; nothing saved")
    try:
        os.makedirs(d, exist_ok=True)
        for name in names:
            fd, tmp = tempfile.mkstemp(prefix=".crew-draft.", dir=d)
            os.close(fd)
            try:
                shutil.copyfile(os.path.join(run, "draft", name), tmp)
                os.chmod(tmp, 0o644)
                os.replace(tmp, os.path.join(d, name))
            except OSError:
                if os.path.lexists(tmp):
                    os.unlink(tmp)
                raise
            print(f"SAVED {os.path.join(d, name)}")
        for r in ROLES:
            member = os.path.join(d, f"{r}.md")
            if os.path.isfile(member) and f"{r}.md" not in names:
                os.unlink(member)
                print(f"REMOVED {member}")
    except OSError as e:
        raise Exit(FAILED, str(e)) from None
    return 0


VERBS = {"init": init, "skills": skills, "check": check, "save": save}


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if not argv or argv[0] not in VERBS:
            bad_call()
        return VERBS[argv[0]](argv[1:], find_skills_dir())
    except Exit as stop:
        if stop.message:
            print(stop.message, file=sys.stderr)
        return stop.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
