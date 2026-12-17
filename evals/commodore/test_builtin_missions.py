"""Tests for the built-in mission files: what `mission.py list` finds and what `validate.sh` refuses."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from crew_world import BASE_PATH, host_env

from evals.helpers import skip_on_windows

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MISSION_PY = REPO / "skills" / "engineering" / "commodore" / "scripts" / "mission.py"
BUILD_REL = Path("skills") / "engineering" / "commodore" / "missions" / "build.md"

BUILTIN = {
    "build": ("implementer", "reviewer"),
    "review": ("reviewer", "engineer"),
    "pr-feedback": ("implementer", "reviewer"),
}

NO_CHECKER = """---
name: build
pick-me-when: The engineer wants a change built.
source-of-truth: The issue's acceptance criteria.
task-force: [implementer, reviewer]
builder: implementer
stop-rule: The PR is open and CI is green.
delivery: A pull request.
---

## Phase 1

Read the issue.
"""


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "-s", "-z"], cwd=REPO, capture_output=True, encoding="utf-8", check=True
    ).stdout
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        yield meta.split()[0], path


def copy_tracked(dest):
    """Copy the tracked files without following symlinks, keeping executable bits."""
    for mode, rel in tracked_files():
        src, dst = REPO / rel, dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000" and src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            shutil.copy2(src, dst)
            if sys.platform == "win32":
                # CI runs validate.sh on an LF checkout; a Windows one has CRLF, which its awk and grep don't expect
                data = dst.read_bytes()
                if b"\0" not in data:
                    dst.write_bytes(data.replace(b"\r\n", b"\n"))


def windows_validate(tmp):
    """(Git Bash, its environment): validate.sh says `python3`, a name a Windows Python install doesn't answer to."""
    bash = shutil.which("bash")
    assert bash and os.path.isabs(bash), "Git Bash isn't on PATH"
    assert "system32" not in bash.lower(), f"{bash} is WSL's bash, not Git Bash"
    shims = Path(tmp) / "shims"
    shims.mkdir()
    python = Path(sys.executable).as_posix()
    (shims / "python3").write_bytes(f"#!/bin/sh\nexec '{python}' \"$@\"\n".encode())
    (shims / "python3").chmod(0o755)
    # bash compares whole lines, so Python must not end them with CRLF
    (shims / "sitecustomize.py").write_bytes(
        b"import sys\nfor s in (sys.stdout, sys.stderr):\n    s.reconfigure(newline='\\n')\n"
    )
    path = f"{shims}{os.pathsep}{os.environ['PATH']}"
    return bash, {**os.environ, "PATH": path, "PYTHONPATH": str(shims), "PYTHONUTF8": "1"}


class BuiltinMissionTests(unittest.TestCase):
    def test_list_with_no_dir_finds_exactly_the_built_in_missions(self):
        tmp = tempfile.mkdtemp(prefix="builtin-missions-")
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = subprocess.run(
            [sys.executable, str(MISSION_PY), "list"],
            env={"PATH": BASE_PATH, "HOME": tmp, "LANG": "en_US.UTF-8", "XDG_CONFIG_HOME": tmp, **host_env(tmp)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            cwd=tmp,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        missions = json.loads(proc.stdout)["missions"]
        self.assertEqual({m["name"] for m in missions}, set(BUILTIN))
        self.assertEqual(len(missions), len(BUILTIN))
        for mission in missions:
            self.assertEqual((mission["builder"], mission["checker"]), BUILTIN[mission["name"]])


class ValidateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="validate-copy-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.copy = Path(tmp).resolve()
        copy_tracked(self.copy)
        subprocess.run(["git", "init", "-q"], cwd=self.copy, check=True)
        subprocess.run(["git", "config", "core.autocrlf", "false"], cwd=self.copy, check=True)
        self.command, self.env = [str(self.copy / "scripts" / "validate.sh")], None
        if sys.platform == "win32":
            shim_dir = tempfile.mkdtemp(prefix="validate-shims-")
            self.addCleanup(shutil.rmtree, shim_dir, True)
            bash, self.env = windows_validate(shim_dir)
            self.command = [bash, (self.copy / "scripts" / "validate.sh").as_posix()]
        subprocess.run(["git", "add", "-A"], cwd=self.copy, check=True)

    def validate(self):
        return subprocess.run(
            self.command,
            cwd=self.copy,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )

    def test_passes_on_an_unchanged_copy(self):
        proc = self.validate()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_fails_when_a_built_in_mission_has_no_checker(self):
        path = self.copy / BUILD_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(NO_CHECKER, encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.copy, check=True)
        proc = self.validate()
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("skills/engineering/commodore/missions", proc.stderr)

    def assert_refuses_a_shipped_shell_script(self, rel, shebang):
        path = self.copy / rel
        path.parent.mkdir(parents=True)
        path.write_bytes(f"{shebang}\ntrue\n".encode())
        path.chmod(0o755)
        subprocess.run(["git", "add", "-A"], cwd=self.copy, check=True)
        proc = self.validate()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(rel, proc.stderr)

    def test_fails_on_a_tracked_sh_file_under_skills(self):
        self.assert_refuses_a_shipped_shell_script("skills/x/scripts/a.sh", "#!/usr/bin/env bash")

    def test_fails_on_a_tracked_zsh_file_under_skills(self):
        self.assert_refuses_a_shipped_shell_script("skills/x/scripts/a.zsh", "#!/usr/bin/env zsh")

    def add(self, rel, content, mode=0o755):
        path = self.copy / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(mode)
        subprocess.run(["git", "-c", "core.safecrlf=false", "add", "-A"], cwd=self.copy, check=True)

    def assert_refuses(self, rel):
        proc = self.validate()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(rel, proc.stderr)
        return proc

    def test_fails_on_an_extensionless_shebang_file_no_lf_rule_covers(self):
        self.add("tools/run-it", b"#!/bin/sh\r\ntrue\r\n")
        self.assert_refuses("tools/run-it")

    def test_fails_on_a_shebang_file_a_rule_checks_out_as_crlf(self):
        self.add("tools/.gitattributes", b"crlf-rule.sh text eol=crlf\n", 0o644)
        self.add("tools/crlf-rule.sh", b"#!/bin/sh\ntrue\n")
        self.assert_refuses("tools/crlf-rule.sh")

    def test_fails_on_a_crlf_shebang_file_that_git_never_converts(self):
        rel = "fixtures/crew-resolution/cases/shebang.py"
        self.add(rel, b"#!/usr/bin/env python3\r\n")
        self.assert_refuses(rel)

    def test_judges_a_shebang_file_by_its_rule_not_its_bytes(self):
        self.add("tools/lf-covered.sh", b"#!/bin/sh\r\ntrue\r\n")
        self.add("tools/run-it", b"#!/bin/sh\ntrue\n")
        proc = self.assert_refuses("tools/run-it")
        self.assertNotIn("tools/lf-covered.sh", proc.stderr)

    def test_counts_a_shebang_only_on_line_1(self):
        self.add("tools/notes.md", b"# Notes\n\n```sh\n#!/bin/sh\n```\n", 0o644)
        self.add("tools/run-it", b"#!/bin/sh\ntrue\n")
        proc = self.assert_refuses("tools/run-it")
        self.assertNotIn("tools/notes.md", proc.stderr)

    def test_reads_the_attributes_not_a_path_that_looks_like_them(self):
        skip_on_windows("Windows file names can't hold ':'")
        self.add("tools/fake: eol: lf", b"#!/bin/sh\ntrue\n")
        self.assert_refuses("tools/fake: eol: lf")

    def test_fails_on_a_shebang_file_the_legacy_crlf_attribute_keeps_unconverted(self):
        self.add("tools/.gitattributes", b"legacy !text -crlf eol=lf\n", 0o644)
        self.add("tools/legacy", b"#!/bin/sh\ntrue\n")
        self.assert_refuses("tools/legacy")

    def test_fails_on_a_crlf_blob_committed_before_its_lf_rule(self):
        self.add("tools/.gitattributes", b"late.sh -text\n", 0o644)
        self.add("tools/late.sh", b"#!/bin/sh\r\ntrue\r\n")
        (self.copy / "tools" / ".gitattributes").write_bytes(b"late.sh text eol=lf\n")
        # Adding only the rule leaves the CRLF blob in the index, as a rule added without --renormalize does.
        subprocess.run(["git", "add", "tools/.gitattributes"], cwd=self.copy, check=True)
        self.assert_refuses("tools/late.sh")

    def test_prints_a_file_name_without_its_control_bytes(self):
        skip_on_windows("Windows file names can't hold control bytes")
        self.add("tools/esc\x1b[2Kname", b"#!/bin/sh\ntrue\n")
        proc = self.assert_refuses("tools/esc")
        self.assertNotIn("\x1b", proc.stderr)


if __name__ == "__main__":
    unittest.main()
