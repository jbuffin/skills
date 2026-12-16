"""A misplaced, extra or unknown argument is refused rather than ignored."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, SCRIPTS, WorldCase

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #299, #303, #304, #305")

WATCH = SCRIPTS / "watch-teammates.py"

BAD_CALL = 5


class ArgumentCase(WorldCase):
    def assertUsage(self, script, *args, **kw):
        done = self.w.run(script, *args, ship=None, timeout=15, **kw)
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertTrue(done.out.startswith("usage:"), done.text)

    def claude_calls(self):
        return [c["argv"] for c in self.w.calls("claude")]


class TestWatch(ArgumentCase):
    def test_anything_but_the_flag_then_one_team_dir_is_refused(self):
        team = self.w.team
        for args in (
            (team, "--until-event"),
            (team, "bogus"),
            ("--bogus",),
            ("nosuchdir",),
            ("--until-event", "²", team),
        ):
            with self.subTest(args=args):
                self.assertUsage(WATCH, *args, cwd=self.w.root)
        self.assertFalse((self.w.root / "--bogus").exists())


class TestExtraArguments(ArgumentCase):
    def setUp(self):
        super().setUp()
        self.w.register("a")
        self.w.register("b")

    def test_retasked_takes_one_name(self):
        self.assertUsage(SCRIPTS / "retasked.py", self.w.team, "a", "b")
        self.assertEqual(len(self.w.registry()), 2)

    def test_retask_takes_one_message(self):
        self.assertUsage(SCRIPTS / "retask.py", self.w.team, "a", self.w.message(), "more.md")

    def test_teammate_tail_takes_one_count(self):
        for extra in (("8", "more"), ("b",)):
            with self.subTest(extra=extra):
                self.assertUsage(SCRIPTS / "teammate-tail.py", self.w.team, "a", *extra)

    def test_the_tail_operation_takes_a_number(self):
        self.assertUsage(CLAUDE_DRIVER / "tail.py", self.w.team, "a", "a", "all")

    def test_a_flag_after_the_prompt_file_is_refused(self):
        self.w.write_team_env()
        prompt = self.w.prompt("rev")
        launch = SCRIPTS / "launch-teammate.py"
        self.assertUsage(launch, "--role", "reviewer", self.w.team, "rev", self.w.work, prompt, "--read-only")
        self.assertEqual(self.claude_calls(), [])

    def test_the_launch_operation_takes_0_or_1_for_read_only(self):
        args = (self.w.team, "rev", self.w.work, "haiku", self.w.prompt("rev"), "true")
        self.assertUsage(CLAUDE_DRIVER / "launch.py", *args)
        self.assertEqual(self.claude_calls(), [])

    def test_evidence_does_not_drop_a_command_after_an_empty_argument(self):
        (self.w.team / "prompts" / "a.proof").write_text("check true\n")
        self.assertUsage(SCRIPTS / "evidence.py", self.w.team, "a", "check", "", "--", "false")

    def test_verify_report_refuses_a_misplaced_or_empty_workdir(self):
        verify = SCRIPTS / "verify-report.py"
        for extra in (("--workdir",), ("--workdir", ""), ("build", "--workdir", self.w.work)):
            with self.subTest(extra=extra):
                self.assertUsage(verify, self.w.team, "a", *extra)


class TestUnicodeDigits(ArgumentCase):
    def test_a_registry_time_that_is_not_ascii_digits_is_ignored(self):
        self.w.register("a", epoch="²")
        done = self.w.run(SCRIPTS / "verify-report.py", self.w.team, "a", ship=None)
        self.assertIn("verdict: unverified", done.out.splitlines(), done.text)


if __name__ == "__main__":
    unittest.main()
