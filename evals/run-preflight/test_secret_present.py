"""secret-backend.py present says whether an item exists in the secret backend without printing it."""

import unittest

from secret_world import DETECTS, LINUX, TOOL, SecretCase, here, posix_only

SERVICE = "agent-team/fake-test/token"


class TestPresent(SecretCase):
    def present(self, *services):
        return self.run_script("secret-backend.py", "present", *services)

    def test_exits_0_for_an_item_and_3_for_none_on_every_backend(self):
        for backend in here(TOOL):
            with self.subTest(backend=backend):
                self.pick(backend)
                missing = self.present(SERVICE)
                self.assert_exit(missing, 1 if backend == "op" else 3)
                self.seed(backend, SERVICE)
                found = self.present(SERVICE)
                self.assert_exit(found, 0)
                for done in (missing, found):
                    self.assertEqual(done.stdout, "")
                    self.assert_hidden(done)

    @posix_only(LINUX)
    def test_keyctl_does_not_read_the_key(self):
        self.pick("keyctl")
        self.seed("keyctl", SERVICE)
        self.assert_exit(self.present(SERVICE), 0)
        self.assertEqual([c for c in self.tool_calls("keyctl") if c["argv"][0] == "pipe"], [])

    @posix_only(LINUX)
    def test_systemd_creds_does_not_decrypt(self):
        self.pick("systemd-creds")
        self.seed("systemd-creds", SERVICE)
        self.assert_exit(self.present(SERVICE), 0)
        self.assertEqual([c for c in self.tool_calls("systemd-creds") if "decrypt" in c["argv"]], [])

    @posix_only(LINUX)
    def test_secret_service_that_fails_is_exit_1_not_missing(self):
        self.pick("secret-service")
        self.env["FAKE_SECRET_TOOL_MODE"] = "unreachable"
        done = self.present(SERVICE)
        self.assert_exit(done, 1)
        self.assertEqual(done.stdout, "")

    @posix_only(LINUX)
    def test_secret_service_timeout_is_exit_1_with_no_fallback(self):
        self.use("secret-tool", "keyctl")
        self.env["AGENT_SECRET_BACKEND"] = "secret-service"
        self.env["FAKE_SECRET_TOOL_MODE"] = "hang"
        self.env["AGENT_SECRET_TIMEOUT"] = "1"
        self.seed("keyctl", SERVICE)
        done = self.present(SERVICE)
        self.assert_exit(done, 1)
        self.assertEqual(self.tool_calls("keyctl"), [])

    def test_cli_that_fails_or_is_not_installed_is_exit_1_not_missing(self):
        for backend in here(("pass", "op", "bw")):
            with self.subTest(backend=backend):
                self.pick(backend)
                self.env[f"FAKE_{backend.upper()}_MODE"] = "error"
                self.assert_exit(self.present(SERVICE), 1)
                self.use()
                self.env["AGENT_SECRET_BACKEND"] = backend
                self.assert_exit(self.present(SERVICE), 1)

    def test_a_service_name_cmd_exe_would_run_reaches_bw_whole(self):
        service = "agent-team/x&echo.>planted"
        self.pick("bw")
        self.seed("bw", service)
        self.assert_exit(self.present(service), 0)
        self.assertEqual([c["argv"] for c in self.tool_calls("bw")], [["get", "password", service]])
        self.assertFalse((self.root / "planted").exists())

    def test_service_starting_with_a_dash_or_empty_is_a_usage_error_before_any_cli_runs(self):
        for backend in here(TOOL):
            with self.subTest(backend=backend):
                self.pick(backend)
                self.assert_exit(self.present("-c"), 5)
                self.assert_exit(self.present(""), 5)
                self.assertEqual(self.calls(), [])

    @posix_only(DETECTS)
    def test_no_backend_exits_4(self):
        self.use()
        done = self.present(SERVICE)
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")

    def test_wrong_arguments_are_a_usage_error(self):
        for services in ((), (SERVICE, SERVICE)):
            with self.subTest(services=len(services)):
                done = self.present(*services)
                self.assert_exit(done, 5)
                self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
