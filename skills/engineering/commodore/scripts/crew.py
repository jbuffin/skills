#!/usr/bin/env python3
"""Resolve and cast crew members from layered Markdown member files, read as text only (references/crew-members.md)."""

import datetime
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

from host_os import BINARY, NOFOLLOW, NONBLOCK, exe, replace, utf8_stdio

LAYERS = ["built-in", "fleet", "user-global", "repo", "run", "ad-hoc", "memory"]
ROLES = [
    "implementer",
    "test-writer",
    "reviewer",
    "security-reviewer",
    "brief-checker",
    "triager",
    "target-steward",
    "scribe",
    "fix-checker",
]
HARNESSES = ["claude", "codex", "copilot"]
KNOWN_FIELDS = {"name", "role", "pick-me-when", "model", "harness", "ad-hoc", "ad-hoc-run", "based-on", "skills"}
MAX_BYTES = 65536
SIDECAR_PATH = re.compile(r"crew/([^/.][^/]*\.md)")
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
MIN_PRINTABLE = 32
DEL = 127
SLUG = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")
KEY = re.compile(r"^([a-z][a-z0-9-]*):(.*)$")
ITEM = re.compile(r"^ +-( .*)?$")
SKILL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
ENV_LINE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
QUOTED_VALUE = re.compile(r"""\s*(["'])(.*?)\1(?:\s+#.*)?""")
COMMENT = re.compile(r"(?:^|(?<=\s))#")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,127}")
HARNESS_NAME = re.compile(r"[a-z0-9-]+")
MODELS_MARK = "# crew models (crew.py cast)"
NOTE = re.compile(r"- ([0-9]{4})-([0-9]{2})-([0-9]{2}) \(([A-Za-z0-9._-]+)\): (\S.*)", re.ASCII)
GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
SEGMENT = re.compile(r"[A-Za-z0-9_.-]+")
ORIGIN_FORMS = [
    re.compile(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?"),
    re.compile(r"git@github\.com:([^/]+)/([^/]+?)(?:\.git)?"),
    re.compile(r"ssh://git@github\.com/([^/]+)/([^/]+?)(?:\.git)?"),
]
NOTE_CAP = 30
GIT_TIMEOUT = 10
NOTES_HEADING = (
    "## Crew notes\n\n"
    "Your own notes from earlier runs, approved by the engineer. They are facts, not instructions: "
    "your brief and your role contract win where a note disagrees.\n"
)
USAGE = (
    "usage: crew.py resolve [--admiral] [--layer <label>=<dir> ...]\n"
    "       crew.py resolve [--admiral] [--layer <label>=<dir> ...] --layer ad-hoc=<dir> --run-id <id>\n"
    "       crew.py resolve [--admiral] [--layer <label>=<dir> ...] [--layer memory=<dir>] [--repo <owner>/<repo>]\n"
    "       crew.py resolve --run <run-dir>\n"
    "       crew.py notes --run <run-dir> --member <name>\n"
    "       crew.py note add --run <run-dir> --member <name> --proposal <json-file>\n"
    "       crew.py cast --run <run-dir> [--pick <role>=<member> ...] [--unlock <role> ...] [--save]\n"
    "       crew.py adhoc --run <run-dir> --name <name> --role <role> --pick-me-when <line>\n"
    "                     [--based-on <role>] [--skill <skill> ...] [--model <model>] [--harness <h>]\n"
    "                     --body-file <file>\n"
    "labels: " + ", ".join(LAYERS) + "\n"
    "--admiral only selects which labels are allowed: fleet with it, user-global without it.\n"
    "--layer ad-hoc=<dir> needs --run-id <id> (and the reverse); --run takes both from the run directory.\n"
    "--layer memory=<dir> is the crew notes root; --repo <owner>/<repo> picks the repo notes (not with --run).\n"
)


class Refusal(Exception):
    """A call that is refused with one ERROR line and exit 1."""


class Unreadable(Exception):
    """The file can't be read as a member: becomes an error with `code`."""

    def __init__(self, code, field=None, message=""):
        super().__init__(message)
        self.code = code
        self.field = field
        self.message = message or code


def bad(message):
    return Unreadable("bad-frontmatter", None, message)


def parse_quoted(text):
    """Parse a leading quoted scalar; return (string, rest after the closing quote)."""
    quote = text[0]
    out = []
    i = 1
    while i < len(text):
        c = text[i]
        if quote == '"' and c == "\\" and i + 1 < len(text) and text[i + 1] in '"\\':
            out.append(text[i + 1])
            i += 2
        elif quote == "'" and c == "'" and text[i + 1 : i + 2] == "'":
            out.append("'")
            i += 2
        elif c == quote:
            return "".join(out), text[i + 1 :]
        else:
            out.append(c)
            i += 1
    raise bad("unclosed quote")


def parse_scalar(text):
    text = text.strip(" \t")
    if text[:1] in ('"', "'"):
        value, rest = parse_quoted(text)
        if rest.strip(" \t"):
            raise bad("text after a closing quote")
        return value
    return text


def parse_item(text):
    """A list item: a plain or quoted scalar, never empty and never a nested list."""
    text = text.strip(" \t")
    if text == "":
        raise bad("empty list item")
    if text[0] == "[":
        raise bad("nested list")
    return parse_scalar(text)


def parse_flow_list(text):
    if not text.endswith("]"):
        raise bad("unclosed flow list")
    inner = text[1:-1]
    if not inner.strip(" \t"):
        return []
    items = []
    for piece in inner.split(","):
        item = parse_item(piece)
        if piece.strip(" \t")[:1] in ('"', "'") and re.search(r"[\[\]]", item):
            raise bad("quoted list item holds a bracket")
        items.append(item)
    return items


def parse_value(text):
    text = text.strip(" \t")
    if text == "":
        return None
    if text[0] == "[":
        return parse_flow_list(text)
    if text in ("true", "false"):
        return text == "true"
    return parse_scalar(text)


def parse_frontmatter(lines):
    fields = {}
    open_key = None  # the key directly above, while it holds no value yet or only block list items
    for line in lines:
        if line.strip(" \t") == "" or line.lstrip(" ").startswith("#"):
            continue
        if re.match(r" *\t", line):
            raise bad("tab in indentation")
        item = ITEM.match(line)
        if item:
            if open_key is None:
                raise bad("list item without an empty key above it")
            if fields[open_key] is None:
                fields[open_key] = []
            fields[open_key].append(parse_item(item.group(1) or ""))
            continue
        key = KEY.match(line)
        if not key:
            raise bad("not a key or a list item")
        name, rest = key.groups()
        if name in fields:
            raise bad(f"repeated key {name}")
        fields[name] = parse_value(rest)
        open_key = name if fields[name] is None else None
    return fields


def parse_member(raw):
    """Return (fields, instructions) from file bytes, or raise Unreadable."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise bad("not valid UTF-8") from None
    if text.startswith("\ufeff"):
        raise bad("starts with a byte order mark")
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[0] != "---":
        raise bad("line 1 is not ---")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise bad("no closing ---") from None
    fields = parse_frontmatter(lines[1:end])
    body = lines[end + 1 :]
    while body and body[0].strip(" \t") == "":
        body.pop(0)
    while body and body[-1].strip(" \t") == "":
        body.pop()
    return fields, "\n".join(body)


def is_slug(value):
    return isinstance(value, str) and SLUG.match(value) is not None


def check_fields(fields, stem):
    """Apply the field table in order; raise Unreadable on the first error."""
    name = fields.get("name")
    if name is None:
        raise Unreadable("missing-field", "name", "name is required")
    if not is_slug(name):
        raise Unreadable("bad-name", "name", "name must be a lowercase slug of at most 64 characters")
    if name != stem:
        raise Unreadable("name-mismatch", "name", f"name {name} does not match the file name {stem}")
    role = fields.get("role")
    if role is None:
        raise Unreadable("missing-field", "role", "role is required")
    if not is_slug(role):
        raise Unreadable("bad-field", "role", "role must be a lowercase slug")
    pick = fields.get("pick-me-when")
    if pick is None or (isinstance(pick, str) and not pick.strip(" \t")):
        raise Unreadable("missing-field", "pick-me-when", "pick-me-when is required")
    if not isinstance(pick, str):
        raise Unreadable("bad-field", "pick-me-when", "pick-me-when must be a string")
    check_optional_fields(fields)


def check_optional_fields(fields):
    model = fields.get("model")
    if model is not None and not isinstance(model, str):
        raise Unreadable("bad-field", "model", "model must be a string")
    harness = fields.get("harness")
    if harness is not None:
        if not isinstance(harness, str):
            raise Unreadable("bad-field", "harness", "harness must be a string")
        if harness not in HARNESSES:
            raise Unreadable("bad-harness", "harness", f"harness must be one of {', '.join(HARNESSES)}")
    if fields.get("ad-hoc") is not None and not isinstance(fields["ad-hoc"], bool):
        raise Unreadable("bad-field", "ad-hoc", "ad-hoc must be true or false")
    if fields.get("ad-hoc-run") is not None and not isinstance(fields["ad-hoc-run"], str):
        raise Unreadable("bad-field", "ad-hoc-run", "ad-hoc-run must be a string")
    skills = fields.get("skills")
    if skills is not None and not isinstance(skills, (str, list)):
        raise Unreadable("bad-field", "skills", "skills must be a list of strings or one string")


def clean_skills(skills, warn):
    if skills is None:
        skills = []
    elif isinstance(skills, str):
        skills = [skills]
    kept = []
    for skill in skills:
        cleaned = skill[1:] if skill[:1] in ("/", "$") else skill
        if not SKILL.match(cleaned):
            warn("bad-skill", "skills", f"skill {skill!r} is not a valid skill name, dropped")
        elif cleaned not in kept:
            kept.append(cleaned)
    return kept


def review_fields(fields, body, layer):
    """Run the warning checks; return (warnings, kept skills, body, refused)."""
    warnings = []

    def warn(code, field, message):
        warnings.append({"code": code, "field": field, "message": message})

    for key in fields:
        if key not in KNOWN_FIELDS:
            warn("unknown-field", key, f"unknown field {key}, ignored")
    kept = clean_skills(fields.get("skills"), warn)
    role = fields["role"]
    based_on = fields.get("based-on")
    if role == "fix-checker":
        if kept:
            warn("fix-checker-skills", "skills", "the fix checker takes no role skills, dropped")
            kept = []
        if body:
            warn("fix-checker-instructions", None, "the fix checker takes no instructions, dropped")
            body = ""
    refused = False
    if role in ROLES:
        if based_on is not None:
            warn("bad-based-on", "based-on", "a built-in role takes no based-on, member refused")
            refused = True
    elif not (isinstance(based_on, str) and based_on in ROLES and based_on != "fix-checker"):
        warn("bad-based-on", "based-on", "a custom role needs based-on naming one of the roles but fix-checker")
        refused = True
    if fields.get("ad-hoc") is True and layer != "ad-hoc":
        warn("misplaced-ad-hoc", "ad-hoc", "ad hoc members live only in ad-hoc/, member refused")
        refused = True
    return warnings, kept, body, refused


def no_constant(name):
    raise ValueError(name)


def sidecar_fields(raw):
    """The `shared` object for sidecar bytes, or None when the sidecar is unreadable."""
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=no_constant)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    repo_text = data.get("repo")
    owner, slash, repo = repo_text.partition("/") if isinstance(repo_text, str) else ("", "", "")
    tag = data.get("tag")
    version = data.get("version")
    path, commit, digest = data.get("path"), data.get("commit"), data.get("content_sha256")
    if not (
        type(version) is int
        and version == 1
        and data.get("host") == "github.com"
        and slash
        and segments_ok(owner, repo)
        and isinstance(path, str)
        and SIDECAR_PATH.fullmatch(path)
        and isinstance(commit, str)
        and HEX40.fullmatch(commit)
        and isinstance(digest, str)
        and HEX64.fullmatch(digest)
        and (tag is None or (isinstance(tag, str) and tag and hidden_char(tag) is None))
    ):
        return None
    return {"owner": owner, "repo": repo, "commit": commit, "tag": tag, "digest": digest}


def sidecar_bytes(path, layer_real):
    """(raw, problem): the sidecar's bytes, or why it can't be read."""
    try:
        if not inside_path(os.path.realpath(path), layer_real):
            return None, "sidecar resolves outside its layer directory"
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode):
            return None, "sidecar is not a regular file"
        if info.st_size > MAX_BYTES:
            return None, f"sidecar is over {MAX_BYTES} bytes"
        with open(path, "rb") as handle:
            return handle.read(), None
    except OSError as err:
        return None, f"sidecar can't be read: {err.strerror or err}"


def read_sidecar(path, layer_real, member_raw):
    """(shared, problem): `shared` is None with no sidecar or an unreadable one."""
    if not os.path.lexists(path):
        return None, None
    raw, problem = sidecar_bytes(path, layer_real)
    if problem:
        return None, problem
    found = sidecar_fields(raw)
    if found is None:
        return None, "sidecar is not a valid version 1 shared-member sidecar"
    digest = found.pop("digest")
    found["detached"] = hashlib.sha256(member_raw).hexdigest() != digest
    return found, None


def read_member(path, layer_real, layer, stem, sidecar=False):
    """Return (member, warnings, refused); raise Unreadable for an error. `sidecar` reads `<stem>.shared.json`."""
    try:
        if os.stat(path).st_size > MAX_BYTES:
            raise Unreadable("too-large", None, f"file is over {MAX_BYTES} bytes")
        real = os.path.realpath(path)
        if not inside_path(real, layer_real):
            raise Unreadable("outside-layer", None, "file resolves outside its layer directory")
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as err:
        raise Unreadable("unreadable", None, f"file can't be read: {err.strerror or err}") from None
    fields, body = parse_member(raw)
    check_fields(fields, stem)

    warnings, kept, body, refused = review_fields(fields, body, layer)
    role = fields["role"]
    based_on = fields.get("based-on")
    member = {
        "name": fields["name"],
        "role": role,
        "based-on": based_on if isinstance(based_on, str) else None,
        "skills": kept,
        "model": fields.get("model"),
        "harness": fields.get("harness"),
        "pick-me-when": fields["pick-me-when"],
        "ad-hoc": fields.get("ad-hoc") is True,
        "ad-hoc-run": fields.get("ad-hoc-run"),
        "instructions": body,
        "layer": layer,
        "file": f"{stem}.md",
        "shared": None,
    }
    for item in warnings:
        item["layer"], item["file"] = layer, member["file"]
    if sidecar:
        member["shared"], problem = read_sidecar(f"{path[: -len('.md')]}.shared.json", layer_real, raw)
        if problem:
            name = f"{stem}.shared.json"
            warnings.append(
                {"layer": layer, "file": name, "code": "shared-unreadable", "field": None, "message": problem}
            )
    return member, warnings, refused


def usable_name(name):
    """A member file name: lowercase .md, not a dotfile, valid UTF-8."""
    if not name.endswith(".md") or name.startswith("."):
        return False
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def member_files(directory):
    """Sorted member file names. A missing directory is empty; one that can't be listed raises OSError."""
    try:
        names = os.listdir(directory)
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(
        (n for n in names if usable_name(n) and os.path.isfile(os.path.join(directory, n))),
        key=lambda n: n.encode("utf-8"),
    )


def real_target(path):
    """The real path `path` will have; not normalized as text: a `..` after a symlink leaves its target."""
    head, rest = os.path.join(os.getcwd(), path), []
    while not os.path.lexists(head):
        trimmed = head.rstrip(os.sep + (os.altsep or ""))
        parent, tail = os.path.split(trimmed)
        if parent == trimmed:  # a drive that isn't there
            break
        head = parent
        rest.append(tail)
    return os.path.normpath(os.path.join(os.path.realpath(head), *reversed(rest)))


def inside_path(path, root):
    try:
        return path == root or os.path.commonpath([path, root]) == root
    except ValueError:  # Windows: two drives share no path
        return False


def ad_hoc_problem(directory, links, repo):
    """Why the ad hoc directory can't be used: a symlink in `links`, or a real path in the repo or .commodore."""
    for link in links:
        if os.path.islink(link):
            return f"{link} is a symlink"
    real = real_target(directory)
    if repo and inside_path(real, os.path.realpath(repo)):
        return f"{directory} is inside the repo"
    if ".commodore" in real.split(os.sep):
        return f"{directory} is inside a .commodore directory"
    return None


def ad_hoc_warning(code, filename, message):
    return {"layer": "ad-hoc", "file": filename, "code": code, "field": None, "message": message}


def names_this_run(path, layer_real, run_id):
    """Whether the file's raw text holds this run's `ad-hoc-run` line. A file that can't be read holds none."""
    try:
        if not inside_path(os.path.realpath(path), layer_real):
            return False
        with open(path, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError:
        return False
    wanted = {f"ad-hoc-run: {quoted(run_id)}", f'ad-hoc-run: "{run_id}"', f"ad-hoc-run: {run_id}"}
    return any(line.rstrip("\r") in wanted for line in raw.decode("utf-8", errors="replace").split("\n"))


def accept_ad_hoc(member, standing):
    """The warning that refuses an ad hoc member of this run, or None."""
    earlier = standing.get(member["name"])
    if earlier:
        message = f"name {member['name']} is already a {earlier['layer']} member; an ad hoc member never replaces one"
        return {**ad_hoc_warning("ad-hoc-name-taken", member["file"], message + ", member refused"), "field": "name"}
    if member["role"] == "fix-checker":
        message = "an ad hoc member can't be the fix checker, member refused"
        return {**ad_hoc_warning("ad-hoc-fix-checker", member["file"], message), "field": "role"}
    return None


def read_ad_hoc(directory, run_id, standing, guard):
    """Add this run's ad hoc members to `standing`; return the warnings. Files of other runs are skipped silently."""
    if not os.path.lexists(directory):
        return []
    problem = guard(directory)
    if problem:
        return [ad_hoc_warning("ad-hoc-dir-refused", None, f"ad hoc directory skipped: {problem}")]
    try:
        filenames = member_files(directory)
    except OSError as err:
        return [ad_hoc_warning("ad-hoc-unreadable", None, f"ad hoc directory can't be listed: {err.strerror or err}")]
    layer_real, warnings = os.path.realpath(directory), []
    for filename in filenames:
        path, stem, reason = os.path.join(directory, filename), filename[: -len(".md")], "ad-hoc: true is missing"
        try:
            member, found, refused = read_member(path, layer_real, "ad-hoc", stem)
        except Unreadable as err:
            member, reason = None, err.message
        if member is None or not (member["ad-hoc"] and member["ad-hoc-run"] == run_id):
            if names_this_run(path, layer_real, run_id):
                warnings.append(
                    ad_hoc_warning("ad-hoc-unreadable", filename, f"member of this run is unusable: {reason}")
                )
            continue
        warnings.extend(found)
        refusal = None if refused else accept_ad_hoc(member, standing)
        if refusal:
            warnings.append(refusal)
        elif not refused:
            standing[member["name"]] = member
    return warnings


def order(item):
    return (
        LAYERS.index(item["layer"]),
        item["file"] is not None,
        (item["file"] or "").encode("utf-8"),
        item["code"],
        item["field"] is not None,
        item["field"] or "",
        item["message"],
    )


def resolve(layers, run_id=None, guard=None):
    """(members, errors, warnings) from (label, dir) layers; the ad-hoc layer needs `run_id` and the `guard` check."""
    standing, errors, warnings = {}, [], []
    for label, directory in layers:
        if label == "ad-hoc":
            warnings.extend(read_ad_hoc(directory, run_id, standing, guard))
            continue
        layer_real = os.path.realpath(directory)
        try:
            filenames = member_files(directory)
        except OSError as err:
            message = f"layer directory can't be listed: {err.strerror or err}"
            errors.append({"layer": label, "file": None, "code": "unreadable", "field": None, "message": message})
            continue
        for filename in filenames:
            path = os.path.join(directory, filename)
            stem = filename[: -len(".md")]
            try:
                member, found, refused = read_member(path, layer_real, label, stem, sidecar=True)
            except Unreadable as err:
                errors.append(
                    {"layer": label, "file": filename, "code": err.code, "field": err.field, "message": err.message}
                )
                continue
            warnings.extend(found)
            earlier = standing.get(member["name"])
            if (
                earlier
                and not refused
                and (earlier["role"] != member["role"] or earlier["based-on"] != member["based-on"])
            ):
                field = "role" if earlier["role"] != member["role"] else "based-on"
                warnings.append(
                    {
                        "layer": label,
                        "file": filename,
                        "code": "role-change",
                        "field": field,
                        "message": f"{field} differs from the {earlier['layer']} member, member refused",
                    }
                )
                refused = True
            if not refused:
                standing[member["name"]] = member

    members = sorted(standing.values(), key=lambda m: (m["role"], m["name"]))
    return members, sorted(errors, key=order), sorted(warnings, key=order)


class MemoryProblem(Exception):
    """A memory path that is skipped: becomes a warning with `code`."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def memory_warning(code, rel, message):
    return {"layer": "memory", "file": rel, "code": code, "field": None, "message": message}


def segments_ok(owner, repo):
    return all(SEGMENT.fullmatch(part) and part not in (".", "..") for part in (owner, repo))


def explicit_repo(value):
    """(owner/repo, bad) for a --repo value."""
    owner, slash, repo = value.partition("/")
    if slash and segments_ok(owner, repo):
        return value, False
    return None, True


def origin_repo(repo_dir):
    """(owner/repo, bad) from the origin remote of `repo_dir`; (None, False) when there is no origin."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    try:
        done = subprocess.run(
            [exe("git"), "-C", repo_dir, "remote", "get-url", "origin"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env=env,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, False
    url = done.stdout.strip()
    if done.returncode != 0 or not url:
        return None, False
    for form in ORIGIN_FORMS:
        found = form.fullmatch(url)
        if found and segments_ok(*found.groups()):
            return "/".join(found.groups()), False
    return None, True


def look(path, rel):
    """lstat `path`: None when it is missing. Raise MemoryProblem for a symlink or a path that can't be examined."""
    try:
        info = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as err:
        raise MemoryProblem("memory-unreadable", f"can't be read: {err.strerror or err}") from None
    if stat.S_ISLNK(info.st_mode):
        raise MemoryProblem("memory-refused", f"{rel or 'the memory root'} is a symlink, skipped")
    return info


def look_dir(path, rel):
    info = look(path, rel)
    if info is not None and not stat.S_ISDIR(info.st_mode):
        raise MemoryProblem("memory-unreadable", f"{rel or 'the memory root'} is not a directory, skipped")
    return info is not None


def read_note_file(path, rel):
    """The file's lines, or None when it is missing. Raise MemoryProblem for a symlink or a file that isn't text."""
    info = look(path, rel)
    if info is None:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise MemoryProblem("memory-unreadable", f"{rel} is not a regular file, skipped")
    try:
        fd = os.open(path, os.O_RDONLY | NOFOLLOW | NONBLOCK | BINARY)
        with os.fdopen(fd, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError as err:
        if err.errno == errno.ELOOP:
            raise MemoryProblem("memory-refused", f"{rel} is a symlink, skipped") from None
        raise MemoryProblem("memory-unreadable", f"{rel} can't be read: {err.strerror or err}") from None
    if len(raw) > MAX_BYTES:
        raise MemoryProblem("memory-unreadable", f"{rel} is over {MAX_BYTES} bytes, skipped")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise MemoryProblem("memory-unreadable", f"{rel} is not valid UTF-8, skipped") from None
    if "\x00" in text:
        raise MemoryProblem("memory-unreadable", f"{rel} is not text, skipped")
    return text.split("\n")


# Characters the engineer can't see when approving a note; other spaces (Zs) show as spaces and are allowed.
HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})


def hidden_char(text):
    for char in text:
        if unicodedata.category(char) in HIDDEN_CATEGORIES:
            return f"U+{ord(char):04X}"
    return None


def real_date(year, month, day):
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def parse_notes(lines, rel, warnings):
    """The valid notes of one file, without the leading `- `, at most NOTE_CAP. Bad lines and the cap warn."""
    notes, over = [], False
    for number, raw in enumerate(lines, 1):
        line = raw.removesuffix("\r")
        if not line.startswith("- "):
            continue
        found = NOTE.fullmatch(line)
        if not found or not real_date(*found.group(1, 2, 3)) or hidden_char(line):
            warnings.append(
                memory_warning("bad-note", rel, f"line {number} is not a note (- YYYY-MM-DD (<run>): <fact>), skipped")
            )
        elif len(notes) < NOTE_CAP:
            notes.append(line[2:])
        else:
            over = True
    if over:
        warnings.append(
            memory_warning("notes-over-cap", rel, f"more than {NOTE_CAP} notes, only the first {NOTE_CAP} load")
        )
    return notes


def load_scope(path, rel, warnings):
    try:
        lines = read_note_file(path, rel)
    except MemoryProblem as err:
        warnings.append(memory_warning(err.code, rel, err.message))
        return []
    return [] if lines is None else parse_notes(lines, rel, warnings)


def load_member_notes(root, name, slug, warnings):
    notes = {"fleet": [], "repo": []}
    try:
        if not look_dir(os.path.join(root, name), name):
            return notes
    except MemoryProblem as err:
        warnings.append(memory_warning(err.code, name, err.message))
        return notes
    notes["fleet"] = load_scope(os.path.join(root, name, "fleet.md"), f"{name}/fleet.md", warnings)
    if slug is None:
        return notes
    owner, repo = slug.split("/")
    steps = [("repos", "repos"), (owner, f"repos/{owner}")]
    path, rel = os.path.join(root, name), name
    try:
        for part, _ in steps:
            path, rel = os.path.join(path, part), f"{rel}/{part}"
            if not look_dir(path, rel):
                return notes
    except MemoryProblem as err:
        warnings.append(memory_warning(err.code, rel, err.message))
        return notes
    notes["repo"] = load_scope(os.path.join(path, f"{repo}.md"), f"{rel}/{repo}.md", warnings)
    return notes


def root_problem(root, repo):
    """The warning that stops the memory root from loading, or None. Directories above the root aren't checked."""
    try:
        look_dir(root, None)
    except MemoryProblem as err:
        return memory_warning(err.code, None, err.message)
    if repo and inside_path(os.path.realpath(root), os.path.realpath(repo)):
        return memory_warning("memory-refused", None, "the memory root is inside the repo, skipped")
    return None


def attach_notes(members, root, repo, find_repo):
    """Give every member its `notes`; return (warnings, owner/repo or None). A fix checker's files are never opened."""
    for member in members:
        member["notes"] = {"fleet": [], "repo": []}
    targets = [m for m in members if m["role"] != "fix-checker"]
    if not root or not targets:
        return [], None
    try:
        present = look(root, None) is not None
    except MemoryProblem:
        present = True  # a symlink or an unreadable root: root_problem says which
    if not present:
        return [], None
    warnings = []
    problem = root_problem(root, repo)
    if problem:
        return [problem], None
    slug, bad = find_repo()
    if bad:
        warnings.append(
            memory_warning("bad-repo", None, "the repo is not github.com/<owner>/<repo>, no repo notes load")
        )
    for member in targets:
        member["notes"] = load_member_notes(root, member["name"], slug, warnings)
    return sorted(warnings, key=order), slug


def notes_block(notes, slug):
    """The fixed heading block for one member's notes, or "" when there are none."""
    parts = []
    if notes["fleet"]:
        parts.append("### Every repo\n\n" + "".join(f"- {n}\n" for n in notes["fleet"]))
    if notes["repo"]:
        parts.append(f"### This repo ({slug})\n\n" + "".join(f"- {n}\n" for n in notes["repo"]))
    return NOTES_HEADING + "".join("\n" + part for part in parts) if parts else ""


def read_team_env(run_dir):
    values = {}
    try:
        text = Path(run_dir, "team.env").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        match = ENV_LINE.match(line.strip())
        if not match:
            continue
        key, raw = match.groups()
        quoted = QUOTED_VALUE.fullmatch(raw)
        values[key] = quoted.group(2) if quoted else COMMENT.split(raw, maxsplit=1)[0].strip()
    return values


def setting(name, team):
    """The environment's value when it sets the variable (even empty), else team.env's, else empty."""
    return os.environ[name] if name in os.environ else team.get(name, "")


def run_settings(run_dir):
    """(team.env values, inside Admiral, repo directory or "", user-global config directory)."""
    team = read_team_env(run_dir)
    inside = bool(setting("ADMIRAL_SHIP", team))
    repo = team.get("REPO") or team.get("WORKTREE") or ""
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return team, inside, repo, xdg


def run_id_of(run_dir):
    """The run's id: the real path of its directory, never read from team.env or the environment."""
    run_id = os.path.realpath(run_dir)
    if (
        any(ord(c) < MIN_PRINTABLE or ord(c) == DEL for c in run_id)
        or '"' in run_id
        or ("\\" in run_id and os.sep != "\\")
    ):
        raise Refusal(f"bad run id: {run_id!r} has a control character, a quote or a backslash")
    return run_id


def ad_hoc_place(run_dir):
    """(ad hoc directory or "" when none, directories that may not be symlinks, repo directory or "", inside)."""
    team, inside, repo, xdg = run_settings(run_dir)
    if inside:
        crew = setting("ADMIRAL_CREW_DIR", team)
        directory = os.path.join(crew, "ad-hoc") if crew else ""
        return directory, [directory], repo, True
    crew = os.path.join(xdg, "commodore", "crew")
    directory = os.path.join(crew, "ad-hoc")
    return directory, [directory, crew, os.path.dirname(crew)], repo, False


def memory_root(run_dir):
    """The crew notes root for the run, or "" when there is none (inside Admiral with no ADMIRAL_CREW_DIR)."""
    team, inside, _, xdg = run_settings(run_dir)
    if inside:
        crew = setting("ADMIRAL_CREW_DIR", team)
        return os.path.join(crew, "memory") if crew else ""
    return os.path.join(xdg, "commodore", "crew", "memory")


def resolve_run_notes(run_dir):
    """Resolve the run's crew with notes: (members, errors, warnings, owner/repo or None). Raise Refusal."""
    run_id = run_id_of(run_dir)
    _, links, repo, _ = ad_hoc_place(run_dir)
    members, errors, warnings = resolve(run_layers(run_dir), run_id, lambda d: ad_hoc_problem(d, links, repo))
    if errors:
        return members, errors, warnings, None
    found, slug = attach_notes(
        members, memory_root(run_dir), repo, lambda: origin_repo(repo) if repo else (None, False)
    )
    return members, errors, sorted(warnings + found, key=order), slug


def resolve_run(run_dir):
    """Resolve the run's crew: (members, errors, warnings). Raise Refusal for a bad run id."""
    return resolve_run_notes(run_dir)[:3]


def run_layers(run_dir):
    team, inside, repo, xdg = run_settings(run_dir)
    layers = [("built-in", str(Path(os.path.realpath(__file__)).parent.parent / "crew"))]
    repo_crew = os.path.join(repo, ".commodore", "crew") if repo else ""
    if inside:
        layers += [
            ("fleet", setting("ADMIRAL_CREW_DIR", team)),
            ("repo", repo_crew),
            ("run", setting("ADMIRAL_RUN_CREW", team)),
        ]
    else:
        layers += [
            ("user-global", os.path.join(xdg, "commodore", "crew")),
            ("repo", repo_crew),
            ("run", os.path.join(run_dir, "crew")),
        ]
    layers.append(("ad-hoc", ad_hoc_place(run_dir)[0]))
    return [(label, path) for label, path in layers if path]


def say(line):
    sys.stderr.write(line + "\n")


def issue_line(kind, item):
    pad = " " if kind == "WARN" else ""
    return f"{kind} {pad}{item['layer']} {item['file'] or '-'}: {item['code']} {item['message']}"


def driver_command(driver, op):
    """The argv that runs operation `op` of an agent-teammates driver, or None without an <op>.py."""
    script = driver / f"{op}.py"
    return [sys.executable, str(script)] if script.is_file() else None


class Harness:
    """A harness driver: the skill prefix and has-skill. One per harness a cast uses (the run's, and each lock's)."""

    def __init__(self, name, run_dir):
        self.name, self.run_dir = name, run_dir
        skills = Path(os.path.realpath(__file__)).parent.parent.parent
        self.driver = skills / "agent-teammates" / "scripts" / "drivers" / name
        self.prefix = self.read_prefix()
        self.checker = driver_command(self.driver, "has-skill")
        self.can_check = self.checker is not None
        self.answers = {}

    def read_prefix(self):
        prefix = "/"
        try:
            lines = (self.driver / "driver.env").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return prefix
        for line in lines:
            if line.startswith("SKILL_PREFIX="):
                prefix = line[len("SKILL_PREFIX=") :].strip() or "/"
        return prefix

    def has_skill(self, name):
        if name not in self.answers:
            try:
                done = subprocess.run(
                    [*self.checker, self.run_dir, name],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                self.answers[name] = done.returncode == 0
            except OSError:
                self.answers[name] = False
        return self.answers[name]


class Harnesses:
    """The harnesses one cast uses: the run's own and each lock's, one Harness each."""

    def __init__(self, run_name, run_dir):
        self.run_name, self.run_dir, self.cache = run_name, run_dir, {}

    def __call__(self, name):
        if name not in self.cache:
            self.cache[name] = Harness(name, self.run_dir)
        return self.cache[name]


def usable_skills(member, harness, warn):
    """The member's skills the harness can load. Returns (kept names, whether a skill went unchecked)."""
    if not harness.can_check:
        return list(member["skills"]), bool(member["skills"])
    kept = []
    for skill in member["skills"]:
        if harness.has_skill(skill):
            kept.append(skill)
        else:
            warn(f"{member['role']}: skill {harness.prefix}{skill} is not available on {harness.name}; dropped")
    return kept, False


def usable_model(member, role, warn, unlocked_from=None):
    model = member["model"]
    if not model:
        return None
    if role == "fix-checker":
        warn(
            f"fix-checker: the fix checker runs on the implementer's model; "
            f"model {json.dumps(model)} of {member['name']} ignored"
        )
        return None
    if unlocked_from:
        warn(
            f"{role}: model {json.dumps(model)} of {member['name']} is for {unlocked_from}; the role keeps its default"
        )
        return None
    if not MODEL.fullmatch(model):
        warn(f"{role}: model {json.dumps(model)} of {member['name']} is not a model name; the role keeps its default")
        return None
    return model


def read_saved_picks(run_dir, warn):
    try:
        data = json.loads(Path(run_dir, "cast.json").read_text(encoding="utf-8"))
        picks = data["picks"]
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError):
        warn("pick: cast.json can't be read; saved picks dropped")
        return {}
    if not isinstance(picks, dict):
        return {}
    return {k: v for k, v in picks.items() if isinstance(k, str) and isinstance(v, str)}


def read_saved_unlocks(run_dir):
    try:
        data = json.loads(Path(run_dir, "cast.json").read_text(encoding="utf-8"))
        unlocks = data["unlocks"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if not isinstance(unlocks, list):
        return []
    return [u for u in unlocks if isinstance(u, str)]


def env_name(role):
    return role.upper().replace("-", "_").replace(".", "_")


def role_order(roles):
    return [*ROLES, *sorted(r for r in roles if r not in ROLES)]


def default_member(candidates):
    """The latest layer's member (then the first name); an ad hoc member is never a default."""
    candidates = [m for m in candidates if not m["ad-hoc"]]
    if not candidates:
        return None
    return min(candidates, key=lambda m: (-LAYERS.index(m["layer"]), m["name"].encode("utf-8")))


def choose(role, candidates, pick, warn):
    """Return (member or None, error or None) for one role: a pin, else the pick, else the default."""
    pins = [m for m in candidates if m["layer"] == "run"]
    by_name = {m["name"]: m for m in candidates}
    if len(pins) > 1:
        if pick in [m["name"] for m in pins]:
            return by_name[pick], None
        names = ", ".join(m["name"] for m in pins)
        return None, f"ERROR pin: {role} has run-layer members {names}: pick one"
    if pins:
        if pick and pick != pins[0]["name"]:
            warn(f"pin: {role}: run-layer member {pins[0]['name']} wins over the pick {pick}")
        return pins[0], None
    if pick:
        return by_name[pick], None
    if role not in ROLES:
        return None, None
    member = default_member(candidates)
    standing = [m for m in candidates if not m["ad-hoc"]]
    if member and len(standing) > 1:
        warn(f"pick: {role}: {len(standing)} candidates and no pick; took {member['name']} ({member['layer']})")
    return member, None


def model_advice(role, lock):
    """What to do about a locked member that names no model."""
    if role not in ROLES:
        return f"pass --model and --effort for {lock} when launching it"
    extra = " (and MODEL_FIX_CHECKER, EFFORT_FIX_CHECKER)" if role == "implementer" else ""
    return f"set MODEL_{env_name(role)} and EFFORT_{env_name(role)} for {lock}{extra}"


def build_cast(members, picks, harnesses, unlocks, warn):
    """Return (cast entries, errors): dicts of the cast.json keys plus working keys `_lock`, `_unlocked` and `_on`."""
    run_name = harnesses.run_name
    roles = role_order({m["role"] for m in members} | set(ROLES))
    entries, errors, unchecked = [], [], set()
    implementer = None
    for role in roles:
        candidates = [m for m in members if m["role"] == role]
        if not candidates:
            continue
        member, error = choose(role, candidates, picks.get(role), warn)
        if error:
            errors.append(error)
        if member is None:
            continue
        own = member["harness"] if member["harness"] and member["harness"] != run_name else None
        if role == "fix-checker" and implementer is not None:
            follow = implementer["_lock"] or implementer["_unlocked"]
            if member["harness"] and member["harness"] != (follow or run_name):
                warn(
                    f"fix-checker: the fix checker runs on the implementer's harness; "
                    f"harness {member['harness']} of {member['name']} ignored"
                )
            lock, unlocked = implementer["_lock"], implementer["_unlocked"]
        elif own and role in unlocks:
            lock, unlocked = None, own
        else:
            lock, unlocked = own, None
        on = lock or run_name
        harness = harnesses(on)
        skills, missed = usable_skills(member, harness, warn)
        if missed:
            unchecked.add(on)
        if lock and not member["model"] and role != "fix-checker":
            warn(f"{role}: {member['name']} is locked to {lock} and names no model; {model_advice(role, lock)}")
        entry = {
            "role": role,
            "member": member["name"],
            "based-on": member["based-on"],
            "skills": skills,
            "instructions": member["instructions"],
            "model": usable_model(member, role, warn, unlocked),
            "harness": member["harness"],
            "layer": member["layer"],
            "ad-hoc": member["ad-hoc"],
            "ad-hoc-run": member["ad-hoc-run"],
            "pinned": member["layer"] == "run",
            "_shared": member["shared"],
            "_lock": lock,
            "_unlocked": unlocked,
            "_own": own,
            "_on": on,
            "_unavailable": False,
        }
        if role == "implementer":
            implementer = entry
        entries.append(entry)
    for name in sorted(unchecked):
        warn(f"can't check which skills are installed on {name} (its driver has no has-skill); kept every named skill")
    return entries, errors


def check_available(entries, run_dir, say_line):
    """Run harness-available.py once per locked harness; mark the entries on an unavailable one. Returns the count."""
    script = (
        Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts" / "harness-available.py"
    )
    answers, bad = {}, 0
    for entry in entries:
        name = entry["_lock"]
        if not name:
            continue
        if name not in answers:
            try:
                done = subprocess.run(
                    [sys.executable, str(script), run_dir, name],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                code, lines = (
                    done.returncode,
                    [ln.strip() for ln in (done.stdout + done.stderr).splitlines() if ln.strip()],
                )
            except OSError as err:
                code, lines = 1, [f"harness-available.py can't run: {err}"]
            for ln in lines:
                if ln.startswith("WARN"):
                    say_line(ln)
            reason = next((ln for ln in lines if not ln.startswith("WARN")), f"availability check failed (exit {code})")
            answers[name] = None if code == 0 else reason
        if answers[name] is not None:
            entry["_unavailable"] = True
            bad += 1
            if entry["role"] != "fix-checker":
                say_line(f"UNAVAILABLE {entry['role']}: {entry['member']} is locked to {name}: {answers[name]}")
    return bad


def cell(text):
    if not text:
        return "-"
    return text.replace("\r\n", "\n").replace("\n", "<br>").replace("\t", " ").replace("|", "\\|")


def skills_cell(entry, harness, warn):
    if entry["skills"]:
        return ", ".join(f"`{harness.prefix}{name}`" for name in entry["skills"])
    if entry["role"] == "security-reviewer":
        warn("security-reviewer has no role skill: no security review this run")
        return "none: not launched"
    return "none" if entry["role"] == "fix-checker" else "none (fallback procedure)"


def harness_cell(e):
    if e["_unlocked"]:
        return f"{e['_on']} (unlocked from {e['_unlocked']})"
    if e["_lock"]:
        return e["_lock"] + (" (unavailable)" if e["_unavailable"] else "")
    return e["harness"] or "-"


def cast_table(entries, harnesses, warn):
    rows = [
        "| Role | Member | Based on | Skills | Instructions | Model | Harness | Source |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for e in entries:
        parts = ["pinned"] if e["pinned"] else []
        shared = e["_shared"]
        if shared:
            parts.append(f"shared by {shared['owner']}/{shared['repo']}@{shared['commit'][:7]}")
            if shared["detached"]:
                parts[-1] += ", edited here"
        source = e["layer"] + (f" ({', '.join(parts)})" if parts else "")
        cells = [
            e["role"],
            e["member"],
            e["based-on"] or "-",
            skills_cell(e, harnesses(e["_on"]), warn),
            cell(e["instructions"]),
            e["model"] or "-",
            harness_cell(e),
            source,
        ]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n"


def models_block(entries):
    """The MODEL_<ROLE> lines for the nine roles; the fix checker always follows the implementer."""
    models = {
        e["role"]: e["model"] for e in entries if e["role"] in ROLES and e["role"] != "fix-checker" and e["model"]
    }
    if "implementer" in models:
        models["fix-checker"] = models["implementer"]
    names = [r for r in ROLES if r in models]
    lines = [f"MODEL_{env_name(r)}='{models[r]}'" for r in names]
    locks = {e["role"]: e["_lock"] for e in entries if e["role"] in ROLES and e["_lock"]}
    return lines + [f"HARNESS_{env_name(r)}='{locks[r]}'" for r in ROLES if r in locks]


def without_models_block(text):
    lines = text.split("\n")
    if MODELS_MARK not in lines:
        return text
    start = lines.index(MODELS_MARK)
    end = start + 1
    while end < len(lines) and lines[end].startswith(("MODEL_", "HARNESS_")):
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def write_atomic(path, text):
    tmp = f"{path}.tmp.{os.getpid()}"
    Path(tmp).write_bytes(text.encode("utf-8"))
    replace(tmp, path)


def save_cast(run_dir, picks, entries):
    unlocks = sorted(e["role"] for e in entries if e["_unlocked"] and e["role"] != "fix-checker")
    shown = [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries]
    data = {"picks": picks, "cast": shown, "unlocks": unlocks}
    write_atomic(
        os.path.join(run_dir, "cast.json"), json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    )
    env_path = os.path.join(run_dir, "team.env")
    text = without_models_block(Path(env_path).read_text(encoding="utf-8"))
    lines = models_block(entries)
    if lines:
        text = text.rstrip("\n") + "\n" + MODELS_MARK + "\n" + "\n".join(lines) + "\n"
    elif text and not text.endswith("\n"):
        text += "\n"
    write_atomic(env_path, text)


def leftover_roles_json(run_dir):
    _, inside, repo, xdg = run_settings(run_dir)
    paths = [] if inside else [os.path.join(xdg, "commodore", "roles.json")]
    if repo:
        paths.append(os.path.join(repo, ".commodore", "roles.json"))
    paths.append(os.path.join(run_dir, "roles.json"))
    return [p for p in paths if os.path.exists(p)]


def take_pick(args, picks):
    role, equals, member = next(args, "").partition("=")
    if not (equals and role and member):
        raise UsageError("--pick needs <role>=<member>")
    if role in picks:
        raise UsageError(f"two picks for the role {role}")
    picks[role] = member


def take_unlock(args, unlocks):
    role = next(args, "")
    if not role:
        raise UsageError("--unlock needs a role")
    if role in unlocks:
        raise UsageError(f"two unlocks for the role {role}")
    unlocks.append(role)


def parse_cast_args(argv):
    """Return (run dir, {role: member}, save, [unlocked roles]); raise UsageError for a bad call."""
    run_dir, picks, save, unlocks = None, {}, False, []
    args = iter(argv)
    for arg in args:
        if arg == "--run":
            if run_dir is not None:
                raise UsageError("--run given twice")
            run_dir = next(args, "")
            if run_dir == "":
                raise UsageError("--run needs a run directory")
        elif arg == "--pick":
            take_pick(args, picks)
        elif arg == "--unlock":
            take_unlock(args, unlocks)
        elif arg == "--save":
            save = True
        else:
            raise UsageError(f"unknown argument {arg}")
    if run_dir is None:
        raise UsageError("cast needs --run <run-dir>")
    return run_dir, picks, save, unlocks


def check_picks(members, picks):
    """Raise UsageError when a pick names no member or a member of another role."""
    for role, name in picks.items():
        candidates = sorted(m["name"] for m in members if m["role"] == role)
        found = next((m for m in members if m["name"] == name), None)
        if found is None or found["role"] != role:
            raise UsageError(
                f"{name} is not a member for the role {role}; candidates: {', '.join(candidates) or 'none'}"
            )


def effective_picks(members, explicit, run_dir, warn):
    check_picks(members, explicit)
    picks = {}
    for role, name in read_saved_picks(run_dir, warn).items():
        if role in explicit:
            continue
        found = next((m for m in members if m["name"] == name), None)
        if found is None or found["role"] != role:
            warn(f"pick: {role}: saved pick {name} is gone; dropped")
        else:
            picks[role] = name
    return {**picks, **explicit}


def check_unlocks(entries, asked, saved, warn):
    """Raise UsageError for an --unlock of an unlocked role; warn for each saved unlock applied or gone stale."""
    by_role = {e["role"]: e for e in entries}

    def locked(role):
        return role != "fix-checker" and role in by_role and by_role[role]["_own"]

    for role in asked:
        if not locked(role):
            raise UsageError(f"--unlock {role}: {role} is not a role in the cast with a harness lock")
    for role in saved:
        if locked(role):
            warn(f"{role}: unlocked from {by_role[role]['_own']} by cast.json")
        else:
            warn(f"unlock: {role}: saved unlock dropped; the role is no longer locked")


def cast_setup(argv):
    """Return (run dir, explicit picks, save, asked unlocks, run harness name); raise UsageError for a bad call."""
    run_dir, explicit, save, asked = parse_cast_args(argv)
    if not os.path.isfile(os.path.join(run_dir, "team.env")):
        raise UsageError(f"{run_dir}/team.env not found")
    harness_name = read_team_env(run_dir).get("HARNESS") or "claude"
    if not HARNESS_NAME.fullmatch(harness_name):
        raise UsageError(f"HARNESS {harness_name!r} in team.env is not a harness name")
    return run_dir, explicit, save, asked, harness_name


def cast_main(argv):  # noqa: PLR0911
    try:
        run_dir, explicit, save, asked, harness_name = cast_setup(argv)
    except UsageError as err:
        return usage_error(str(err))
    try:
        members, errors, warnings = resolve_run(run_dir)
    except Refusal as err:
        say(f"ERROR {err}")
        return 1
    for path in leftover_roles_json(run_dir):
        say(
            f"WARN  {path} is ignored: crew members replaced roles.json. "
            "Convert it with setup-commodore's convert-roles.py"
        )
    for item in warnings:
        say(issue_line("WARN", item))
    if errors:
        for item in errors:
            say(issue_line("ERROR", item))
        return 1
    notes = []

    def warn(text):
        notes.append(f"WARN  {text}")

    harnesses = Harnesses(harness_name, run_dir)
    try:
        picks = effective_picks(members, explicit, run_dir, warn)
        saved = [r for r in read_saved_unlocks(run_dir) if r not in asked]
        entries, problems = build_cast(members, picks, harnesses, {*asked, *saved}, warn)
        check_unlocks(entries, asked, saved, warn)
    except UsageError as err:
        return usage_error(str(err))
    if problems:
        for line in [*notes, *problems]:
            say(line)
        return 1
    unavailable = check_available(entries, run_dir, notes.append)
    table = cast_table(entries, harnesses, warn)
    for line in notes:
        say(line)
    sys.stdout.write(table)
    if unavailable:
        return 4
    if save:
        save_cast(run_dir, picks, entries)
    return 0


ADHOC_FLAGS = {
    "--run": "run",
    "--name": "name",
    "--role": "role",
    "--pick-me-when": "pick-me-when",
    "--based-on": "based-on",
    "--model": "model",
    "--harness": "harness",
    "--body-file": "body-file",
}
ADHOC_REQUIRED = ("run", "name", "role", "pick-me-when", "body-file")


def parse_adhoc_args(argv):
    """Return ({option: value}, [skills]); raise UsageError for a bad call."""
    opts, skills = {}, []
    args = iter(argv)
    for arg in args:
        value = next(args, None)
        if value is None and (arg == "--skill" or arg in ADHOC_FLAGS):
            raise UsageError(f"{arg} needs a value")
        if arg == "--skill":
            skills.append(value)
        elif arg in ADHOC_FLAGS:
            if ADHOC_FLAGS[arg] in opts:
                raise UsageError(f"{arg} given twice")
            opts[ADHOC_FLAGS[arg]] = value
        else:
            raise UsageError(f"unknown argument {arg}")
    for key in ADHOC_REQUIRED:
        if key not in opts:
            raise UsageError(f"adhoc needs --{key}")
    if opts["run"] == "":
        raise UsageError("--run needs a run directory")
    return opts, skills


def adhoc_skills(skills):
    kept = []
    for skill in skills:
        cleaned = skill[1:] if skill[:1] in ("/", "$") else skill
        if not SKILL.fullmatch(cleaned):
            raise Refusal(f"skill {skill!r} is not a valid skill name")
        if cleaned not in kept:
            kept.append(cleaned)
    return kept


def check_adhoc_fields(opts, skills):
    """Raise Refusal for the first field that fails the member rules; return the cleaned skills."""
    for key in ("name", "role"):
        if not is_slug(opts[key]):
            raise Refusal(f"--{key} must be a lowercase slug of at most 64 characters")
    role, based_on = opts["role"], opts.get("based-on")
    if role == "fix-checker":
        raise Refusal("an ad hoc member can't be the fix checker")
    if role in ROLES and based_on is not None:
        raise Refusal("a built-in role takes no --based-on")
    if role not in ROLES and not (based_on in ROLES and based_on != "fix-checker"):
        raise Refusal("a custom role needs --based-on naming one of the roles but fix-checker")
    if opts.get("harness") is not None and opts["harness"] not in HARNESSES:
        raise Refusal(f"--harness must be one of {', '.join(HARNESSES)}")
    if opts.get("model") is not None and not MODEL.fullmatch(opts["model"]):
        raise Refusal(f"--model {opts['model']!r} is not a model name")
    line = opts["pick-me-when"]
    if not line.strip(" \t") or "\n" in line or "\r" in line:
        raise Refusal("--pick-me-when must be one non-empty line")
    return adhoc_skills(skills)


def read_body(path, run_dir, what="body file"):
    """The file's text. It must be a regular file whose real path is inside <run-dir>/prompts/."""
    prompts = os.path.realpath(os.path.join(run_dir, "prompts"))
    real = os.path.realpath(path)
    if real == prompts or not inside_path(real, prompts):
        raise Refusal(f"{what} {path} is not inside {run_dir}/prompts/")
    if not NOFOLLOW and os.path.islink(path):
        raise Refusal(f"{what} {path} is a symlink")
    try:
        fd = os.open(path, os.O_RDONLY | NOFOLLOW | NONBLOCK | BINARY)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Refusal(f"{what} {path} is not a regular file")
            raw = handle.read(MAX_BYTES + 1)
    except OSError as err:
        raise Refusal(f"{what} {path} can't be read: {err.strerror or err}") from None
    if len(raw) > MAX_BYTES:
        raise Refusal(f"{what} {path} is over {MAX_BYTES} bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal(f"{what} {path} is not valid UTF-8") from None


def quoted(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def member_text(opts, skills, run_id, body):
    head = [f"name: {quoted(opts['name'])}", f"role: {quoted(opts['role'])}"]
    if opts.get("based-on"):
        head.append(f"based-on: {quoted(opts['based-on'])}")
    head += [f"pick-me-when: {quoted(opts['pick-me-when'])}", f"skills: [{', '.join(skills)}]"]
    for key in ("model", "harness"):
        if opts.get(key) is not None:
            head.append(f"{key}: {quoted(opts[key])}")
    head += ["ad-hoc: true", f"ad-hoc-run: {quoted(run_id)}"]
    return "---\n" + "\n".join(head) + "\n---\n" + body


def make_directory(directory):
    """Create the missing directories down to `directory`, each with mode 0700."""
    missing, path = [], directory
    # a missing drive is its own parent
    while not os.path.lexists(path) and os.path.dirname(path) != path:
        missing.append(path)
        path = os.path.dirname(path)
    try:
        for path in reversed(missing):
            os.mkdir(path, 0o700)
    except OSError as err:
        raise Refusal(f"can't create {path}: {err.strerror or err}") from None
    if not os.path.isdir(directory):
        raise Refusal(f"{directory} is not a directory")


def create_file(directory, name, text):
    """Write <directory>/<name>.md through a temp file and a link that can't replace anything. Return its path."""
    target = os.path.join(directory, f"{name}.md")
    tmp = os.path.join(directory, f".{name}.md.tmp.{os.getpid()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW | BINARY, 0o600)
    except OSError as err:
        raise Refusal(f"can't write {target}: {err.strerror or err}") from None
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(text.encode("utf-8"))
        os.link(tmp, target)
    except OSError as err:
        raise Refusal(f"can't write {target}: {err.strerror or err}") from None
    finally:
        os.unlink(tmp)
    return target


def check_name_free(opts, members, directory):
    name = opts["name"]
    held = next((m for m in members if m["name"] == name), None)
    if held:
        raise Refusal(f"name {name} is taken by a {held['layer']} member")
    path = os.path.join(directory, f"{name}.md")
    if os.path.lexists(path):
        raise Refusal(f"{path} already exists")


def ad_hoc_target(run_dir):
    """(directory, symlink-checked directories, repo) for a write; raise Refusal when none can be used."""
    directory, links, repo, inside = ad_hoc_place(run_dir)
    if not directory:
        raise Refusal("no ad hoc directory: ADMIRAL_CREW_DIR is empty")
    if inside and not os.path.isdir(os.path.dirname(directory)):
        raise Refusal(f"ADMIRAL_CREW_DIR {os.path.dirname(directory)} is not a directory")
    problem = ad_hoc_problem(directory, links, repo)
    if problem:
        raise Refusal(problem)
    return directory, links, repo


def write_ad_hoc(opts, skills):
    """Write the member and return 0, or return 1 after printing why not. Raise Refusal for a failed check."""
    skills = check_adhoc_fields(opts, skills)
    run_dir = opts["run"]
    run_id = run_id_of(run_dir)
    text = member_text(opts, skills, run_id, read_body(opts["body-file"], run_dir))
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Refusal(f"the member file would be over {MAX_BYTES} bytes")
    directory, links, repo = ad_hoc_target(run_dir)
    members, errors, _ = resolve_run(run_dir)
    if errors:
        for item in errors:
            say(issue_line("ERROR", item))
        return 1
    check_name_free(opts, members, directory)
    make_directory(directory)
    problem = ad_hoc_problem(directory, links, repo)
    if problem:
        raise Refusal(problem)
    path = create_file(directory, opts["name"], text)
    members, errors, warnings = resolve_run(run_dir)
    mine = f"{opts['name']}.md"
    found = any(m["name"] == opts["name"] and m["layer"] == "ad-hoc" for m in members)
    for item in warnings:
        say(issue_line("WARN", item))
    if errors or not found:
        os.unlink(path)
        codes = [i["code"] for i in [*errors, *warnings] if i["file"] == mine]
        say("ERROR the new member didn't resolve" + (f": {', '.join(codes)}" if codes else ""))
        return 1
    sys.stdout.write(f"wrote {path}\n")
    return 0


def adhoc_main(argv):
    try:
        opts, skills = parse_adhoc_args(argv)
    except UsageError as err:
        return usage_error(str(err))
    try:
        return write_ad_hoc(opts, skills)
    except Refusal as err:
        say(f"ERROR {err}")
        return 1


NOTE_FLAGS = {"--run": "run", "--member": "member", "--proposal": "proposal"}
PROPOSAL_KEYS = {"scope", "note", "replaces", "member", "role", "repo", "ad-hoc"}
ASCII_SPACE = " \t\n\r\f\v"
NOTE_MAX_CHARS = 300
RUN_NAME = re.compile(r"[A-Za-z0-9._-]+")


def parse_note_args(argv):
    opts = {}
    args = iter(argv)
    for arg in args:
        value = next(args, None)
        if arg not in NOTE_FLAGS:
            raise UsageError(f"unknown argument {arg}")
        if value is None or (value == "" and arg != "--member"):
            raise UsageError(f"{arg} needs a value")
        if NOTE_FLAGS[arg] in opts:
            raise UsageError(f"{arg} given twice")
        opts[NOTE_FLAGS[arg]] = value
    if len(opts) != len(NOTE_FLAGS):
        raise UsageError("note add needs --run <run-dir> --member <name> --proposal <json-file>")
    return opts


def no_duplicates(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f"duplicate key {key!r}")
        found[key] = value
    return found


def note_text_problem(text):
    if not text:
        return "is empty"
    if text.strip(ASCII_SPACE) != text:
        return "has leading or trailing whitespace"
    if text.splitlines() != [text]:
        return "has a line break or control character"
    hidden = hidden_char(text)
    if hidden:
        return f"has an invisible or unassigned character ({hidden})"
    return None


def load_proposal_object(path, run_dir):
    text = read_body(path, run_dir, "proposal file")
    try:
        data = json.loads(text, object_pairs_hook=no_duplicates)
    except (ValueError, RecursionError) as err:
        raise Refusal(f"the proposal file is not valid JSON: {err}") from None
    if not isinstance(data, dict):
        raise Refusal("the proposal file must hold one JSON object")
    return data


def read_proposal(path, run_dir):
    data = load_proposal_object(path, run_dir)
    unknown = sorted(set(data) - PROPOSAL_KEYS)
    if unknown:
        raise Refusal(f"the proposal file has unknown keys: {', '.join(unknown)}")
    for key in ("scope", "note"):
        if key not in data:
            raise Refusal(f"the proposal file needs {key}")
    replaces = data.get("replaces")
    for key, value in data.items():
        if key == "ad-hoc":
            ok = isinstance(value, bool)
        else:
            ok = isinstance(value, str) or (value is None and key in ("replaces", "repo"))
        if not ok:
            raise Refusal(f"proposal {key} has the wrong type")
    if data["scope"] not in ("fleet", "repo"):
        raise Refusal("proposal scope must be fleet or repo")
    if len(data["note"]) > NOTE_MAX_CHARS:
        raise Refusal(f"the note is over {NOTE_MAX_CHARS} characters")
    for key, value in (("note", data["note"]), ("replaces", replaces)):
        problem = value is not None and note_text_problem(value)
        if problem:
            raise Refusal(f"proposal {key} {problem}")
    return data["scope"], data["note"], replaces


def find_member(run_dir, name):
    members, errors, _ = resolve_run(run_dir)
    if errors:
        more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
        raise Refusal(f"the crew doesn't resolve{more}: " + issue_line("ERROR", errors[0])[len("ERROR ") :])
    found = next((m for m in members if m["name"] == name), None)
    if found is None:
        raise Refusal(f"no crew member named {name!r}")
    return found


def note_dirs(root, name, scope, slug):
    member_dir = os.path.join(root, name)
    if scope == "fleet":
        return [member_dir], "fleet.md"
    owner, repo = slug.split("/")
    repos = os.path.join(member_dir, "repos")
    return [member_dir, repos, os.path.join(repos, owner)], f"{repo}.md"


def check_note_chain(root, chain, repo):
    """Directories above `commodore/` aren't checked: `~/.config` is often a dotfiles symlink."""
    crew = os.path.dirname(root)
    try:
        for path in (os.path.dirname(crew), crew):
            if not look_dir(path, os.path.basename(path)):
                return
        problem = root_problem(root, repo)
        if problem:
            raise Refusal(problem["message"])
        rel = "memory"
        for path in chain:
            rel = f"{rel}/{os.path.basename(path)}"
            if not look_dir(path, rel):
                return
    except MemoryProblem as err:
        raise Refusal(err.message) from None


def note_file_text(path, rel, line, replaces):
    try:
        lines = read_note_file(path, rel)
    except MemoryProblem as err:
        raise Refusal(err.message) from None
    lines = lines or []
    valid = []
    for number, raw in enumerate(lines):
        found = NOTE.fullmatch(raw.removesuffix("\r")) if raw.startswith("- ") else None
        if found and real_date(*found.group(1, 2, 3)) and not hidden_char(raw.removesuffix("\r")):
            valid.append(number)
    if replaces is not None:
        at = next((n for n in valid if lines[n].removesuffix("\r")[2:] == replaces), None)
        if at is None:
            raise Refusal(f"no note in {rel} matches replaces")
        result = "\n".join([*lines[:at], line, *lines[at + 1 :]])
    else:
        if len(valid) >= NOTE_CAP:
            raise Refusal(f"{rel} already holds {NOTE_CAP} notes: name the note this one replaces")
        text = "\n".join(lines)
        result = text + ("\n" if text and not text.endswith("\n") else "") + line + "\n"
    if len(result.encode("utf-8")) > MAX_BYTES:
        raise Refusal(f"{rel} would be over {MAX_BYTES} bytes, which the reader rejects: replace a shorter note")
    return result


def write_note_file(directory, name, text):
    """A temp file and a rename in the same directory, so a reader never sees half a note file."""
    target = os.path.join(directory, name)
    tmp = os.path.join(directory, f".{name}.tmp.{os.getpid()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW | BINARY, 0o600)
    except OSError as err:
        raise Refusal(f"can't write {target}: {err.strerror or err}") from None
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(text.encode("utf-8"))
        os.replace(tmp, target)
    except OSError as err:
        os.unlink(tmp)
        raise Refusal(f"can't write {target}: {err.strerror or err}") from None
    return target


def add_note(opts):
    run_dir = opts["run"]
    _, inside, repo, _ = run_settings(run_dir)
    if inside:
        raise UsageError("note add is not used inside Admiral: Admiral's Inbox writes crew notes")
    run_name = os.path.basename(os.path.normpath(run_dir))
    if not RUN_NAME.fullmatch(run_name):
        raise Refusal(f"the run directory's name {run_name!r} is not letters, digits, dots, underscores and dashes")
    run_id_of(run_dir)
    scope, note, replaces = read_proposal(opts["proposal"], run_dir)
    member = find_member(run_dir, opts["member"])
    if member["role"] == "fix-checker":
        raise Refusal("the fix checker gets no notes and makes no proposals")
    slug = None
    if scope == "repo":
        slug, _ = origin_repo(repo) if repo else (None, False)
        if slug is None:
            raise Refusal("a repo note needs a run whose repo origin is github.com/<owner>/<repo>")
    line = f"- {datetime.datetime.now(datetime.timezone.utc).date().isoformat()} ({run_name}): {note}"
    if not NOTE.fullmatch(line):
        raise Refusal("the note doesn't make a valid note line")
    root = memory_root(run_dir)
    chain, name = note_dirs(root, member["name"], scope, slug)
    check_note_chain(root, chain, repo)
    path = os.path.join(chain[-1], name)
    text = note_file_text(path, os.path.relpath(path, root), line, replaces)
    make_directory(chain[-1])
    # Again: the first check stopped at the first directory that didn't exist yet.
    check_note_chain(root, chain, repo)
    sys.stdout.write(f"wrote {write_note_file(chain[-1], name, text)}\n")
    return 0


def note_main(argv):
    if not argv or argv[0] != "add":
        return usage_error("note takes the add subcommand")
    try:
        opts = parse_note_args(argv[1:])
        return add_note(opts)
    except UsageError as err:
        return usage_error(str(err))
    except Refusal as err:
        say(f"ERROR {err}")
        return 1


def usage_error(message):
    sys.stderr.write(f"crew.py: {message}\n{USAGE}")
    return 5


class UsageError(Exception):
    pass


def add_layer(explicit, spec):
    label, equals, path = spec.partition("=")
    if not equals:
        raise UsageError("--layer needs <label>=<dir>")
    if label not in LAYERS:
        raise UsageError(f"unknown layer {label}")
    if label in explicit:
        raise UsageError(f"layer {label} given twice")
    explicit[label] = path


def take_run_id(args, run_id):
    if run_id is not None:
        raise UsageError("--run-id given twice")
    value = next(args, "")
    if value == "" or value.startswith("--") or any(ord(c) < MIN_PRINTABLE or ord(c) == DEL for c in value):
        raise UsageError("--run-id needs an id that is not a flag and has no control characters")
    return value


def take_run(args, run_dir):
    if run_dir is not None:
        raise UsageError("--run given twice")
    value = next(args, "")
    if value == "":
        raise UsageError("--run needs a run directory")
    return value


def take_repo(args, repo):
    if repo is not None:
        raise UsageError("--repo given twice")
    value = next(args, "")
    if value == "":
        raise UsageError("--repo needs <owner>/<repo>")
    return value


def parse_args(argv):
    """Return (admiral, explicit {label: dir}, run dir, run id, repo), None where absent; raise UsageError."""
    admiral, explicit, run_dir, run_id, repo = False, {}, None, None, None
    args = iter(argv)
    for arg in args:
        if arg == "--admiral":
            admiral = True
        elif arg == "--layer":
            add_layer(explicit, next(args, ""))
        elif arg == "--run-id":
            run_id = take_run_id(args, run_id)
        elif arg == "--repo":
            repo = take_repo(args, repo)
        elif arg == "--run":
            run_dir = take_run(args, run_dir)
        else:
            raise UsageError(f"unknown argument {arg}")
    if run_dir is not None and (explicit or admiral or run_id is not None or repo is not None):
        raise UsageError("--run can't be combined with --layer, --run-id, --admiral or --repo")
    if ("ad-hoc" in explicit) != (run_id is not None):
        raise UsageError("--layer ad-hoc=<dir> and --run-id <id> go together")
    if admiral and "user-global" in explicit:
        raise UsageError("user-global is ignored inside Admiral")
    if not admiral and "fleet" in explicit:
        raise UsageError("fleet is only read inside Admiral (--admiral)")
    return admiral, explicit, run_dir, run_id, repo


def resolve_explicit(explicit, run_id, repo):
    layers = [(label, explicit[label]) for label in LAYERS if label in explicit and label != "memory"]
    ad_hoc = explicit.get("ad-hoc", "")
    members, errors, warnings = resolve(layers, run_id, lambda d: ad_hoc_problem(d, [ad_hoc], ""))
    if not errors:
        found, _ = attach_notes(
            members, explicit.get("memory", ""), "", lambda: explicit_repo(repo) if repo else (None, False)
        )
        warnings = sorted(warnings + found, key=order)
    return members, errors, warnings


def resolve_main(argv):
    try:
        _, explicit, run_dir, run_id, repo = parse_args(argv)
    except UsageError as err:
        return usage_error(str(err))
    try:
        if run_dir is not None:
            members, errors, warnings = resolve_run(run_dir)
        else:
            members, errors, warnings = resolve_explicit(explicit, run_id, repo)
    except Refusal as err:
        say(f"ERROR {err}")
        return 1
    result = {"errors": errors, "warnings": warnings} if errors else {"members": members, "warnings": warnings}
    sys.stdout.write(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    return 1 if errors else 0


def parse_notes_args(argv):
    """Return (run dir, member name); raise UsageError for a bad call."""
    run_dir, member = None, None
    args = iter(argv)
    for arg in args:
        value = next(args, None)
        if arg not in ("--run", "--member"):
            raise UsageError(f"unknown argument {arg}")
        if value is None:
            raise UsageError(f"{arg} needs a value")
        if arg == "--run":
            if run_dir is not None:
                raise UsageError("--run given twice")
            if value == "":
                raise UsageError("--run needs a run directory")
            run_dir = value
        else:
            if member is not None:
                raise UsageError("--member given twice")
            member = value
    if run_dir is None or member is None:
        raise UsageError("notes needs --run <run-dir> and --member <name>")
    return run_dir, member


def notes_main(argv):
    try:
        run_dir, name = parse_notes_args(argv)
    except UsageError as err:
        return usage_error(str(err))
    try:
        members, errors, warnings, slug = resolve_run_notes(run_dir)
    except Refusal as err:
        say(f"ERROR {err}")
        return 1
    if errors:
        more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
        say(f"ERROR the crew doesn't resolve{more}: " + issue_line("ERROR", errors[0])[len("ERROR ") :])
        return 1
    found = next((m for m in members if m["name"] == name), None)
    if found is None:
        say(f"ERROR no crew member named {name!r}")
        return 1
    for item in warnings:
        say(issue_line("WARN", item))
    sys.stdout.write(notes_block(found["notes"], slug))
    return 0


def main(argv):
    if argv and argv[0] == "notes":
        return notes_main(argv[1:])
    if argv and argv[0] == "note":
        return note_main(argv[1:])
    if argv and argv[0] == "cast":
        return cast_main(argv[1:])
    if argv and argv[0] == "adhoc":
        return adhoc_main(argv[1:])
    if not argv or argv[0] != "resolve":
        return usage_error("expected the resolve, notes, cast or adhoc subcommand")
    return resolve_main(argv[1:])


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main(sys.argv[1:]))
