"""Which driver the agent-teammates scripts pick: the admiral driver inside a ship, drivers/<HARNESS> elsewhere."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, SHIP, WorldCase

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #299, #303, #304, #305")

LAUNCH = SCRIPTS / "launch-teammate.py"
RETASK = SCRIPTS / "retask.py"
CLOSE = SCRIPTS / "close-teammate.py"

OK = 0
SEND_IS_A_TOOL = 4


class SelectionCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.register("alpha")
        self.msg = self.w.message()

    def retask(self, **kw):
        return self.w.run(RETASK, self.w.team, "alpha", self.msg, **kw)

    def sent_through_admiral(self):
        return [a for a in self.w.admiral() if a[:3] == ["crew", "send", "alpha"]]

    def assertAdmiral(self, done):
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(len(self.sent_through_admiral()), 1, self.w.admiral())

    def assertNotAdmiral(self, done):
        self.assertEqual(done.code, SEND_IS_A_TOOL, done.text)
        self.assertEqual(self.w.admiral(), [])


class TestInsideAdmiral(SelectionCase):
    def test_ship_in_the_callers_environment_selects_the_admiral_driver(self):
        self.assertAdmiral(self.retask())

    def test_ship_in_team_env_alone_selects_it(self):
        self.w.write_team_env(extra=[f"ADMIRAL_SHIP={SHIP}"])
        self.assertAdmiral(self.retask(ship=None))

    def test_harness_from_the_callers_environment_is_ignored(self):
        self.w.write_team_env(harness=None)
        self.assertAdmiral(self.retask(HARNESS="copilot"))


class TestOutsideAdmiral(SelectionCase):
    def test_unset_ship_selects_the_harness_driver(self):
        self.assertNotAdmiral(self.retask(ship=None))

    def test_empty_ship_in_the_environment_selects_the_harness_driver(self):
        self.assertNotAdmiral(self.retask(ship=""))

    def test_empty_ship_in_team_env_selects_the_harness_driver(self):
        self.w.write_team_env(extra=["ADMIRAL_SHIP="])
        self.assertNotAdmiral(self.retask(ship=None))

    def test_launch_starts_a_background_claude_session(self):
        self.w.prompt("beta")
        done = self.w.run(LAUNCH, "--role", "test-writer", self.w.team, "beta", self.w.work, ship=None)
        self.assertEqual(done.code, OK, done.text)
        self.assertIn("fake-claude-id", done.out)
        (bg,) = [c["argv"] for c in self.w.calls("claude") if "--bg" in c["argv"]]
        self.assertEqual(bg[bg.index("-n") : bg.index("-n") + 2], ["-n", "beta"])
        self.assertEqual(self.w.admiral(), [])

    def test_close_stops_the_session_through_claude(self):
        done = self.w.run(CLOSE, self.w.team, "alpha", ship=None)
        self.assertEqual(done.code, OK, done.text)
        self.assertIn(["stop", "alpha"], [c["argv"] for c in self.w.calls("claude")])
        self.assertEqual(self.w.admiral(), [])


class TestOtherHarnessesInsideAdmiral(SelectionCase):
    """Inside a ship every HARNESS goes through Admiral, except codex and copilot under ADMIRAL_AUTOPILOT=1."""

    def test_codex_selects_the_admiral_driver(self):
        self.w.write_team_env(harness="codex", extra=[f"ADMIRAL_SHIP={SHIP}"])
        self.assertAdmiral(self.retask())

    def forget_admiral_calls(self):
        (self.w.ctl / "admiral.log").unlink(missing_ok=True)

    def test_codex_outside_a_ship_keeps_its_own_driver(self):
        self.w.write_team_env(harness="codex")
        self.assertAdmiral(self.retask())  # inside the ship the same team goes through Admiral
        self.forget_admiral_calls()
        done = self.retask(ship=None)
        self.assertNotEqual(done.code, OK)
        self.assertIn("codex", done.text.lower())
        self.assertEqual(self.w.admiral(), [])

    def test_autopilot_keeps_the_harness_driver_for_codex(self):
        self.w.write_team_env(harness="codex")
        self.assertAdmiral(self.retask())  # without autopilot the same team goes through Admiral
        self.forget_admiral_calls()
        done = self.retask(ADMIRAL_AUTOPILOT="1")
        # the harness driver has no session for alpha, which is how the choice shows
        self.assertNotEqual(done.code, OK)
        self.assertIn("codex", done.text.lower())
        self.assertEqual(self.w.admiral(), [])


if __name__ == "__main__":
    unittest.main()
