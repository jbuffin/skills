"""A Claude teammate the daemon retired: status reports it, the watchdog says GONE, retask resumes it."""

import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, SCRIPTS, WorldCase

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #303, #304, #305")

LAUNCH = SCRIPTS / "launch-teammate.py"
WATCH = SCRIPTS / "watch-teammates.py"
RETASK = SCRIPTS / "retask.py"
STATUS = CLAUDE_DRIVER / "status.py"
RESUME = CLAUDE_DRIVER / "resume.py"

SESSION = "fake-claude-id"
STRAY = "stray-session"
SEND_IS_A_TOOL = 4


def full_id(session_id):
    return f"{hashlib.md5(session_id.encode()).hexdigest()[:8]}-475c-4983-ad03-c61eaef93b67"


def session(state, name="alpha", session_id=SESSION):
    return {"id": session_id, "sessionId": full_id(session_id), "name": name, "state": state, "status": "idle"}


class RetiredCase(WorldCase):
    def listings(self, live=(), every=None):
        """What `claude agents --json` lists, and `--all` (the live ones plus the retired, unless given)."""
        self.w.ctl_write("claude-agents.json", json.dumps(list(live)))
        self.w.ctl_write("claude-agents-all.json", json.dumps(list(live if every is None else every)))

    def retire(self, name="alpha"):
        self.listings(every=[session("done", name)])

    def status(self):
        done = self.w.run(STATUS, self.w.team, ship=None)
        self.assertEqual(done.code, 0, done.text)
        return [line.split() for line in done.out.splitlines()]


class TestStatus(RetiredCase):
    def test_a_session_only_the_all_listing_has_is_retired(self):
        self.w.register("alpha", session_id=SESSION)
        self.retire()
        self.assertEqual([row[:3] for row in self.status()], [[SESSION, "idle", "retired"]])

    def test_a_session_only_the_all_listing_has_keeps_a_state_other_than_done(self):
        self.w.register("alpha", session_id=SESSION)
        for state in ("stopped", "failed"):
            with self.subTest(state=state):
                self.listings(every=[session(state)])
                self.assertEqual([row[:3] for row in self.status()], [[SESSION, "idle", state]])

    def test_a_session_in_both_listings_keeps_its_state(self):
        self.w.register("alpha", session_id=SESSION)
        self.listings(live=[session("working")])
        self.assertEqual([row[:3] for row in self.status()], [[SESSION, "idle", "working"]])

    def test_each_session_is_judged_on_its_own(self):
        self.w.register("alpha", session_id="s-live")
        self.w.register("beta", session_id="s-gone")
        self.listings(
            live=[session("done", "alpha", "s-live")],
            every=[session("done", "alpha", "s-live"), session("done", "beta", "s-gone")],
        )
        self.assertEqual({row[0]: row[2] for row in self.status()}, {"s-live": "done", "s-gone": "retired"})

    def test_a_listing_that_cannot_be_read_leaves_retired_unknown(self):
        self.w.register("alpha", session_id=SESSION)
        self.retire()
        for rc_file in ("claude-agents.rc", "claude-agents-all.rc"):
            with self.subTest(failing=rc_file):
                self.w.ctl_write(rc_file, "1")
                done = self.w.run(STATUS, self.w.team, ship=None)
                self.assertEqual((done.code, done.out), (3, ""), done.text)
                self.w.ctl_write(rc_file, "0")


class TestWatchdog(RetiredCase):
    def setUp(self):
        super().setUp()
        self.w.register("alpha", session_id=SESSION)

    def watch(self, polls=1):
        """The events of a bounded run, without the DONE a new marker prints and the closing timeout line."""
        done = self.w.run(WATCH, "--until-event", polls, self.w.team, ship=None, cwd=self.w.root)
        self.assertEqual(done.code, 0, done.text)
        # a fresh run for the next case; --until-event keeps its alert times in this file
        (self.w.team / ".watch-state").unlink(missing_ok=True)
        return [ln for ln in done.out.splitlines() if not ln.startswith(("DONE", "WATCH timeout"))]

    def report(self):
        (self.w.team / "reports" / "alpha.done").touch()

    def test_a_retired_teammate_is_gone(self):
        self.retire()
        self.assertEqual(self.watch(), [f"GONE alpha {SESSION} retired"])

    def test_every_gone_state_fires_even_with_a_fresh_done_marker(self):
        self.report()
        for state in ("retired", "stopped", "failed", "missing"):
            with self.subTest(state=state):
                if state == "retired":
                    self.retire()
                elif state == "missing":
                    self.listings()
                else:
                    self.listings(every=[session(state)])
                self.assertEqual(self.watch(), [f"GONE alpha {SESSION} {state}"])

    def test_a_live_idle_session_is_blocked_after_two_polls_and_never_gone(self):
        self.w.fake_sleep(100)
        self.listings(live=[session("done")])
        self.assertEqual(self.watch(polls=3), [f"BLOCKED alpha {SESSION}"])

    def test_a_fresh_marker_still_hides_blocked(self):
        self.w.fake_sleep(100)
        self.report()
        self.listings(live=[session("done")])
        self.assertEqual(self.watch(polls=3), [])


class TestRetask(RetiredCase):
    def setUp(self):
        super().setUp()
        self.w.prompt("alpha")

    def launch(self, *flags):
        done = self.w.run(LAUNCH, *flags, self.w.team, "alpha", self.w.work, ship=None)
        self.assertEqual(done.code, 0, done.text)
        (launched,) = [c for c in self.w.calls("claude") if "--bg" in c["argv"]]
        return launched["argv"]

    def retask(self):
        return self.w.run(RETASK, self.w.team, "alpha", self.w.message(), ship=None, RESUME_POLL="0", RESUME_WAIT="0")

    def backgrounds(self):
        return [c for c in self.w.calls("claude") if "--bg" in c["argv"]]

    def resumes(self):
        return [c for c in self.w.calls("claude") if "--resume" in c["argv"]]

    def resumed(self):
        """The one `claude --bg --resume` call after a retask on a retired teammate that exited 0."""
        done = self.retask()
        self.assertEqual(done.code, 0, done.text)
        (call,) = self.resumes()
        return call

    @staticmethod
    def values(argv, flag):
        """The tokens after `flag` up to the next flag (the prompt, last, excluded), or None when argv lacks it."""
        if flag not in argv:
            return None
        out = []
        for token in argv[argv.index(flag) + 1 : -1]:
            if token.startswith("--"):
                break
            out.append(token)
        return out

    def test_a_retired_teammate_is_resumed_in_its_workdir_and_recorded(self):
        self.launch("--role", "reviewer")
        self.retire()
        before = self.w.registry()
        msg = self.w.message()
        call = self.resumed()
        argv = call["argv"]
        self.assertEqual(argv[: argv.index("--resume") + 2][-3:], ["--bg", "--resume", full_id(SESSION)], argv)
        self.assertTrue(any(str(msg) in token for token in argv), argv)
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.w.work))
        rows = self.w.registry()
        self.assertEqual(len(rows), len(before) + 1, rows)
        self.assertEqual(rows[-1][:2], ["alpha", SESSION])
        self.assertEqual(rows[-1][4:], before[-1][4:])
        self.assertGreaterEqual(int(rows[-1][2]), int(before[-1][2]))

    def test_a_failed_resume_exits_non_zero_and_records_nothing(self):
        self.launch("--role", "reviewer")
        self.retire()
        before = self.w.registry()
        self.w.ctl_write("claude-bg.rc", "1")
        done = self.retask()
        self.assertEqual(len(self.resumes()), 1, self.w.calls("claude"))
        self.assertNotIn(done.code, (0, SEND_IS_A_TOOL), done.text)
        self.assertEqual(self.w.registry(), before)

    def test_a_teammate_that_is_not_retired_keeps_the_send_message_instruction(self):
        self.launch("--role", "reviewer")
        for label, listing in (
            ("live", {"live": [session("working")]}),
            ("stopped", {"every": [session("stopped")]}),
            ("failed", {"every": [session("failed")]}),
            ("missing", {}),
        ):
            with self.subTest(state=label):
                self.listings(**listing)
                before = self.w.registry()
                done = self.retask()
                self.assertEqual(done.code, SEND_IS_A_TOOL, done.text)
                self.assertEqual((self.resumes(), len(self.backgrounds())), ([], 1))
                self.assertEqual(self.w.registry(), before)

    def test_a_teammate_whose_sessions_cannot_be_listed_keeps_the_send_message_instruction(self):
        self.launch("--role", "reviewer")
        self.w.ctl_write("claude-agents.rc", "1")
        done = self.retask()
        self.assertEqual(done.code, SEND_IS_A_TOOL, done.text)
        self.assertEqual((self.resumes(), len(self.backgrounds())), ([], 1))

    def stops(self):
        return [c["argv"] for c in self.w.calls("claude") if c["argv"][:1] == ["stop"]]

    def assert_refused_and_cleaned_up(self, done, before, stray=STRAY):
        self.assertNotIn(done.code, (0, SEND_IS_A_TOOL), done.text)
        self.assertEqual(self.w.registry(), before)
        self.assertEqual(self.stops(), [["stop", stray]] if stray else [])
        self.assertFalse(any(c["argv"][0] == "rm" for c in self.w.calls("claude")))

    def test_a_resume_that_starts_a_different_session_is_refused_and_the_stray_stopped(self):
        self.launch("--role", "reviewer")
        self.retire()
        self.w.ctl_write("claude-resume-unknown", "1")
        before = self.w.registry()
        done = self.retask()
        self.assertEqual(len(self.resumes()), 1, self.w.calls("claude"))
        self.assert_refused_and_cleaned_up(done, before)

    def test_a_resume_that_exits_zero_but_is_not_listed_live_is_refused(self):
        self.launch("--role", "reviewer")
        self.retire()
        self.w.ctl_write("claude-resume-as", "-")
        before = self.w.registry()
        done = self.retask()
        self.assertEqual(len(self.resumes()), 1, self.w.calls("claude"))
        self.assert_refused_and_cleaned_up(done, before, stray=None)

    def test_a_resume_listed_live_under_another_name_is_refused(self):
        self.launch("--role", "reviewer")
        self.retire()
        self.w.ctl_write("claude-resume-as", "someone-else")
        before = self.w.registry()
        done = self.retask()
        self.assert_refused_and_cleaned_up(done, before, stray=None)

    def resume_directly(self):
        return self.w.run(
            RESUME, self.w.team, SESSION, self.w.work, self.w.message(), ship=None, RESUME_POLL="0", RESUME_WAIT="0"
        )

    def test_a_short_id_with_no_all_row_is_not_resumed(self):
        self.launch("--role", "reviewer")
        self.listings(every=[session("done", "alpha", "other-id")])
        done = self.resume_directly()
        self.assertEqual((done.code, self.resumes(), self.stops()), (1, [], []), done.text)

    def test_a_session_id_that_is_not_a_uuid_is_not_resumed(self):
        self.launch("--role", "reviewer")
        self.listings(every=[{**session("done"), "sessionId": "--dangerously-skip-permissions"}])
        done = self.resume_directly()
        self.assertEqual((done.code, self.resumes(), self.stops()), (1, [], []), done.text)

    def test_a_bad_resume_wait_is_refused_naming_the_variable(self):
        self.launch("--role", "reviewer")
        self.retire()
        for key in ("RESUME_WAIT", "RESUME_POLL"):
            with self.subTest(key=key):
                done = self.w.run(
                    RESUME, self.w.team, SESSION, self.w.work, self.w.message(), ship=None, **{key: "nan"}
                )
                self.assertEqual(done.code, 5, done.text)
                self.assertIn(key, done.text)
                self.assertEqual(self.resumes(), [])

    def test_a_short_id_with_two_all_rows_is_not_resumed(self):
        self.launch("--role", "reviewer")
        self.listings(every=[session("done"), {**session("done"), "sessionId": full_id("twin")}])
        done = self.resume_directly()
        self.assertEqual((done.code, self.resumes(), self.stops()), (1, [], []), done.text)

    def test_the_resume_passes_the_launchs_permission_mode_and_model(self):
        launched = self.launch("--model", "haiku")
        self.retire()
        resumed = self.resumed()["argv"]
        for flag in ("--permission-mode", "--model"):
            self.assertIsNotNone(self.values(launched, flag), launched)
            self.assertEqual(self.values(resumed, flag), self.values(launched, flag), resumed)

    def test_the_resume_passes_the_advisor_only_when_the_launch_did(self):
        launched = self.launch("--role", "reviewer")
        self.assertIsNotNone(self.values(launched, "--advisor"), launched)
        self.retire()
        self.assertEqual(self.values(self.resumed()["argv"], "--advisor"), self.values(launched, "--advisor"))

    def test_the_resume_passes_no_advisor_when_the_launch_had_none(self):
        self.w.write_team_env(extra=["ADVISOR=none"])
        launched = self.launch("--role", "reviewer")
        self.assertIsNone(self.values(launched, "--advisor"), launched)
        self.retire()
        self.assertIsNone(self.values(self.resumed()["argv"], "--advisor"))

    def test_the_resume_passes_the_secret_backend_settings_again(self):
        self.w.write_team_env(extra=["SECRET_BACKEND=keychain"])
        launched = self.launch("--role", "reviewer")
        self.assertIsNotNone(self.values(launched, "--settings"), launched)
        self.retire()
        self.assertEqual(self.values(self.resumed()["argv"], "--settings"), self.values(launched, "--settings"))

    def test_the_resume_passes_no_settings_without_a_secret_backend(self):
        launched = self.launch("--role", "reviewer")
        self.assertIsNone(self.values(launched, "--settings"), launched)
        self.retire()
        self.assertIsNone(self.values(self.resumed()["argv"], "--settings"))

    def test_the_resume_keeps_a_read_only_teammate_from_editing(self):
        launched = self.launch("--read-only", "--role", "reviewer")
        denies = self.values(launched, "--disallowedTools")
        self.assertEqual(len(denies or []), 2, launched)
        self.retire()
        self.assertEqual(self.values(self.resumed()["argv"], "--disallowedTools"), denies)

    def test_a_resume_state_that_does_not_say_read_only_refuses_the_resume(self):
        self.launch("--read-only", "--role", "reviewer")
        self.retire()
        state = self.w.team / f"claude-{SESSION}.json"
        before = self.w.registry()
        for label, content in (("no key", {"model": "haiku"}), ("not a bool", {"read_only": "no"})):
            with self.subTest(state=label):
                state.write_text(json.dumps(content), encoding="utf-8")
                done = self.retask()
                self.assertEqual((done.code, self.resumes()), (1, []), done.text)
                self.assertEqual(self.w.registry(), before)

    def test_a_teammate_launched_without_resume_state_is_not_resumed(self):
        self.launch("--role", "reviewer")
        self.retire()
        (self.w.team / f"claude-{SESSION}.json").unlink()
        done = self.retask()
        self.assertEqual((done.code, self.resumes()), (1, []), done.text)

    def test_a_failed_resume_never_exits_with_a_code_retask_gives_a_meaning(self):
        self.launch("--role", "reviewer")
        self.retire()
        for code in ("4", "9"):
            with self.subTest(claude_exit=code):
                self.w.ctl_write("claude-bg.rc", code)
                self.assertEqual(self.retask().code, 1)

    def test_the_resume_of_a_writing_teammate_denies_nothing(self):
        launched = self.launch("--role", "reviewer")
        self.assertIsNone(self.values(launched, "--disallowedTools"), launched)
        self.retire()
        self.assertIsNone(self.values(self.resumed()["argv"], "--disallowedTools"))


if __name__ == "__main__":
    unittest.main()
