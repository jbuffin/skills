"""A teammate's shell sees the SECRET_BACKEND that team.env records, on launch and after a re-task."""

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, SHIP, WorldCase, boat, rfc3339, split_launch

LAUNCH = SCRIPTS / "launch-teammate.py"
RETASK = SCRIPTS / "retask.py"

BAD_CALL = 5
KEY = "SECRET_BACKEND"
CODEX_SET = "shell_environment_policy.set.SECRET_BACKEND="
# flags that take one value: Admiral puts the prompt right after the last --arg
SINGLE_VALUE = {"--settings", "--permission-mode", "--model", "--advisor", "-c", "-a", "-m"}
SERVICE_TOOLS = ("claude", "codex", "copilot", "admiral")


def codex_value(argv):
    """The SECRET_BACKEND a `-c shell_environment_policy.set.…` pair sets, TOML quotes removed; None without one."""
    flat = [argv[i + 1].replace('"', "") for i, a in enumerate(argv[:-1]) if a == "-c"]
    values = [f.split(CODEX_SET, 1)[1] for f in flat if f.startswith(CODEX_SET)]
    assert len(values) <= 1, argv
    return values[0] if values else None


def settings_value(argv):
    """The SECRET_BACKEND in a `--settings` JSON's env; None without one."""
    found = [json.loads(argv[i + 1]) for i, a in enumerate(argv[:-1]) if a == "--settings"]
    assert len(found) <= 1, argv
    return found[0].get("env", {}).get(KEY) if found else None


def mentions(argv):
    return any(KEY in a for a in argv)


class BackendCase(WorldCase):
    harness = "claude"
    ship = None

    def setUp(self):
        super().setUp()
        self.set_backend("keyctl")
        self.w.prompt("alpha")

    def set_backend(self, value, harness=None):
        line = [] if value is None else [f"SECRET_BACKEND={value}"]
        self.w.write_team_env(harness=harness or self.harness, extra=line)

    def launch(self, *opts, ship=None, **env):
        return self.w.run(LAUNCH, "--role", "test-writer", *opts, self.w.team, "alpha", self.w.work, ship=ship, **env)

    def retask_when_idle(self, tool, count):
        """Re-task once the previous turn has ended; `count` turns of `tool` must then have run in all."""
        self.assertTrue(self.w.wait_finished(tool, count - 1), self.w.calls(tool))
        msg = self.w.message("second job\n")
        done = None
        for _ in range(40):
            done = self.w.run(RETASK, self.w.team, "alpha", msg, ship=self.ship)
            if "still running" not in done.text:
                break
            time.sleep(0.25)
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished(tool, count), self.w.calls(tool))


class TestClaude(BackendCase):
    def bg_argv(self):
        (call,) = [c for c in self.w.calls("claude") if "--bg" in c["argv"]]
        return call["argv"]

    def test_the_background_session_gets_it_in_a_settings_env_flag(self):
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(settings_value(self.bg_argv()), "keyctl")

    def test_a_value_only_in_the_coordinators_environment_is_not_forwarded(self):
        self.set_backend(None)
        done = self.launch(SECRET_BACKEND="pass")
        self.assertEqual(done.code, 0, done.text)
        self.assertFalse(mentions(self.bg_argv()), self.bg_argv())

    def test_an_empty_value_in_team_env_forwards_nothing(self):
        self.set_backend("")
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertFalse(mentions(self.bg_argv()), self.bg_argv())

    def test_a_name_that_is_not_a_secret_backend_exits_5_naming_it_before_any_call(self):
        for value in ("lastpass", "keyctl; touch pwned"):
            with self.subTest(value=value):
                self.set_backend(f'"{value}"')
                done = self.launch()
                self.assertEqual(done.code, BAD_CALL, done.text)
                self.assertIn(value, done.text)
                self.assertEqual([self.w.calls(t) for t in SERVICE_TOOLS], [[]] * len(SERVICE_TOOLS))
                self.assertFalse((self.w.work / "pwned").exists())


class TestCodex(BackendCase):
    harness = "codex"

    def turns(self):
        return [c["argv"] for c in self.w.calls("codex")]

    def test_launch_and_every_resumed_turn_set_it_for_the_shell(self):
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("codex"))
        self.retask_when_idle("codex", 2)
        first, second = self.turns()
        self.assertEqual(first[:1], ["exec"])
        self.assertEqual(second[:2], ["exec", "resume"])
        self.assertEqual([codex_value(first), codex_value(second)], ["keyctl", "keyctl"])

    def test_a_resumed_turn_reads_team_env_again(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("codex"))
        self.set_backend("pass")
        self.retask_when_idle("codex", 2)
        self.assertEqual([codex_value(a) for a in self.turns()], ["keyctl", "pass"])

    def test_a_resumed_turn_drops_it_when_team_env_no_longer_has_one(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("codex"))
        self.set_backend(None)
        self.retask_when_idle("codex", 2)
        self.assertEqual([codex_value(a) for a in self.turns()], ["keyctl", None])

    def test_a_value_only_in_the_coordinators_environment_is_not_forwarded(self):
        self.set_backend(None)
        done = self.launch(SECRET_BACKEND="pass")
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("codex"))
        self.assertFalse(any(mentions(a) for a in self.turns()), self.turns())


    def test_a_re_task_with_a_bad_name_in_team_env_exits_5_before_the_harness_runs(self):
        self.launch()
        self.assertTrue(self.w.wait_finished(self.harness))
        self.set_backend("lastpass")
        done = self.w.run(RETASK, self.w.team, "alpha", self.w.message("second job\n"))
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("lastpass", done.text)
        self.assertEqual(len(self.w.calls(self.harness)), 1)


class TestCopilot(BackendCase):
    harness = "copilot"

    def seen(self):
        return [c["secret_backend"] for c in self.w.calls("copilot")]

    def test_launch_and_every_resumed_turn_run_copilot_with_it_in_the_environment(self):
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("copilot"))
        self.retask_when_idle("copilot", 2)
        self.assertEqual(self.seen(), ["keyctl", "keyctl"])

    def test_team_env_wins_over_the_coordinators_environment(self):
        done = self.launch(SECRET_BACKEND="pass")
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("copilot"))
        self.assertEqual(self.seen(), ["keyctl"])

    def test_a_resumed_turn_reads_team_env_again(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        self.set_backend("pass")
        self.retask_when_idle("copilot", 2)
        self.assertEqual(self.seen(), ["keyctl", "pass"])


    def test_a_re_task_with_a_bad_name_in_team_env_exits_5_before_the_harness_runs(self):
        self.launch()
        self.assertTrue(self.w.wait_finished(self.harness))
        self.set_backend("lastpass")
        done = self.w.run(RETASK, self.w.team, "alpha", self.w.message("second job\n"))
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("lastpass", done.text)
        self.assertEqual(len(self.w.calls(self.harness)), 1)


class TestAdmiralBoats(BackendCase):
    def setUp(self):
        super().setUp()
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time())))

    def crew_args(self, harness, *opts, backend="keyctl", **env):
        self.set_backend(backend, harness)
        done = self.launch(*opts, ship=SHIP, **env)
        self.assertEqual((done.code, done.err), (0, ""), done.text)
        (call,) = self.w.crew_calls("launch")
        return split_launch(self, call, "alpha")[1]

    def test_a_claude_boat_gets_it_in_a_settings_env_flag_that_ends_the_args_on_a_single_value_flag(self):
        args = self.crew_args("claude", "--read-only")
        self.assertEqual(settings_value(args), "keyctl")
        self.assertIn(args[-2], SINGLE_VALUE, args)

    def test_a_codex_boat_gets_it_as_a_shell_environment_policy_override(self):
        args = self.crew_args("codex")
        self.assertEqual(codex_value(args), "keyctl")
        self.assertIn(args[-2], SINGLE_VALUE, args)

    def test_a_copilot_boat_is_launched_as_before_without_it(self):
        args = self.crew_args("copilot")
        self.assertFalse(mentions(args), args)
        self.assertEqual(self.w.calls("copilot"), [])

    def test_a_value_only_in_the_coordinators_environment_is_not_forwarded(self):
        for harness in ("claude", "codex"):
            with self.subTest(harness=harness):
                self.w.ctl_write("admiral.log", "")
                args = self.crew_args(harness, backend=None, SECRET_BACKEND="pass")
                self.assertFalse(mentions(args), args)

    def test_a_name_that_is_not_a_secret_backend_exits_5_naming_it_before_any_call(self):
        self.set_backend("lastpass")
        done = self.launch(ship=SHIP)
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("lastpass", done.text)
        self.assertEqual(self.w.crew_calls("launch"), [])


class ReadOnlyDelegated(BackendCase):
    ship = SHIP

    """A read-only codex or copilot teammate in a ship runs on its own driver, so its team.env value must reach it."""

    def setUp(self):
        super().setUp()
        self.w.boats()
        self.addCleanup(lambda: self.w.run(SCRIPTS / "close-teammate.py", self.w.team, "alpha"))

    def delegate(self):
        done = self.w.run(LAUNCH, "--read-only", "--role", "reviewer", self.w.team, "alpha", self.w.work, ship=SHIP)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(self.w.admiral(), [])
        self.assertTrue(self.w.wait_finished(self.harness))
        self.assertTrue(self.w.wait_for(self.w.team / "reports" / "alpha.done"))


class TestDelegatedCodex(ReadOnlyDelegated):
    harness = "codex"

    def test_the_first_turn_and_a_resumed_turn_both_set_it(self):
        self.delegate()
        self.retask_when_idle("codex", 2)
        self.assertEqual([codex_value(c["argv"]) for c in self.w.calls("codex")], ["keyctl", "keyctl"])


class TestDelegatedCopilot(ReadOnlyDelegated):
    harness = "copilot"

    def test_the_first_turn_and_a_resumed_turn_both_run_with_it_in_the_environment(self):
        self.delegate()
        self.retask_when_idle("copilot", 2)
        self.assertEqual([c["secret_backend"] for c in self.w.calls("copilot")], ["keyctl", "keyctl"])


if __name__ == "__main__":
    unittest.main()
