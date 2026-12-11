"""secret-store.py stores a piped value without putting it on argv or in its output."""

import unittest

from secret_world import USER, VALUE, SecretCase

SERVICE = "agent-team/fake-test/token"


class TestSecretStore(SecretCase):
    def store(self, *args, stdin=VALUE + "\n"):
        return self.run_script("secret-store.py", *args, stdin=stdin)

    def assert_stored(self, done):
        self.assert_exit(done, 0)
        self.assertEqual(self.stored(), {SERVICE: {"value": VALUE, "account": USER}})
        self.assert_hidden(done)

    def assert_refused(self, done, code):
        self.assert_exit(done, code)
        self.assertEqual(self.calls("add-generic-password"), [])
        self.assertEqual(self.stored(), {})
        self.assert_hidden(done)

    def test_piped_value_lands_in_the_store_and_never_on_argv(self):
        self.assert_stored(self.store(SERVICE))

    def test_value_without_a_final_newline_is_stored_whole(self):
        self.assert_stored(self.store(SERVICE, stdin=VALUE))

    def test_existing_item_is_replaced(self):
        self.put(SERVICE, "old dummy")
        self.assert_stored(self.store(SERVICE))

    def test_empty_or_multiline_value_is_refused(self):
        for stdin in ("", "\n", f"{VALUE}\n{VALUE}\n", f"{VALUE}\n\n"):
            with self.subTest(stdin=stdin):
                done = self.store(SERVICE, stdin=stdin)
                self.assert_refused(done, 5)
                self.assertTrue(done.stderr.strip())

    def test_wrong_argument_count_is_a_usage_error(self):
        for args in ((), (SERVICE, VALUE)):
            with self.subTest(args=len(args)):
                done = self.store(*args)
                self.assert_refused(done, 5)
                self.assertIn("usage", done.stderr.lower())

    def test_no_backend_exits_4_and_stores_nothing(self):
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        done = self.store(SERVICE)
        self.assert_refused(done, 4)
        self.assertEqual(self.calls(), [])

    def test_stored_value_that_reads_back_differently_exits_1(self):
        self.env["FAKE_SECURITY_MANGLE"] = "1"
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertTrue(done.stderr.strip())
        self.assert_hidden(done)

    def test_a_store_that_security_refuses_fails(self):
        self.env["FAKE_SECURITY_FAIL"] = "51"
        done = self.store(SERVICE)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(len(self.calls("add-generic-password")), 1, done.stderr)
        self.assert_hidden(done)


if __name__ == "__main__":
    unittest.main()
