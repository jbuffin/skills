"""allow-rules.py drafts the allow rules for skill scripts, and the Python rule for an unattended Copilot lead."""

import unittest
from pathlib import Path

from evals.helpers import run_script

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills/engineering/run-preflight/scripts/allow-rules.py"

WINDOWS_DIR = "C:\\Users\\dev\\.claude\\skills\\run-preflight"
SPACED_DIR = "C:\\Users\\a b\\.claude\\skills\\run-preflight"
POSIX_DIR = "/home/dev/.claude/skills/run-preflight"
OTHER_DIR = "C:\\Users\\dev\\.claude\\skills\\commodore"
RUN_DIR = "C:\\Users\\dev\\team\\run-1"
POSIX_RUN_DIR = "/home/dev/team/run-1"
SPACED_RUN_DIR = "C:\\Users\\a b\\team\\run-1"
PATH = "C:/Users/dev/.claude/skills/run-preflight/scripts/preflight.py"
SPACED_PATH = "C:/Users/a b/.claude/skills/run-preflight/scripts/preflight.py"

CLAUDE_BASH = f'Bash(python {PATH}:*)\nBash(python "{PATH}":*)\n'
CLAUDE_POWERSHELL = f'PowerShell(python {PATH}:*)\nPowerShell(python "{PATH}":*)\n'
CODEX = f'prefix_rule(pattern=["python", "{PATH}"], decision="allow")\n'


class TestAllowRules(unittest.TestCase):
    def draft(self, *args):
        return run_script(SCRIPT, *args, capture_output=True, text=True)

    def assert_drafts(self, args, expected):
        done = self.draft(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, expected)

    def assert_refused(self, args):
        done = self.draft(*args)
        self.assertEqual(done.returncode, 5, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertNotEqual(done.stderr.strip(), "")
        return done

    def copilot_lines(self, *args):
        done = self.draft("copilot", "unattended", *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def test_claude_bash_rule_uses_forward_slashes_and_python(self):
        self.assert_drafts(["claude-bash", WINDOWS_DIR, "preflight.py"], CLAUDE_BASH)

    def test_claude_powershell_rule_uses_the_same_path(self):
        self.assert_drafts(["claude-powershell", WINDOWS_DIR, "preflight.py"], CLAUDE_POWERSHELL)

    def test_codex_rule_is_a_prefix_rule_over_interpreter_and_path(self):
        self.assert_drafts(["codex", WINDOWS_DIR, "preflight.py"], CODEX)

    def test_forward_slash_base_directory_gives_the_same_rule(self):
        self.assert_drafts(["claude-bash", WINDOWS_DIR.replace("\\", "/"), "preflight.py"], CLAUDE_BASH)

    def test_trailing_separator_is_not_doubled(self):
        self.assert_drafts(["claude-bash", WINDOWS_DIR + "\\", "preflight.py"], CLAUDE_BASH)

    def test_path_with_a_space_is_quoted_in_the_claude_bash_rule(self):
        self.assert_drafts(["claude-bash", SPACED_DIR, "preflight.py"], f'Bash(python "{SPACED_PATH}":*)\n')

    def test_path_with_a_space_is_quoted_in_the_claude_powershell_rule(self):
        self.assert_drafts(["claude-powershell", SPACED_DIR, "preflight.py"], f'PowerShell(python "{SPACED_PATH}":*)\n')

    def test_path_with_a_space_is_one_codex_pattern_element(self):
        self.assert_drafts(
            ["codex", SPACED_DIR, "preflight.py"],
            f'prefix_rule(pattern=["python", "{SPACED_PATH}"], decision="allow")\n',
        )

    def test_posix_base_directory_uses_python3(self):
        self.assert_drafts(
            ["claude-bash", POSIX_DIR, "preflight.py"],
            "Bash(python3 /home/dev/.claude/skills/run-preflight/scripts/preflight.py:*)\n",
        )

    def test_several_scripts_give_their_rule_pairs_in_the_order_given(self):
        scripts = "C:/Users/dev/.claude/skills/run-preflight/scripts"
        self.assert_drafts(
            ["claude-bash", WINDOWS_DIR, "preflight.py", "ci-branch-check.py", "secret-backend.py"],
            f'Bash(python {scripts}/preflight.py:*)\nBash(python "{scripts}/preflight.py":*)\n'
            f'Bash(python {scripts}/ci-branch-check.py:*)\nBash(python "{scripts}/ci-branch-check.py":*)\n'
            f'Bash(python {scripts}/secret-backend.py:*)\nBash(python "{scripts}/secret-backend.py":*)\n',
        )

    def test_no_script_is_refused(self):
        self.assert_refused(["claude-bash", WINDOWS_DIR])

    def test_unknown_rule_form_prints_the_usage(self):
        done = self.assert_refused(["claude-fish", WINDOWS_DIR, "preflight.py"])
        self.assertIn("usage", done.stderr.lower())

    def test_script_given_as_a_path_is_refused(self):
        self.assert_refused(["claude-bash", WINDOWS_DIR, "..\\preflight.py"])

    def test_script_that_is_not_python_is_refused(self):
        self.assert_refused(["claude-bash", WINDOWS_DIR, "preflight.sh"])

    def test_secret_scripts_get_no_rule_and_nothing_is_printed(self):
        for form, script in (
            ("claude-bash", "secret-run.py"),
            ("claude-powershell", "secret_win.py"),
            ("codex", "secret-store.py"),
            ("claude-bash", "Secret-Run.py"),
        ):
            with self.subTest(form=form, script=script):
                # A good script first: no partial output before the refusal.
                self.assert_refused([form, WINDOWS_DIR, "preflight.py", script])

    def test_unattended_copilot_lead_on_windows_gets_the_python_rule_then_an_add_dir_per_directory_in_order(self):
        lines = self.copilot_lines(WINDOWS_DIR, OTHER_DIR, "--run-dir", RUN_DIR)
        self.assertEqual(
            lines[:4],
            ["shell(python)", f"--add-dir {WINDOWS_DIR}", f"--add-dir {OTHER_DIR}", f"--add-dir {RUN_DIR}"],
        )

    def test_unattended_copilot_lead_off_windows_gets_the_python3_rule(self):
        lines = self.copilot_lines(POSIX_DIR, "--run-dir", POSIX_RUN_DIR)
        self.assertEqual(lines[:3], ["shell(python3)", f"--add-dir {POSIX_DIR}", f"--add-dir {POSIX_RUN_DIR}"])

    def test_every_warning_follows_the_add_dir_lines_and_the_python_warning_comes_first(self):
        lines = self.copilot_lines(WINDOWS_DIR, "--run-dir", RUN_DIR)
        self.assertEqual([line[:6] for line in lines[3:]], ["WARN  "] * 3, lines)
        self.assertIn("shell(python)", lines[3])

    def test_each_add_dir_directory_gets_one_warning_naming_it(self):
        lines = self.copilot_lines(WINDOWS_DIR, OTHER_DIR, "--run-dir", RUN_DIR)
        for directory in (WINDOWS_DIR, OTHER_DIR, RUN_DIR):
            with self.subTest(directory=directory):
                named = [line for line in lines if line.startswith("WARN  ") and directory in line]
                self.assertEqual(len(named), 1, lines)
                self.assertIn("write", named[0])

    def test_a_directory_with_a_space_is_quoted_in_its_add_dir_line_and_named_in_its_warning(self):
        lines = self.copilot_lines(SPACED_DIR, "--run-dir", SPACED_RUN_DIR)
        self.assertEqual(lines[1:3], [f'--add-dir "{SPACED_DIR}"', f'--add-dir "{SPACED_RUN_DIR}"'])
        for directory in (SPACED_DIR, SPACED_RUN_DIR):
            with self.subTest(directory=directory):
                self.assertEqual(len([line for line in lines if line.startswith("WARN  ") and directory in line]), 1)

    def test_a_trailing_separator_is_dropped_from_the_add_dir_line(self):
        lines = self.copilot_lines(WINDOWS_DIR + "\\", "--run-dir", POSIX_RUN_DIR + "/")
        self.assertEqual(lines[1:3], [f"--add-dir {WINDOWS_DIR}", f"--add-dir {POSIX_RUN_DIR}"])

    def test_a_bare_drive_root_keeps_its_separator(self):
        lines = self.copilot_lines(WINDOWS_DIR, "--run-dir", "C:\\")
        self.assertEqual(lines[1:3], [f"--add-dir {WINDOWS_DIR}", "--add-dir C:\\"])

    def test_a_directory_given_twice_is_printed_and_warned_about_once(self):
        lines = self.copilot_lines(WINDOWS_DIR, WINDOWS_DIR + "\\", OTHER_DIR, "--run-dir", WINDOWS_DIR + "/")
        self.assertEqual(lines[:3], ["shell(python)", f"--add-dir {WINDOWS_DIR}", f"--add-dir {OTHER_DIR}"])
        self.assertEqual(len([line for line in lines if line.startswith("--add-dir")]), 2)
        self.assertEqual(len([line for line in lines if line.startswith("WARN  ")]), 3, lines)

    def test_flags_may_come_before_the_skill_directories(self):
        lines = self.copilot_lines("--secrets", "--run-dir", RUN_DIR, WINDOWS_DIR)
        self.assertEqual(lines[:3], ["shell(python)", f"--add-dir {WINDOWS_DIR}", f"--add-dir {RUN_DIR}"])

    def test_run_with_secrets_adds_one_more_copilot_warning_last(self):
        plain = self.copilot_lines(WINDOWS_DIR, "--run-dir", RUN_DIR)
        secret = self.copilot_lines(WINDOWS_DIR, "--run-dir", RUN_DIR, "--secrets")
        self.assertEqual(secret[:-1], plain)
        self.assertEqual(secret[-1][:6], "WARN  ")
        self.assertIn("secret", secret[-1])

    def test_attended_copilot_lead_gets_no_rule(self):
        done = self.draft("copilot", "attended", WINDOWS_DIR)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")

    def test_attended_copilot_lead_ignores_secrets_but_refuses_a_run_dir(self):
        done = self.draft("copilot", "attended", WINDOWS_DIR, "--secrets")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assert_refused(["copilot", "attended", WINDOWS_DIR, "--run-dir", RUN_DIR])

    def test_bad_copilot_input_is_refused_with_the_copilot_usage(self):
        for args in (
            ("sometimes", WINDOWS_DIR),
            ("unattended",),
            ("unattended", WINDOWS_DIR),
            ("unattended", WINDOWS_DIR, "--run-dir"),
            ("unattended", WINDOWS_DIR, "--run-dir", "--secrets"),
            ("unattended", "--run-dir", RUN_DIR),
            ("unattended", WINDOWS_DIR, "--run-dir", RUN_DIR, "--secret"),
            ("unattended", WINDOWS_DIR + "\nx", "--run-dir", RUN_DIR),
            ("unattended", WINDOWS_DIR + "\tx", "--run-dir", RUN_DIR),
            ("unattended", 'C:\\a"b', "--run-dir", RUN_DIR),
            ("unattended", WINDOWS_DIR, "--run-dir", "C:\\$HOME"),
            ("unattended", WINDOWS_DIR, "--run-dir", "C:\\`id`"),
        ):
            with self.subTest(args=args):
                done = self.assert_refused(["copilot", *args])
                self.assertIn("copilot", done.stderr)


if __name__ == "__main__":
    unittest.main()
