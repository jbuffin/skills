"""secret-store.py stores a piped or typed value without putting it on argv or in its output."""

import os
import select
import signal
import subprocess
import sys
import time
import unittest

if sys.platform != "win32":
    import pty

from secret_world import POSIX_FAKES, SCRIPTS, USER, VALUE, SecretCase

from evals.helpers import skip_on_windows

SERVICE = "agent-team/fake-test/token"
PRINT_GOT = "import os, sys; sys.stdout.write(os.environ['GOT'])"


def item(value=VALUE, account=USER):
    return {"service": SERVICE, "account": account, "value": value}


class TestSecretStore(SecretCase):
    def store(self, *args, stdin=VALUE + "\n"):
        return self.run_script("secret-store.py", *args, stdin=stdin)

    def assert_stored(self, done):
        self.assert_exit(done, 0)
        self.assertEqual(self.stored(), [item()])
        self.assert_hidden(done)

    def assert_refused(self, done, code):
        self.assert_exit(done, code)
        self.assertEqual(self.calls("add-generic-password"), [])
        self.assertEqual(self.stored(), [])
        self.assert_hidden(done)

    def test_piped_value_lands_in_the_store_and_never_on_argv(self):
        skip_on_windows(POSIX_FAKES)
        self.assert_stored(self.store(SERVICE))

    def test_value_typed_at_a_terminal_is_stored_without_echo(self):
        skip_on_windows("Windows has no pty")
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
        self.assertEqual(self.stored(), [item()])
        self.assertNotIn(b"dummy val", output)

    def test_value_without_a_final_newline_is_stored_whole(self):
        skip_on_windows(POSIX_FAKES)
        self.assert_stored(self.store(SERVICE, stdin=VALUE))

    def test_piped_value_ending_in_crlf_is_stored_without_the_cr(self):
        skip_on_windows(POSIX_FAKES)
        # Bytes, so the script gets the same CRLF on every OS.
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / "secret-store.py"), SERVICE],
            input=VALUE.encode() + b"\r\n",
            capture_output=True,
            env=self.env,
            cwd=self.root,
            timeout=60,
            check=False,
        )
        self.assert_exit(done, 0)
        self.assertEqual(self.stored(), [item()])

    def test_existing_item_is_replaced(self):
        skip_on_windows(POSIX_FAKES)
        self.put(SERVICE, "old dummy")
        self.assert_stored(self.store(SERVICE))

    def test_item_stored_under_another_account_is_replaced_in_place(self):
        skip_on_windows(POSIX_FAKES)
        self.put(SERVICE, "old dummy", account="someone-else")
        done = self.store(SERVICE)
        self.assert_exit(done, 0)
        self.assertEqual(self.stored(), [item(account="someone-else")])
        read = self.run_script("secret-run.py", SERVICE, "GOT", sys.executable, "-c", PRINT_GOT)
        self.assertEqual(read.stdout, VALUE, read.stderr)

    def test_existing_account_that_cannot_be_reused_is_refused(self):
        skip_on_windows(POSIX_FAKES)
        self.put(SERVICE, "old dummy", account="two words")
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertEqual(self.stored(), [item("old dummy", account="two words")])
        self.assert_hidden(done)

    def test_empty_existing_account_is_refused(self):
        skip_on_windows(POSIX_FAKES)
        self.put(SERVICE, "dummy val old", account="")
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertEqual(self.stored(), [item("dummy val old", account="")])
        self.assertEqual(self.calls("add-generic-password"), [])
        self.assert_hidden(done)

    def test_second_item_that_reads_would_serve_instead_is_a_failure(self):
        skip_on_windows(POSIX_FAKES)
        self.put(SERVICE, "dummy val old", account="probe")
        self.put(SERVICE, "dummy val older")
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertIn(SERVICE, done.stderr)
        self.assertCountEqual(self.stored(), [item(account="probe"), item("dummy val older")])
        self.assert_hidden(done)

    def test_value_longer_than_128_characters_is_stored_whole(self):
        skip_on_windows(POSIX_FAKES)
        value = "d" * 200
        done = self.store(SERVICE, stdin=value)
        self.assert_exit(done, 0)
        self.assertEqual(self.stored(), [item(value)])

    def test_value_that_overflows_a_security_command_line_is_refused(self):
        skip_on_windows(POSIX_FAKES)
        self.assert_refused(self.store(SERVICE, stdin="d" * 3000), 5)

    def test_non_ascii_value_is_refused_before_security_runs(self):
        done = self.store(SERVICE, stdin=VALUE + "\u00fc")
        self.assert_refused(done, 5)
        self.assertEqual(self.calls(), [])
        self.assertTrue(done.stderr.strip())

    def test_control_character_is_refused_before_security_runs(self):
        for stdin in (VALUE + "\tx", VALUE + "\rx\n"):
            with self.subTest(stdin=stdin):
                done = self.store(SERVICE, stdin=stdin)
                self.assert_refused(done, 5)
                self.assertEqual(self.calls(), [])
                self.assertTrue(done.stderr.strip())

    def test_service_that_would_split_a_command_line_is_refused(self):
        for service in ("two words", 'quo"te', "quo'te", "back\\slash"):
            with self.subTest(service=service):
                self.assert_refused(self.store(service), 5)
                self.assertEqual(self.calls(), [])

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
        skip_on_windows(POSIX_FAKES)
        self.env["FAKE_SECURITY_MANGLE"] = "1"
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertTrue(done.stderr.strip())
        self.assert_hidden(done)

    def test_a_store_that_security_refuses_fails(self):
        skip_on_windows(POSIX_FAKES)
        self.env["FAKE_SECURITY_FAIL"] = "51"
        done = self.store(SERVICE)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(len(self.calls("add-generic-password")), 1, done.stderr)
        self.assert_hidden(done)


if __name__ == "__main__":
    unittest.main()
