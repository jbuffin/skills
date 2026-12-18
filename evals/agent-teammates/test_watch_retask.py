"""A re-task starts a new turn, so the watchdog's BLOCKED and STALL repeat limits start over for it."""

import time

from admiral_world import SCRIPTS, WorldCase, boat, rfc3339

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #303, #304, #305")

WATCH = SCRIPTS / "watch-teammates.py"
RETASK = SCRIPTS / "retask.py"
# far past any bounded run: only a run that would never end gets here
RUNAWAY = 40
# a --stream run polls without pausing, so this lets it outlive the re-task yet ends the red case in seconds
STREAM_LIMIT = 200
RECENT = 60
PAST_REPEAT = 700
QUIET = 1200


class RetaskCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.fake_sleep(RUNAWAY)
        self.w.register("alpha")

    def seed_state(self, *lines):
        (self.w.team / ".watch-state").write_text("".join(f"{line}\n" for line in lines))

    def alerted(self, event, seconds_ago=RECENT):
        return f"alert alpha:{event} {int(time.time()) - seconds_ago}"

    def retask(self):
        done = self.w.run(RETASK, self.w.team, "alpha", self.w.message())
        self.assertEqual(done.code, 0, done.text)

    def watch(self, polls):
        done = self.w.run(WATCH, "--until-event", polls, self.w.team, cwd=self.w.root)
        self.assertEqual(done.code, 0, done.text)
        return done.out.splitlines()


class TestBlocked(RetaskCase):
    def setUp(self):
        super().setUp()
        self.w.boats(boat("alpha", "idle"))

    def test_a_retasked_turn_alerts_blocked_despite_a_recent_alert(self):
        self.seed_state(self.alerted("BLOCKED"))
        self.retask()
        self.assertEqual(self.watch(2), ["BLOCKED alpha alpha"])

    def test_without_a_retask_the_ten_minute_limit_holds(self):
        self.seed_state(self.alerted("BLOCKED"))
        self.assertEqual(self.watch(2), ["WATCH timeout 2"])

    def test_the_blocked_count_a_watch_recorded_starts_over_after_a_retask(self):
        self.assertEqual(self.watch(2), ["BLOCKED alpha alpha"])
        self.retask()
        self.assertEqual(self.watch(1), ["WATCH timeout 1"])

    def test_one_blocked_poll_after_a_retask_is_not_enough(self):
        self.seed_state("blocked alpha 5", self.alerted("BLOCKED", PAST_REPEAT))
        self.retask()
        self.assertEqual(self.watch(1), ["WATCH timeout 1"])


class TestStall(RetaskCase):
    def setUp(self):
        super().setUp()
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time() - QUIET)))

    def test_a_retasked_turn_alerts_stall_despite_a_recent_alert(self):
        self.seed_state(self.alerted("STALL"))
        self.retask()
        (line,) = self.watch(1)
        self.assertTrue(line.startswith("STALL alpha alpha "), line)

    def test_without_a_retask_the_ten_minute_limit_holds(self):
        self.seed_state(self.alerted("STALL"))
        self.assertEqual(self.watch(1), ["WATCH timeout 1"])


class TestStream(RetaskCase):
    def test_a_running_watcher_alerts_blocked_again_after_a_retask(self):
        self.w.fake_sleep(STREAM_LIMIT)
        self.w.boats(boat("alpha", "idle"))
        run = self.w.start(WATCH, "--stream", self.w.team)
        self.addCleanup(run.stop)
        self.assertEqual(run.next_line(), "BLOCKED alpha alpha", "--stream printed no first BLOCKED")
        # the alert and the re-task are stamped in whole seconds; keep them apart
        time.sleep(1.1)
        self.retask()
        self.assertEqual(run.next_line(), "BLOCKED alpha alpha", run.lines)


if __name__ == "__main__":
    import unittest

    unittest.main()
