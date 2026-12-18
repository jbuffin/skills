"""A launch or re-task from a caller inside a Codex Windows sandbox is refused with NO_BG before any harness runs."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

LAUNCH = SCRIPTS / "launch-teammate.py"
RETASK = SCRIPTS / "retask.py"
NO_BG = 2
FACTS = "TEAMMATE_TOKEN_FACTS"
THREAD = "0b8f7c52-6a1e-4d3b-9c40-2f6e1a7d5b93"
MODEL = "gpt-5.5"

# app_container, restricted: what the token of a process in each Codex sandbox level reads
MXC = "app_container=1,restricted=0"
RESTRICTED = "app_container=0,restricted=1"
UNSANDBOXED = "app_container=0,restricted=0"

# the faked platform can't stand in there: the runner refuses a turn's breakaway, and a plain .cmd fake isn't run
needs_faked_windows = unittest.skipIf(sys.platform == "win32", "a real Windows runner refuses every breakaway")


def refused(done):
    return [ln for ln in (done.out + done.err).splitlines() if ln.startswith("NO_BG:")]


class Case(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")

    def launch(self, facts, harness="codex", name="impl", ship=None, **env):
        self.w.write_team_env(harness=harness)
        if facts is not None:
            env[FACTS] = facts
        args = ("--model", MODEL, self.w.team, name, self.w.work, self.w.prompt(name))
        return self.w.run(LAUNCH, *args, ship=ship, **env)

    def assert_refused(self, done):
        self.assertEqual(done.code, NO_BG, done.text)
        self.assertEqual(len(refused(done)), 1, done.text)
        self.assertEqual(self.w.registry(), [])


@needs_faked_windows
class TestLaunchFromASandbox(Case):
    def test_each_kind_of_sandboxed_token_is_refused_before_codex_runs(self):
        for kind, facts in {"app container": MXC, "restricted token": RESTRICTED}.items():
            with self.subTest(kind):
                self.assert_refused(self.launch(facts, name=kind.split()[0]))
                self.assertEqual(self.w.calls("codex"), [])

    def test_another_harness_is_refused_the_same_way(self):
        self.assert_refused(self.launch(RESTRICTED, harness="copilot"))
        self.assertEqual(self.w.calls("copilot"), [])

    def test_an_unsandboxed_caller_starts_the_teammate(self):
        done = self.launch(UNSANDBOXED)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(refused(done), [])
        self.assertEqual([row[0] for row in self.w.registry()], ["impl"])
        self.assertTrue(self.w.wait_for(self.w.ctl / "codex.finished"))

    def test_a_start_that_fails_for_another_reason_still_exits_1(self):
        self.w.ctl_write("codex.mode", "silent")
        done = self.launch(UNSANDBOXED)
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(refused(done), [])
        self.assertEqual(self.w.registry(), [])

    def test_inside_an_admiral_ship_the_host_driver_is_never_refused(self):
        done = self.launch(RESTRICTED, ship="dock")
        self.assertNotEqual(done.code, NO_BG, done.text)
        self.assertEqual(refused(done), [])
        self.assertEqual(self.w.calls("codex"), [])
        self.assertEqual(len(self.w.crew_calls("launch")), 1)


@needs_faked_windows
class TestLaunchElsewhere(WorldCase):
    def test_a_caller_that_is_not_on_windows_is_never_refused(self):
        self.w.write_team_env(harness="codex")
        args = ("--model", MODEL, self.w.team, "impl", self.w.work, self.w.prompt("impl"))
        done = self.w.run(LAUNCH, *args, ship=None, **{FACTS: RESTRICTED})
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(refused(done), [])


@needs_faked_windows
class TestRetaskFromASandbox(Case):
    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness="codex")
        self.w.register("impl", THREAD)
        events, errlog = self.w.team / "codex-impl.1.events", self.w.team / "codex-impl.1.err"
        events.write_text("")
        errlog.write_text("")
        session = {
            "name": "impl",
            "thread": THREAD,
            "pid": 0,
            "pgid": 0,
            "model": MODEL,
            "effort": "",
            "ro": False,
            "workdir": str(self.w.work),
            "events": str(events),
            "errlog": str(errlog),
            "cxhome": str(self.w.home / ".codex"),
            "stopped": False,
        }
        (self.w.team / f"codex-{THREAD}.state").write_text(json.dumps(session) + "\n")

    def retask(self, facts):
        return self.w.run(RETASK, self.w.team, "impl", self.w.message(), ship=None, **{FACTS: facts})

    def assert_refused_unsent(self, facts):
        done = self.retask(facts)
        self.assertEqual(done.code, NO_BG, done.text)
        self.assertEqual(len(refused(done)), 1, done.text)
        self.assertEqual(self.w.calls("codex"), [])

    def test_an_app_container_is_refused_before_codex_is_sent_anything(self):
        self.assert_refused_unsent(MXC)

    def test_a_restricted_token_is_refused_before_codex_is_sent_anything(self):
        self.assert_refused_unsent(RESTRICTED)

    def test_an_unsandboxed_caller_sends_the_message(self):
        done = self.retask(UNSANDBOXED)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(refused(done), [])
        self.assertTrue(self.w.wait_for(self.w.ctl / "codex.finished"))
        self.assertEqual([c["argv"][:2] for c in self.w.calls("codex")], [["exec", "resume"]])


if __name__ == "__main__":
    unittest.main()
