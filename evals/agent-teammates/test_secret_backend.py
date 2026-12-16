"""A teammate gets team.env's SECRET_BACKEND as AGENT_TEAM_SECRET_BACKEND, and never a bare SECRET_BACKEND."""

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, SHIP, WorldCase, boat, rfc3339, split_launch

from evals.helpers import skip_on_windows

skip_on_windows("agent-teammates isn't ported to Windows yet: #299, #303, #304, #305")

LAUNCH = SCRIPTS / "launch-teammate.py"
RETASK = SCRIPTS / "retask.py"

BAD_CALL = 5
KEY = "AGENT_TEAM_SECRET_BACKEND"
BARE = "SECRET_BACKEND"
CODEX_SET = f"shell_environment_policy.set.{KEY}="
# flags that take one value: Admiral puts the prompt right after the last --arg
SINGLE_VALUE = {"--permission-mode", "--model", "--advisor", "-c", "-a", "-m"}
SERVICE_TOOLS = ("claude", "codex", "copilot", "admiral")


def codex_value(argv):
    """The backend a `-c shell_environment_policy.set.…` pair sets, TOML quotes removed; None without one."""
    flat = [argv[i + 1].replace('"', "") for i, a in enumerate(argv[:-1]) if a == "-c"]
    values = [f.split(CODEX_SET, 1)[1] for f in flat if f.startswith(CODEX_SET)]
    assert len(values) <= 1, argv
    return values[0] if values else None


def settings_value(argv):
    """The backend in a `--settings` JSON's env; None without one."""
    found = [json.loads(argv[i + 1]) for i, a in enumerate(argv[:-1]) if a == "--settings"]
    assert len(found) <= 1, argv
    return found[0].get("env", {}).get(KEY) if found else None


def mentions(argv):
    """Either name, anywhere in argv."""
    return any(BARE in a for a in argv)


def sets_bare_name(argv):
    """Does a `--settings` env or a codex `-c` set SECRET_BACKEND itself?"""
    envs = [json.loads(argv[i + 1]).get("env", {}) for i, a in enumerate(argv[:-1]) if a == "--settings"]
    return any(BARE in env for env in envs) or any(f".set.{BARE}=" in a for a in argv)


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

    def bare_seen(self, tool):
        """The SECRET_BACKEND in the environment of each call of `tool`."""
        calls = self.w.calls(tool)
        self.assertTrue(calls)
        return {c["bare_backend"] for c in calls}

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
        self.assertFalse(sets_bare_name(self.bg_argv()), self.bg_argv())

    def test_the_callers_own_bare_name_reaches_no_claude_call(self):
        for value in ("keyctl", None):
            with self.subTest(team_env=value):
                self.w.ctl_write("claude.log", "")
                self.set_backend(value)
                done = self.launch(SECRET_BACKEND="pass")
                self.assertEqual(done.code, 0, done.text)
                self.assertEqual(self.bare_seen("claude"), {None})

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
        self.assertFalse(sets_bare_name(first) or sets_bare_name(second), self.turns())

    def test_the_callers_own_bare_name_reaches_no_turn(self):
        for value in ("keyctl", None):
            with self.subTest(team_env=value):
                for name in ("codex.log", "codex.finished"):
                    self.w.ctl_write(name, "")
                self.set_backend(value)
                self.w.prompt(f"beta-{value}")
                done = self.w.run(
                    LAUNCH,
                    "--role",
                    "test-writer",
                    self.w.team,
                    f"beta-{value}",
                    self.w.work,
                    ship=None,
                    SECRET_BACKEND="pass",
                )
                self.assertEqual(done.code, 0, done.text)
                self.assertTrue(self.w.wait_finished("codex"))
                self.assertEqual(self.bare_seen("codex"), {None})

    def test_a_re_task_from_a_caller_with_the_bare_name_does_not_pass_it_on(self):
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("codex"))
        self.w.ctl_write("codex.log", "")
        msg = self.w.message("second job\n")
        for _ in range(40):
            done = self.w.run(RETASK, self.w.team, "alpha", msg, ship=None, SECRET_BACKEND="pass")
            if "still running" not in done.text:
                break
            time.sleep(0.25)
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("codex", 2))
        self.assertEqual(self.bare_seen("codex"), {None})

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

    def test_a_re_task_with_a_bad_name_in_team_env_exits_5_before_any_driver_call(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("codex"))
        self.set_backend("lastpass")
        done = self.w.run(RETASK, self.w.team, "alpha", self.w.message("second job\n"), ship=self.ship)
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("lastpass", done.text)
        self.assertEqual(len(self.w.calls("codex")), 1)
        self.assertEqual(list(self.w.team.glob("codex-*.msg")), [])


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
        self.assertEqual(self.bare_seen("copilot"), {None})

    def test_the_callers_own_bare_name_reaches_no_turn(self):
        for value in ("keyctl", None):
            with self.subTest(team_env=value):
                for name in ("copilot.log", "copilot.finished"):
                    self.w.ctl_write(name, "")
                self.set_backend(value)
                self.w.prompt(f"beta-{value}")
                done = self.w.run(
                    LAUNCH,
                    "--role",
                    "test-writer",
                    self.w.team,
                    f"beta-{value}",
                    self.w.work,
                    ship=None,
                    SECRET_BACKEND="pass",
                )
                self.assertEqual(done.code, 0, done.text)
                self.assertTrue(self.w.wait_finished("copilot"))
                self.assertEqual(self.bare_seen("copilot"), {None})
                self.assertEqual(self.seen(), [value])

    def test_a_resumed_turn_reads_team_env_again(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        self.set_backend("pass")
        self.retask_when_idle("copilot", 2)
        self.assertEqual(self.seen(), ["keyctl", "pass"])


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

    def test_a_claude_boat_launches_without_it_because_admiral_refuses_settings(self):
        args = self.crew_args("claude", "--read-only")
        self.assertFalse(mentions(args), args)
        self.assertNotIn("--settings", args)

    def test_a_codex_boat_gets_it_as_a_shell_environment_policy_override(self):
        args = self.crew_args("codex")
        self.assertEqual(codex_value(args), "keyctl")
        self.assertFalse(sets_bare_name(args), args)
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
