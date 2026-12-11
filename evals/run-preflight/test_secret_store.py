"""secret-store.py stores a piped or typed value without putting it on argv or in its output."""

import os
import pty
import select
import signal
import sys
import time
import unittest

from secret_world import SCRIPTS, USER, VALUE, SecretCase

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

    def test_value_typed_at_a_terminal_is_stored_without_echo(self):
        pid, terminal = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, str(SCRIPTS / "secret-store.py"), SERVICE], self.env)
        self.addCleanup(os.close, terminal)
        output, typed, deadline = b"", False, time.monotonic() + 30
        while True:
            if not select.select([terminal], [], [], max(0, deadline - time.monotonic()))[0]:
                os.kill(pid, signal.SIGKILL)
                self.fail(f"secret-store.py waited for more input:\n{output!r}")
            try:
                chunk = os.read(terminal, 1024)
            except OSError:  # Linux reports the closed terminal as an error
                break
            if not chunk:
                break
            output += chunk
            if not typed and b":" in output:
                os.write(terminal, VALUE.encode() + b"\n")
                typed = True
        self.assertEqual(os.waitpid(pid, 0)[1], 0, output)
        self.assertEqual(self.stored(), {SERVICE: {"value": VALUE, "account": USER}})
        self.assertNotIn(b"dummy val", output)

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
