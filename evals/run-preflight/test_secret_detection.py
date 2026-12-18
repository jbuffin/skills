"""secret-backend.py picks the secret backend by override, then by a fixed detection order."""

import unittest

from secret_world import DETECTS, TOOL, SecretCase, posix_only

NAMES = list(TOOL)


class TestDetection(SecretCase):
    def backend(self, *tools):
        self.use(*tools)
        return self.run_script("secret-backend.py")

    def assert_chosen(self, done, name):
        self.assert_exit(done, 0)
        self.assertEqual(done.stdout, name + "\n")

    def assert_none(self, done):
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")

    @posix_only(DETECTS)
    def test_keychain_comes_first_on_macos(self):
        self.fake_platform("darwin")
        self.assert_chosen(self.backend("security", "secret-tool", "keyctl"), "keychain")

    @posix_only(DETECTS)
    def test_security_on_path_off_macos_is_no_backend(self):
        self.fake_platform("linux")
        self.assert_none(self.backend("security"))

    @posix_only(DETECTS)
    def test_secret_service_comes_before_keyctl_and_systemd_creds(self):
        self.assert_chosen(self.backend("secret-tool", "keyctl", "systemd-creds"), "secret-service")

    @posix_only(DETECTS)
    def test_secret_service_with_no_bus_is_skipped(self):
        self.env["FAKE_SECRET_TOOL_MODE"] = "unreachable"
        self.assert_chosen(self.backend("secret-tool", "keyctl"), "keyctl")

    @posix_only(DETECTS)
    def test_secret_service_that_times_out_is_skipped(self):
        self.env["FAKE_SECRET_TOOL_MODE"] = "hang"
        self.env["AGENT_SECRET_TIMEOUT"] = "1"
        self.assert_chosen(self.backend("secret-tool", "keyctl"), "keyctl")

    @posix_only(DETECTS)
    def test_keyctl_comes_before_systemd_creds(self):
        self.assert_chosen(self.backend("keyctl", "systemd-creds"), "keyctl")

    @posix_only(DETECTS)
    def test_keyctl_without_the_syscalls_is_skipped(self):
        self.env["FAKE_KEYCTL_MODE"] = "error"
        self.assert_chosen(self.backend("keyctl", "systemd-creds"), "systemd-creds")

    @posix_only(DETECTS)
    def test_systemd_creds_256_is_detected(self):
        self.env["FAKE_SYSTEMD_CREDS_VERSION"] = "256"
        self.assert_chosen(self.backend("systemd-creds"), "systemd-creds")

    @posix_only(DETECTS)
    def test_systemd_creds_255_is_skipped(self):
        self.env["FAKE_SYSTEMD_CREDS_VERSION"] = "255"
        self.assert_none(self.backend("systemd-creds"))

    @posix_only(DETECTS)
    def test_systemd_creds_without_a_user_manager_is_skipped(self):
        self.env["FAKE_SYSTEMD_CREDS_MODE"] = "no-manager"
        self.assert_none(self.backend("systemd-creds"))

    @posix_only(DETECTS)
    def test_systemd_creds_probe_stores_nothing(self):
        self.assert_chosen(self.backend("systemd-creds"), "systemd-creds")
        self.assertFalse(self.creds_dir().exists())

    @posix_only(DETECTS)
    def test_no_backend_names_the_packages_to_install(self):
        done = self.backend()
        self.assert_none(done)
        self.assertIn("libsecret-tools", done.stderr)
        self.assertIn("keyutils", done.stderr)

    @posix_only(DETECTS)
    def test_op_pass_and_bw_are_never_detected(self):
        self.assert_none(self.backend("op", "pass", "bw"))

    def test_override_wins_over_detection(self):
        self.use("secret-tool")
        self.env["AGENT_SECRET_BACKEND"] = "pass"
        self.assert_chosen(self.run_script("secret-backend.py"), "pass")

    def test_every_backend_name_can_be_named(self):
        for name in NAMES:
            with self.subTest(name=name):
                self.use()
                self.env["AGENT_SECRET_BACKEND"] = name
                self.assert_chosen(self.run_script("secret-backend.py"), name)

    def test_unknown_override_names_itself_and_exits_4(self):
        self.use("secret-tool")
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        done = self.run_script("secret-backend.py")
        self.assert_none(done)
        self.assertIn("no-such-backend", done.stderr)

    def test_team_variable_is_used_when_the_override_is_unset_or_empty(self):
        self.use("secret-tool")
        self.env["AGENT_TEAM_SECRET_BACKEND"] = "keyctl"
        self.assert_chosen(self.run_script("secret-backend.py"), "keyctl")
        self.env["AGENT_SECRET_BACKEND"] = ""
        self.assert_chosen(self.run_script("secret-backend.py"), "keyctl")

    def test_override_wins_over_team_variable(self):
        self.use()
        self.env["AGENT_TEAM_SECRET_BACKEND"] = "keyctl"
        self.env["AGENT_SECRET_BACKEND"] = "pass"
        self.assert_chosen(self.run_script("secret-backend.py"), "pass")

    def test_unknown_team_variable_names_itself_and_exits_4(self):
        self.use("secret-tool")
        self.env["AGENT_TEAM_SECRET_BACKEND"] = "no-such-backend"
        done = self.run_script("secret-backend.py")
        self.assert_none(done)
        self.assertIn("no-such-backend", done.stderr)
        self.assertIn("AGENT_TEAM_SECRET_BACKEND", done.stderr)

    @posix_only(DETECTS)
    def test_bare_secret_backend_is_ignored(self):
        self.use("secret-tool")
        self.env["SECRET_BACKEND"] = "keyctl"
        self.assert_chosen(self.run_script("secret-backend.py"), "secret-service")


if __name__ == "__main__":
    unittest.main()
