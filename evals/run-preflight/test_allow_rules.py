"""allow-rules.py drafts the allow rules for each skill script, in the spelling a Windows or POSIX lead types."""

import unittest
from pathlib import Path

from evals.helpers import run_script

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills/engineering/run-preflight/scripts/allow-rules.py"

WINDOWS_DIR = "C:\\Users\\dev\\.claude\\skills\\run-preflight"
SPACED_DIR = "C:\\Users\\a b\\.claude\\skills\\run-preflight"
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
            ["claude-bash", "/home/dev/.claude/skills/run-preflight", "preflight.py"],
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
        done = self.assert_refused(["copilot", WINDOWS_DIR, "preflight.py"])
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


if __name__ == "__main__":
    unittest.main()
