"""Which shell `evidence.py` runs a declared proof with on Windows."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

from evals.helpers import run_script, skip_on_windows

EVIDENCE = SCRIPTS / "evidence.py"


class TestDeclaredProof(unittest.TestCase):
    def test_it_runs_with_the_path_this_machine_has(self):
        with tempfile.TemporaryDirectory() as run:
            Path(run, "prompts").mkdir()
            Path(run, "prompts", "a.proof").write_text("check echo proof-ran\n")
            done = run_script(EVIDENCE, run, "a", "check", cwd=run, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("\nproof-ran\n", done.stdout)


class TestShellOnWindows(WorldCase):
    def setUp(self):
        skip_on_windows("the fake Git install is made of sh scripts")
        super().setUp()
        self.w.fake_platform("win32")
        (self.w.team / "prompts" / "a.proof").write_text("check echo proof-ran\n")
        self.git = self.w.root / "Git"
        self.other = self.w.root / "other"
        self.other.mkdir()

    def program(self, path, name):
        """A fake program at `path` that says `name`, then runs its arguments under sh."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!/bin/sh\necho {name}\nexec /bin/sh "$@"\n')
        path.chmod(0o755)

    def prove(self, *path):
        return self.w.run(EVIDENCE, self.w.team, "a", "check", PATH=":".join(map(str, path)), cwd=self.w.work)

    def test_git_s_shell_is_found_from_where_git_is(self):
        layouts = {
            "cmd git, bin bash": ("cmd", "bin/bash.exe"),
            "cmd git, usr sh": ("cmd", "usr/bin/sh.exe"),
            "mingw git": ("mingw64/bin", "bin/bash.exe"),
            "other case": ("MinGW64/Bin", "bin/bash.exe"),
            "arm64 git": ("clangarm64/bin", "bin/bash.exe"),
        }
        for name, (git_dir, shell) in layouts.items():
            with self.subTest(name):
                shutil.rmtree(self.git, ignore_errors=True)
                self.program(self.git / git_dir / "git.exe", "git")
                self.program(self.git / shell, "gits-shell")
                done = self.prove(self.git / git_dir)
                self.assertEqual(done.code, 0, done.text)
                self.assertIn("gits-shell\nproof-ran", done.out)

    def test_git_s_shell_comes_before_another_bash_on_path(self):
        self.program(self.git / "cmd" / "git.exe", "git")
        self.program(self.git / "bin" / "bash.exe", "gits-shell")
        self.program(self.other / "bash.exe", "wsl-launcher")
        done = self.prove(self.other, self.git / "cmd")
        self.assertIn("gits-shell", done.out, done.text)
        self.assertNotIn("wsl-launcher", done.out)

    def test_a_git_shim_never_leads_to_a_shell_planted_above_it(self):
        data = self.w.root / "ProgramData"
        self.program(data / "scoop" / "shims" / "git.exe", "git")
        self.program(data / "scoop" / "bin" / "bash.exe", "planted")
        self.program(data / "bin" / "bash.exe", "planted")
        self.program(self.other / "bash.exe", "path-shell")
        done = self.prove(data / "scoop" / "shims", self.other)
        self.assertEqual(done.code, 0, done.text)
        self.assertIn("path-shell", done.out)
        self.assertNotIn("planted", done.out)

    def test_without_git_s_install_a_shell_on_path_runs_it(self):
        self.program(self.other / "bash.exe", "path-shell")
        done = self.prove(self.other)
        self.assertEqual(done.code, 0, done.text)
        self.assertIn("path-shell", done.out)

    def test_with_no_shell_it_fails_and_says_what_to_install(self):
        done = self.prove(self.other)
        self.assertNotEqual(done.code, 0, done.text)
        self.assertIn("Git for Windows", done.out)
        log = (self.w.team / "reports" / "a-evidence" / "check.log").read_text()
        self.assertIn("Git for Windows", log)


if __name__ == "__main__":
    unittest.main()
