"""The watchdog's run modes: bounded by default, forever only with --stream."""

import os
import time
import unittest

from admiral_world import PORT_CORE, SCRIPTS, WorldCase, boat, needs_zsh

WATCH = SCRIPTS / "watch-teammates.sh"
# far past the 30-poll cap: only a run that would never end gets here
RUNAWAY = 40
PAST_CAP = 31


@needs_zsh(PORT_CORE)
class WatchCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.fake_sleep(RUNAWAY)

    def sleeps(self):
        return [c["argv"] for c in self.w.calls("sleep")]

    def mark_done(self, mtime=None):
        marker = self.w.team / "reports" / "alpha.done"
        marker.touch()
        if mtime is not None:
            os.utime(marker, (mtime, mtime))

    def state(self):
        return self.w.team / ".watch-state"


class TestDefaultRun(WatchCase):
    def watch(self):
        """The output lines and how many one-minute waits the run took."""
        before = len(self.sleeps())
        done = self.w.run(WATCH, self.w.team, cwd=self.w.root)
        waits = self.sleeps()[before:]
        self.assertLess(len(self.sleeps()), RUNAWAY, f"still polling after {RUNAWAY} waits; expected an exit")
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(waits, [["60"]] * len(waits))
        return done.out.splitlines(), len(waits)

    def test_exits_right_after_the_poll_that_printed_an_event(self):
        self.w.register("alpha")
        working, anchored = [boat("alpha")], [boat("alpha", "anchored")]
        self.w.boats_over_time(working, working, anchored)
        self.assertEqual(self.watch(), (["GONE alpha alpha stopped"], 2))

    def test_exits_after_30_polls_with_no_event(self):
        self.assertEqual(self.watch(), (["WATCH timeout 30"], 29))

    def test_the_next_run_does_not_repeat_an_alert(self):
        self.w.register("alpha")
        self.w.boats(boat("alpha", "anchored"))
        self.assertEqual(self.watch(), (["GONE alpha alpha stopped"], 0))
        self.assertEqual(self.watch(), (["WATCH timeout 30"], 29))


class TestStreamRun(WatchCase):
    def test_keeps_running_after_an_event_and_past_30_polls(self):
        self.w.fake_sleep(100000)
        self.mark_done()
        run = self.w.start(WATCH, "--stream", self.w.team)
        self.addCleanup(run.stop)
        self.assertEqual(run.next_line(), "DONE alpha", "--stream printed no event line")
        deadline = time.time() + 45
        while len(self.sleeps()) < PAST_CAP and run.running() and time.time() < deadline:
            time.sleep(0.05)
        self.assertGreaterEqual(len(self.sleeps()), PAST_CAP, run.lines)
        self.mark_done(time.time() + 5)
        self.assertEqual(run.next_line(), "DONE alpha")
        self.assertTrue(run.running())
        self.assertFalse(self.state().exists())

    def test_with_until_event_is_a_usage_error(self):
        for flags in (["--stream", "--until-event", 5], ["--until-event", 5, "--stream"]):
            with self.subTest(flags=flags):
                (self.w.ctl / "sleep.log").unlink(missing_ok=True)
                done = self.w.run(WATCH, *flags, self.w.team, cwd=self.w.root)
                self.assertLess(len(self.sleeps()), RUNAWAY, "still polling; expected a usage error")
                self.assertEqual(done.code, 5, done.text)
                self.assertIn("usage:", done.out)
                self.assertIn("--stream", done.out)


if __name__ == "__main__":
    unittest.main()
