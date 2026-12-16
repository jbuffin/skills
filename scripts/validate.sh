#!/usr/bin/env bash
# Check every SKILL.md against the Agent Skills frontmatter rules and this repo's conventions: internal flags,
# plugin.json categories, README rows, manifest versions, executable scripts, LF shebangs, no shell in skills, links and comments.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
errors=0
count=0

fail() { echo "  ✗ $1: $2" >&2; errors=$((errors + 1)); }

frontmatter() { awk '/^---$/ { n++; next } n == 1 { print } n >= 2 { exit }' "$1"; }

for file in "$root"/skills/*/SKILL.md "$root"/skills/*/*/SKILL.md "$root"/incubator/*/SKILL.md; do
  [[ -f "$file" ]] || continue
  count=$((count + 1))
  rel="${file#"$root"/}"
  dir="$(basename "$(dirname "$file")")"
  tree="${rel%%/*}"

  [[ "$(head -n1 "$file")" == "---" ]] || { fail "$rel" "missing frontmatter"; continue; }
  fm="$(frontmatter "$file")"

  name="$(sed -n 's/^name:[[:space:]]*//p' <<<"$fm" | head -n1 | tr -d "\"'")"
  desc="$(sed -n 's/^description:[[:space:]]*//p' <<<"$fm" | head -n1)"

  [[ -n "$name" ]] || fail "$rel" "missing name"
  [[ "$name" == "$dir" ]] || fail "$rel" "name '$name' does not match directory '$dir'"
  [[ "$name" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || fail "$rel" "name must be lowercase letters, digits, hyphens"
  (( ${#name} <= 64 )) || fail "$rel" "name longer than 64 chars"
  [[ -n "$desc" ]] || fail "$rel" "missing description"
  (( ${#desc} <= 1024 )) || fail "$rel" "description longer than 1024 chars"

  internal=false
  grep -Eq '^[[:space:]]+internal:[[:space:]]*true' <<<"$fm" && internal=true
  if [[ "$tree" == "incubator" && "$internal" != true ]]; then
    fail "$rel" "incubator skills must set metadata.internal: true"
  fi
  if [[ "$tree" == "skills" ]]; then
    [[ "$internal" == false ]] || fail "$rel" "promoted skill is still marked internal"
    grep -q 'TODO' "$file" && fail "$rel" "promoted skill contains TODO placeholders"
  fi
done

for json in "$root"/.claude-plugin/marketplace.json "$root"/skills/.claude-plugin/plugin.json; do
  python3 -m json.tool "$json" >/dev/null 2>&1 || fail "${json#"$root"/}" "invalid JSON"
done

# Changesets bumps package.json; scripts/sync-plugin-version.mjs copies it into the plugin manifests.
python3 - "$root" <<'PY' || fail ".claude-plugin" "manifest versions differ from package.json; run: node scripts/sync-plugin-version.mjs"
import json, sys
root = sys.argv[1]
want = json.load(open(f"{root}/package.json"))["version"]
plugin = json.load(open(f"{root}/skills/.claude-plugin/plugin.json")).get("version")
market = json.load(open(f"{root}/.claude-plugin/marketplace.json")).get("metadata", {}).get("version")
sys.exit(0 if plugin == market == want else 1)
PY

# The Claude Code plugin only loads category folders listed in plugin.json.
plugin_skills="$(python3 -c 'import json,sys; s=json.load(open(sys.argv[1])).get("skills",[]); print("\n".join([s] if isinstance(s,str) else s))' \
  "$root/skills/.claude-plugin/plugin.json" 2>/dev/null || true)"
for category in "$root"/skills/*/; do
  ls "$category"*/SKILL.md >/dev/null 2>&1 || continue
  rel="$(basename "$category")/"
  grep -qxF "./$rel" <<<"$plugin_skills" || fail "skills/.claude-plugin/plugin.json" "skills array is missing \"./$rel\""
done

# Copilot CLI copies the plugin root (skills/) on install and aborts on a symlink it can't resolve.
while IFS= read -r link; do
  fail "${link#"$root"/}" "symlink inside the plugin root; commit a regular file"
done < <(find "$root/skills" -type l)

# Every promoted skill is listed in the README catalog.
for file in "$root"/skills/*/SKILL.md "$root"/skills/*/*/SKILL.md; do
  [[ -f "$file" ]] || continue
  name="$(basename "$(dirname "$file")")"
  grep -qF "| \`$name\` |" "$root/README.md" || fail "README.md" "skill '$name' has no row in the Skills table"
done

# Scripts with a shebang must be executable.
while IFS= read -r script; do
  [[ -x "$root/$script" ]] || fail "$script" "has a shebang but isn't executable"
done < <(git -C "$root" grep -l -I '^#!' -- skills incubator scripts 2>/dev/null || true)

# A Windows checkout gives a shebang file CRLF unless an attribute pins LF, and git converts CRLF only on add.
unpinned="$(python3 - "$root" <<'PY'
import os, subprocess, sys

root = sys.argv[1]


def git(*args, paths=()):
    stdin = b"".join(p + b"\0" for p in paths)
    return subprocess.run(["git", "-C", root, *args], input=stdin, capture_output=True).stdout.split(b"\0")[:-1]


def has_shebang(path):
    try:
        with open(os.path.join(os.fsencode(root), path), "rb") as f:
            return f.read(2) == b"#!"
    except FileNotFoundError:
        return False


scripts = [p for p in git("grep", "-z", "-l", "^#!") if has_shebang(p)]
fields = git("check-attr", "-z", "--stdin", "eol", "text", "crlf", paths=scripts)
attrs = {(path, attr): value for path, attr, value in zip(*[iter(fields)] * 3)}
index = {}
for record in git("ls-files", "-z", "--eol"):
    info, path = record.split(b"\t", 1)
    index[path] = info.split()[0]

for path in scripts:
    if attrs[path, b"eol"] != b"lf" or b"unset" in (attrs[path, b"text"], attrs[path, b"crlf"]):
        reason = "has a shebang but .gitattributes doesn't check it out with LF"
    elif index[path] in (b"i/crlf", b"i/mixed"):
        reason = "is committed with CRLF; run: git add --renormalize ."
    else:
        continue
    name = os.fsdecode(path)
    print(name if name.isprintable() else ascii(name), reason, sep="\t")
PY
)" || fail "scripts/validate.sh" "could not check the line endings of shebang files"
while IFS=$'\t' read -r script reason; do
  [[ -z "$script" ]] || fail "$script" "$reason"
done <<<"$unpinned"

# Windows leads run PowerShell, where bash may be missing or WSL's, so skills ship Python only.
while IFS= read -r script; do
  fail "$script" "is a shell script; skills ship only Python"
done < <(git -C "$root" ls-files -- 'skills/*.sh' 'skills/*.zsh' 2>/dev/null || true)

# On Windows, python3 is the Microsoft Store stub, so a skill that ships scripts must say what to run instead.
for file in "$root"/skills/*/SKILL.md "$root"/skills/*/*/SKILL.md "$root"/incubator/*/SKILL.md; do
  [[ -d "$(dirname "$file")/scripts" ]] || continue
  # shellcheck disable=SC2016
  grep -qF 'On Windows, run `python` in place of `python3`.' "$file" ||
    fail "${file#"$root"/}" "ships scripts but lacks the line 'On Windows, run \`python\` in place of \`python3\`.'"
done

# Commodore leaves merging to the engineer.
while IFS= read -r hit; do
  fail "${hit%%:*}" "merges a PR; Commodore leaves merging to the engineer"
done < <(git -C "$root" grep -n -i -E 'gh pr merge|merge --auto|auto[-_]merge' -- skills/engineering/commodore/scripts 2>/dev/null || true)

# The built-in missions must parse: a refused mission file fails every run that lists missions.
mission_out="$("$root/skills/engineering/commodore/scripts/mission.py" list 2>&1)" || {
  printf '  ✗ %s\n' "${mission_out//$'\n'/$'\n'  ✗ }" >&2
  fail "skills/engineering/commodore/missions" "mission.py list refused a built-in mission (see above)"
}

python3 "$root/scripts/check-links.py" "$root" >/dev/null || {
  python3 "$root/scripts/check-links.py" "$root" | sed 's/^/  ✗ /' >&2 || true
  fail "links" "broken relative links (see above)"
}

python3 "$root/scripts/check-comments.py" "$root" >/dev/null || {
  python3 "$root/scripts/check-comments.py" "$root" | sed 's/^/  ✗ /' >&2 || true
  fail "comments" "comments break the rule in AGENTS.md (see above)"
}

if (( errors > 0 )); then
  echo "validation failed: $errors error(s) across $count skill(s)" >&2
  exit 1
fi
echo "ok: $count skill(s) valid"
