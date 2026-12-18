"""secret-backend.py names the secret backend for the platform or the override."""

import unittest

from secret_world import SecretCase

from evals.helpers import skip_on_windows


class TestSecretBackend(SecretCase):
    def backend(self, *args):
        return self.run_script("secret-backend.py", *args)

    def assert_keychain(self, done):
        self.assert_exit(done, 0)
        self.assertEqual(done.stdout, "keychain\n")

    def assert_no_backend(self, done):
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")
        self.assertTrue(done.stderr.strip())

    def test_override_selects_keychain_on_any_platform(self):
        self.env["AGENT_SECRET_BACKEND"] = "keychain"
        self.assert_keychain(self.backend())

    def test_unknown_override_is_no_backend(self):
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.assert_no_backend(self.backend())

    def test_macos_defaults_to_keychain_when_unset_or_empty(self):
        self.fake_platform("darwin")
        del self.env["AGENT_SECRET_BACKEND"]
        self.assert_keychain(self.backend())
        self.env["AGENT_SECRET_BACKEND"] = ""
        self.assert_keychain(self.backend())

    def test_no_backend_cli_on_path_is_no_backend_on_any_platform(self):
        skip_on_windows("Windows picks wincred or dpapi with no CLI on PATH")
        self.use()
        self.assert_no_backend(self.backend())
        self.env["AGENT_SECRET_BACKEND"] = ""
        self.assert_no_backend(self.backend())

    def test_any_argument_is_a_usage_error(self):
        done = self.backend("keychain")
        self.assert_exit(done, 5)
        self.assertEqual(done.stdout, "")
        self.assertIn("usage", done.stderr.lower())


if __name__ == "__main__":
    unittest.main()
