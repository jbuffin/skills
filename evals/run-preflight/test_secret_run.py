"""secret-run.py runs a command with a stored secret in its environment."""

import sys
import unittest

from secret_world import VALUE, SecretCase

from evals.helpers import skip_on_windows

skip_on_windows("run-preflight isn't ported to Windows yet: #297")

SERVICE = "agent-team/fake-test/token"
# The child learns the expected value from its environment, so the value is on no argv.
CHILD = "import os, sys; sys.exit(0 if os.environ.get('DEMO_TOKEN') == os.environ['EXPECTED'] else 9)"


class TestSecretRun(SecretCase):
    def setUp(self):
        super().setUp()
        self.put(SERVICE, VALUE)
        self.env["EXPECTED"] = VALUE

    def secret_run(self, *args):
        done = self.run_script("secret-run.py", *args)
        self.assert_hidden(done)
        return done

    def with_child(self, service=SERVICE, code=CHILD):
        return self.secret_run(service, "DEMO_TOKEN", "--", sys.executable, "-c", code)

    def test_child_gets_the_value_in_its_environment_and_nothing_is_printed(self):
        done = self.with_child()
        self.assert_exit(done, 0)
        self.assertEqual((done.stdout, done.stderr), ("", ""))

    def test_existing_item_stored_under_another_account_is_read(self):
        self.put(SERVICE, VALUE, account="someone-else")
        done = self.with_child()
        self.assert_exit(done, 0)

    def test_exit_code_is_the_commands(self):
        done = self.with_child(code="import sys; sys.exit(7)")
        self.assert_exit(done, 7)

    def test_double_dash_is_optional(self):
        done = self.secret_run(SERVICE, "DEMO_TOKEN", sys.executable, "-c", CHILD)
        self.assert_exit(done, 0)

    def test_trailing_newlines_are_stripped_from_the_value(self):
        self.put(SERVICE, VALUE + "\n\n")
        done = self.with_child()
        self.assert_exit(done, 0)

    def test_command_not_found_exits_127(self):
        done = self.secret_run(SERVICE, "DEMO_TOKEN", "--", "no-such-command-for-this-test")
        self.assert_exit(done, 127)

    def test_missing_item_exits_3_without_running_the_command(self):
        done = self.with_child("agent-team/fake-test/missing", "print('child ran')")
        self.assert_exit(done, 3)
        self.assertEqual(done.stdout, "")
        self.assertIn("agent-team/fake-test/missing", done.stderr)

    def test_any_failure_to_read_the_item_exits_3(self):
        self.env["FAKE_SECURITY_FAIL"] = "51"
        done = self.with_child(code="print('child ran')")
        self.assert_exit(done, 3)
        self.assertEqual(done.stdout, "")
        self.assertIn(SERVICE, done.stderr)

    def test_no_backend_exits_4_without_reading_the_store(self):
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        done = self.with_child(code="print('child ran')")
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.calls(), [])

    def test_missing_command_is_a_usage_error(self):
        for args in ([SERVICE, "DEMO_TOKEN"], [SERVICE, "DEMO_TOKEN", "--"]):
            with self.subTest(args=args):
                done = self.secret_run(*args)
                self.assert_exit(done, 5)
                self.assertEqual(done.stdout, "")
                self.assertIn("usage", done.stderr.lower())


if __name__ == "__main__":
    unittest.main()
