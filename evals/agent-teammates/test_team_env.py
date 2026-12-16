"""Names and labels the scripts accept, and how they read team.env values."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #299, #303, #304, #305")

LAUNCH = SCRIPTS / "launch-teammate.py"
EVIDENCE = SCRIPTS / "evidence.py"

BAD_CALL = 5


class LaunchCase(WorldCase):
    def launch(self, name, role="reviewer"):
        self.w.prompt(name)
        return self.w.run(LAUNCH, "--role", role, self.w.team, name, self.w.work, ship=None)

    def bg_calls(self):
        return [c["argv"] for c in self.w.calls("claude") if "--bg" in c["argv"]]

    def assertRefused(self, done):
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertEqual(self.bg_calls(), [])
        self.assertEqual(self.w.registry(), [])


class TestNames(LaunchCase):
    def test_a_name_with_a_newline_is_refused(self):
        for bad in ("impl\n", "x\nvictim"):
            with self.subTest(name=bad):
                self.assertRefused(self.launch(bad))

    def test_an_evidence_label_with_a_trailing_newline_is_refused(self):
        done = self.w.run(EVIDENCE, self.w.team, "impl", "build\n", "--", sys.executable, "-c", "pass")
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertEqual(list(self.w.team.glob("reports/impl-evidence/*")), [])


class TestTeamEnvValues(LaunchCase):
    def model_of(self, line):
        """The --model a reviewer launch passes with `line` as its MODEL_REVIEWER."""
        self.w.write_team_env(extra=[line])
        done = self.launch("rev")
        self.assertEqual(done.code, 0, done.text)
        (argv,) = self.bg_calls()
        return argv[argv.index("--model") + 1]

    def test_a_value_that_is_only_a_comment_is_empty(self):
        self.w.write_team_env(extra=["MODEL_REVIEWER=   # set from the profile"])
        done = self.launch("rev")
        self.assertRefused(done)
        self.assertIn("MODEL_REVIEWER", done.out)

    def test_a_comment_after_a_quoted_value_leaves_the_value_unquoted(self):
        self.assertEqual(self.model_of('MODEL_REVIEWER="haiku" # cheap'), "haiku")

    def test_a_hash_inside_quotes_is_part_of_the_value(self):
        self.assertEqual(self.model_of('MODEL_REVIEWER="a # b"'), "a # b")

    def test_a_hash_inside_a_word_is_part_of_the_value(self):
        self.assertEqual(self.model_of("MODEL_REVIEWER=x#y"), "x#y")


if __name__ == "__main__":
    unittest.main()
