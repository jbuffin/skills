"""The Claude driver's preflight fails on each first-run gate with its fix, and launch hands the daemon the token."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, SCRIPTS, WorldCase

LAUNCH = SCRIPTS / "launch-teammate.py"
ITEM = "agent-team/claude/oauth-token"
OK = 0
FAILED = 1

needs_fake_keychain = unittest.skipIf(
    sys.platform == "win32", "secret-backend.py starts `security` by bare name, so the fake can't run on Windows"
)


def fails(out):
    return [line for line in out.splitlines() if line.startswith("FAIL")]


class PreflightCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.trust_checkout()

    def preflight(self, **env):
        return self.w.run(CLAUDE_DRIVER / "preflight.py", self.w.team, ship=None, **env)

    def log_out(self):
        self.w.ctl_write("claude-logged-out", "")

    def store_token(self):
        self.w.ctl_write("claude-token", "tok")
        self.w.ctl_write("keychain.json", json.dumps({ITEM: "tok"}))

    def run_daemon(self):
        self.w.ctl_write("claude-daemon", "running (pid 4242)\nversion 2.1\n")

    def ran(self, *prefix):
        return [c for c in self.w.calls("claude") if c["argv"][: len(prefix)] == list(prefix)]


class TestLogin(PreflightCase):
    def test_claude_codes_own_login_passes(self):
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(fails(done.out), [])

    def test_no_login_and_no_stored_token_fails_naming_both_fixes(self):
        self.log_out()
        done = self.preflight()
        self.assertEqual(done.code, FAILED, done.text)
        [line] = fails(done.out)
        for name in ("claude setup-token", "secret-store.py", ITEM, "/login"):
            self.assertIn(name, line)

    def test_with_no_secret_backend_only_login_is_offered(self):
        self.log_out()
        done = self.preflight(AGENT_SECRET_BACKEND="none-here")
        [line] = fails(done.out)
        self.assertIn("/login", line)
        self.assertNotIn("secret-store.py", line)

    def test_an_unapproved_api_key_is_named_in_the_fix(self):
        self.log_out()
        done = self.preflight(ANTHROPIC_API_KEY="sk-dummy")
        [line] = fails(done.out)
        self.assertIn("ANTHROPIC_API_KEY", line)
        self.assertIn("/config", line)

    @needs_fake_keychain
    def test_the_stored_token_passes_when_no_daemon_runs(self):
        self.log_out()
        self.store_token()
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(fails(done.out), [])
        self.assertTrue(any(c["token"] for c in self.ran("auth", "status")))

    @needs_fake_keychain
    def test_the_stored_token_with_a_running_daemon_fails_with_the_stop_command_and_stops_nothing(self):
        self.log_out()
        self.store_token()
        self.run_daemon()
        done = self.preflight()
        self.assertEqual(done.code, FAILED, done.text)
        [line] = fails(done.out)
        self.assertIn("4242", line)
        self.assertIn("claude daemon stop --any", line)
        self.assertEqual(self.ran("daemon", "stop"), [])

    def test_a_running_daemon_is_fine_with_claude_codes_own_login(self):
        self.run_daemon()
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(self.ran("daemon"), [])


class TestTrust(PreflightCase):
    def test_an_untrusted_repo_fails_with_both_fixes_and_the_config_is_left_alone(self):
        config = self.w.claude_config({"projects": {}})
        done = self.preflight()
        self.assertEqual(done.code, FAILED, done.text)
        [line] = fails(done.out)
        self.assertIn(str(self.w.checkout), line)
        self.assertIn("hasTrustDialogAccepted", line)
        self.assertEqual(json.loads(config.read_text()), {"projects": {}})

    def test_a_linked_worktree_of_a_trusted_checkout_passes(self):
        main, tree = self.w.root / "main-checkout", self.w.root / "linked-tree"
        main.mkdir()
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(main)]
        for cmd in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"], ["worktree", "add", "-q", str(tree)]):
            subprocess.run([*git, *cmd], check=True, capture_output=True)
        self.w.claude_config({"projects": {str(main): {"hasTrustDialogAccepted": True}}})
        self.w.write_team_env(extra=[f"REPO={tree}"], repo=False)
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)


class TestBypassDisclaimer(PreflightCase):
    def bypass(self):
        self.w.write_team_env(extra=["PERMISSION_MODE=bypassPermissions"])

    def test_bypass_without_the_disclaimer_fails_naming_the_command(self):
        self.bypass()
        done = self.preflight()
        self.assertEqual(done.code, FAILED, done.text)
        [line] = fails(done.out)
        self.assertIn("claude --dangerously-skip-permissions", line)

    def test_bypass_with_the_disclaimer_accepted_in_claude_json_passes(self):
        self.bypass()
        self.w.trust_checkout(bypassPermissionsModeAccepted=True)
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)

    def test_bypass_with_the_prompt_skipped_in_user_settings_passes(self):
        self.bypass()
        (self.w.home / ".claude").mkdir()
        (self.w.home / ".claude" / "settings.json").write_text('{"skipDangerousModePermissionPrompt": true}')
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)

    def test_another_permission_mode_skips_the_disclaimer(self):
        done = self.preflight()
        self.assertEqual(done.code, OK, done.text)


class TestLaunchCredential(PreflightCase):
    def launch(self):
        self.w.prompt("rev")
        done = self.w.run(LAUNCH, "--role", "reviewer", self.w.team, "rev", self.w.work, ship=None)
        self.assertEqual(done.code, OK, done.text)
        [bg] = [c for c in self.w.calls("claude") if "--bg" in c["argv"]]
        return bg

    @needs_fake_keychain
    def test_with_the_stored_token_the_launch_carries_it(self):
        self.log_out()
        self.store_token()
        self.assertTrue(self.launch()["token"])

    def test_with_claude_codes_own_login_the_launch_carries_no_token(self):
        self.store_token()
        self.assertFalse(self.launch()["token"])


if __name__ == "__main__":
    unittest.main()
