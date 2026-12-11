"""The Claude driver: which CLAUDE_CONFIG_DIR `claude` runs with, and how a bad harness is reported."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, SCRIPTS, WorldCase

LAUNCH = SCRIPTS / "launch-teammate.py"
CLOSE = SCRIPTS / "close-teammate.py"

BAD_CALL = 5


class ConfigDirCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.profile = str(self.w.root / "profile")
        self.w.write_team_env(extra=[f"CLAUDE_CONFIG_DIR={self.profile}"])
        self.w.prompt("rev")

    def seen(self):
        """(operation, CLAUDE_CONFIG_DIR) of every `claude` call."""
        return [(" ".join(c["argv"][:1]), c["config"]) for c in self.w.calls("claude")]

    def launch(self, **env):
        return self.w.run(LAUNCH, "--role", "reviewer", self.w.team, "rev", self.w.work, ship=None, **env)

    def test_team_env_replaces_the_callers_config_dir_for_every_claude_call(self):
        env = {"CLAUDE_CONFIG_DIR": str(self.w.root / "callers")}
        done = self.launch(**env)
        self.assertEqual(done.code, 0, done.text)
        done = self.w.run(CLOSE, self.w.team, "rev", ship=None, **env)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(
            self.seen(),
            [("agents", self.profile), ("auth", self.profile), ("--bg", self.profile), ("stop", self.profile)],
        )

    def test_a_caller_without_a_config_dir_leaves_claude_without_one(self):
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(self.seen(), [("agents", None), ("auth", None), ("--bg", None)])

    def test_preflight_checks_sessions_login_and_trust_under_team_envs_config_dir(self):
        self.w.trust_checkout(config_dir=self.profile)
        env = {"CLAUDE_CONFIG_DIR": str(self.w.root / "callers")}
        done = self.w.run(CLAUDE_DRIVER / "preflight.py", self.w.team, ship=None, **env)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(self.seen(), [("agents", self.profile), ("auth", self.profile)])


class TestZeroIsAValue(WorldCase):
    def test_a_synced_plugin_at_generation_0_is_listed(self):
        synced = self.w.home / ".claude" / "plugins" / "synced" / "org"
        skill = synced / "kit~g0" / "skills" / "zeroth" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: zeroth\n---\n")
        (synced / "manifest.json").write_text('{"plugins": [{"name": "kit", "generation": 0}]}')
        done = self.w.run(CLAUDE_DRIVER / "list-skills.py", self.w.team, ship=None)
        self.assertIn(f"zeroth\t{skill}", done.out.splitlines(), done.text)

    def test_tail_shows_a_tool_input_of_0(self):
        project = self.w.home / ".claude" / "projects" / "p"
        project.mkdir(parents=True)
        part = {"type": "tool_use", "name": "Wait", "input": {"description": 0, "command": "ls"}}
        entry = {"type": "assistant", "message": {"content": [part]}}
        (project / "sess.jsonl").write_text(json.dumps(entry) + "\n")
        done = self.w.run(CLAUDE_DRIVER / "tail.py", self.w.team, "a", "sess", "8", ship=None)
        self.assertIn("TOOL  Wait: 0", done.out.splitlines(), done.text)


class TestBadHarness(WorldCase):
    def test_an_operation_called_directly_says_why_and_exits_5(self):
        self.w.write_team_env(harness="No_Such")
        calls = {
            "launch.py": (self.w.team, "rev", self.w.work, "haiku", self.w.prompt("rev"), "0"),
            "status.py": (self.w.team,),
            "tail.py": (self.w.team, "rev", "sess", "8"),
            "advisor-probe.py": (self.w.team, "haiku"),
        }
        for op, args in calls.items():
            with self.subTest(op=op):
                done = self.w.run(CLAUDE_DRIVER / op, *args, ship=None)
                self.assertEqual((done.code, done.err), (BAD_CALL, ""), done.text)
                self.assertIn("No_Such", done.out)


if __name__ == "__main__":
    unittest.main()
