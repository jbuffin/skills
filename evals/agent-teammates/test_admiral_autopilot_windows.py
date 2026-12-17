"""On Windows, an autopilot ship refuses Codex and Copilot teammates before Admiral is called."""

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import ADMIRAL_DRIVER, SCRIPTS, WorldCase, boat, rfc3339

AVAILABLE = ADMIRAL_DRIVER / "available.py"
LAUNCH = SCRIPTS / "launch-teammate.py"

OK = 0
REFUSED = 1

# the Admiral issue that lifts the refusal; the reason line names it
UNTIL = "admiral#1152"


class AutopilotCase(WorldCase):
    platform = "win32"

    def setUp(self):
        super().setUp()
        self.w.fake_platform(self.platform)
        # a codex dock, so nothing but the autopilot rule can refuse codex
        config = self.w.home / ".admiral" / "config.json"
        config.parent.mkdir()
        config.write_text(json.dumps({"fleets": {"work": {"codex": {}}}}))

    def assert_reason(self, text, harness):
        self.assertIn(harness, text.lower())
        self.assertIn(UNTIL, text)


class TestAvailableRefusesOnWindowsUnderAutopilot(AutopilotCase):
    def assert_refused(self, harness, **env):
        done = self.w.run(AVAILABLE, self.w.team, TEAMMATE_HARNESS=harness, **env)
        self.assertEqual((done.code, done.err), (REFUSED, ""), done.text)
        self.assertEqual(len(done.out.splitlines()), 1, done.out)
        self.assert_reason(done.out, harness)
        self.assertEqual(self.w.admiral(), [])

    def test_a_codex_teammate(self):
        self.assert_refused("codex", ADMIRAL_AUTOPILOT="1")

    def test_a_copilot_teammate(self):
        self.assert_refused("copilot", ADMIRAL_AUTOPILOT="1")

    def test_autopilot_set_in_team_env(self):
        self.w.write_team_env(extra=["ADMIRAL_AUTOPILOT=1"])
        self.assert_refused("codex")


class TestLaunchRefusesOnWindowsUnderAutopilot(AutopilotCase):
    def assert_refused(self, harness):
        self.w.write_team_env(harness=harness)
        self.w.prompt("alpha")
        # an active boat, so a launch that isn't refused succeeds
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time())))
        done = self.w.run(LAUNCH, "--role", "test-writer", self.w.team, "alpha", self.w.work, ADMIRAL_AUTOPILOT="1")
        self.assertEqual(done.code, REFUSED, done.text)
        self.assert_reason(done.text, harness)
        self.assertEqual(self.w.admiral(), [])
        self.assertEqual(self.w.registry(), [])
        self.assertEqual(self.w.calls(harness), [])

    def test_a_codex_teammate(self):
        self.assert_refused("codex")

    def test_a_copilot_teammate(self):
        self.assert_refused("copilot")


class TestWhatStaysAllowedOnWindows(AutopilotCase):
    def test_a_claude_teammate_is_available_under_autopilot(self):
        done = self.w.run(AVAILABLE, self.w.team, TEAMMATE_HARNESS="claude", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(done.code, OK, done.text)

    def test_a_claude_teammate_launches_under_autopilot(self):
        self.w.prompt("alpha")
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time())))
        done = self.w.run(LAUNCH, "--role", "test-writer", self.w.team, "alpha", self.w.work, ADMIRAL_AUTOPILOT="1")
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(len(self.w.crew_calls("launch")), 1, done.text)

    def test_a_codex_teammate_is_available_without_autopilot(self):
        done = self.w.run(AVAILABLE, self.w.team, TEAMMATE_HARNESS="codex")
        self.assertEqual(done.code, OK, done.text)


class TestAutopilotElsewhere(AutopilotCase):
    # faked, since the native platform on the Windows CI jobs is win32
    platform = "darwin"

    def test_a_codex_teammate_is_left_to_admiral(self):
        done = self.w.run(AVAILABLE, self.w.team, TEAMMATE_HARNESS="codex", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(done.code, OK, done.text)


if __name__ == "__main__":
    unittest.main()
