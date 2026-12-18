"""secret-store.py and secret-run.py write and read the item through the chosen secret backend."""

import stat
import sys
import unittest

from secret_world import BW, DETECTS, LINUX, PASS, TOOL, VALUE, WRITES, SecretCase, here, posix_only

SERVICE = "agent-team/fake-test/token"
CRED = "agent-team_fake-test_token"
CHILD = "import os, sys; sys.exit(0 if os.environ.get('DEMO_TOKEN') == os.environ['EXPECTED'] else 9)"
WRITABLE = ["secret-service", "keyctl", "systemd-creds", "pass"]
READ_ONLY = ["op", "bw"]
TOOL_MODE = {
    "secret-service": "FAKE_SECRET_TOOL_MODE",
    "keyctl": "FAKE_KEYCTL_MODE",
    "systemd-creds": "FAKE_SYSTEMD_CREDS_MODE",
    "pass": "FAKE_PASS_MODE",
}


class BackendCase(SecretCase):
    def setUp(self):
        super().setUp()
        self.env["EXPECTED"] = VALUE

    def store(self, *args, stdin=VALUE + "\n"):
        done = self.run_script("secret-store.py", *args, stdin=stdin)
        self.assert_hidden(done)
        return done

    def run_child(self, service=SERVICE, code=CHILD):
        done = self.run_script("secret-run.py", service, "DEMO_TOKEN", "--", sys.executable, "-c", code)
        self.assert_hidden(done)
        return done


class TestStoreThenRun(BackendCase):
    @posix_only(WRITES)
    def test_piped_value_is_stored_and_then_read_by_secret_run(self):
        for backend in WRITABLE:
            with self.subTest(backend=backend):
                self.pick(backend)
                done = self.store(SERVICE)
                self.assert_exit(done, 0)
                self.assertEqual(done.stdout, "")
                self.assertEqual(self.stored_value(backend, SERVICE).rstrip("\n"), VALUE)
                self.assert_exit(self.run_child(), 0)
                self.assert_no_plaintext_file()

    @posix_only(WRITES)
    def test_existing_item_is_replaced(self):
        for backend in WRITABLE:
            with self.subTest(backend=backend):
                self.pick(backend)
                self.seed(backend, SERVICE, "old dummy")
                self.assert_exit(self.store(SERVICE), 0)
                self.assertEqual(self.stored_value(backend, SERVICE).rstrip("\n"), VALUE)

    @posix_only(WRITES)
    def test_value_that_reads_back_differently_exits_1(self):
        for backend in WRITABLE:
            with self.subTest(backend=backend):
                self.pick(backend)
                self.env[TOOL_MODE[backend]] = "mangle"
                done = self.store(SERVICE)
                self.assert_exit(done, 1)
                self.assertTrue(done.stderr.strip())

    @posix_only(LINUX)
    def test_secret_service_item_is_labeled_with_the_service(self):
        self.pick("secret-service")
        self.assert_exit(self.store(SERVICE), 0)
        stores = (self.stores / "secret-tool.json").read_text()
        self.assertIn(f'"label": "{SERVICE}"', stores)

    @posix_only(LINUX)
    def test_secret_service_value_is_stored_without_a_trailing_newline(self):
        self.pick("secret-service")
        self.assert_exit(self.store(SERVICE), 0)
        self.assertEqual(self.stored_value("secret-service", SERVICE), VALUE)

    @posix_only(LINUX)
    def test_keyctl_key_lives_in_the_user_keyring_and_keeps_its_permissions(self):
        self.pick("keyctl")
        self.assert_exit(self.store(SERVICE), 0)
        self.assertEqual(self.stored_value("keyctl", SERVICE), VALUE)
        self.assertEqual(self.key_record(SERVICE)["perm"], 0x3F010000)
        self.assertEqual([c for c in self.tool_calls("keyctl") if c["argv"][0] == "setperm"], [])
        padd = [c["argv"] for c in self.tool_calls("keyctl") if c["argv"][0] == "padd"]
        self.assertEqual(padd, [["padd", "user", SERVICE, "@u"]])

    @posix_only(LINUX)
    def test_systemd_creds_writes_only_a_private_encrypted_file(self):
        self.pick("systemd-creds")
        self.assert_exit(self.store(SERVICE), 0)
        path = self.creds_dir() / CRED
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.creds_dir().stat().st_mode), 0o700)
        self.assert_no_plaintext_file()

    @posix_only(LINUX)
    def test_systemd_creds_directory_defaults_to_dot_config_under_home(self):
        self.pick("systemd-creds")
        del self.env["XDG_CONFIG_HOME"]
        self.assert_exit(self.store(SERVICE), 0)
        self.assertTrue((self.root / "home" / ".config" / "agent-team" / "creds" / CRED).is_file())

    @posix_only(LINUX)
    def test_read_back_that_fails_reports_the_backend_failure_not_a_mismatch(self):
        self.pick("keyctl")
        self.env["FAKE_KEYCTL_MODE"] = "pipe-error"
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertIn("keyctl secret backend failed", done.stderr)
        self.assertNotIn("read back", done.stderr)

    @posix_only(LINUX)
    def test_unwritable_creds_directory_is_exit_1_with_one_line(self):
        self.pick("systemd-creds")
        blocker = self.root / "blocker"
        blocker.write_text("")
        self.env["XDG_CONFIG_HOME"] = str(blocker)
        done = self.store(SERVICE)
        self.assert_exit(done, 1)
        self.assertEqual(len(done.stderr.strip().splitlines()), 1)
        self.assertNotIn("Traceback", done.stderr)

    @posix_only(PASS)
    def test_pass_reads_only_the_first_line(self):
        self.pick("pass")
        self.seed("pass", SERVICE, VALUE + "\nsecond line\n")
        self.assert_exit(self.run_child(), 0)

    @posix_only(LINUX)
    def test_value_longer_than_the_keychain_limit_is_stored_whole(self):
        self.pick("secret-service")
        value = "d" * 3000
        self.assert_exit(self.store(SERVICE, stdin=value), 0)
        self.assertEqual(self.stored_value("secret-service", SERVICE), value)

    @posix_only(WRITES)
    def test_validation_holds_for_every_backend_before_the_cli_runs(self):
        for backend in WRITABLE:
            with self.subTest(backend=backend):
                self.pick(backend)
                for stdin in ("", VALUE + "\n" + VALUE, VALUE + "ü"):
                    done = self.store(SERVICE, stdin=stdin)
                    self.assert_exit(done, 5)
                    self.assertNotIn("keychain", done.stderr.lower())
                self.assert_exit(self.store("two words"), 5)
                self.assertEqual(self.calls(), [])
                self.assertIsNone(self.stored_value(backend, SERVICE))


class TestReadOnlyBackends(BackendCase):
    def test_secret_run_reads_the_item(self):
        for backend in here(READ_ONLY):
            with self.subTest(backend=backend):
                self.pick(backend)
                self.seed(backend, SERVICE)
                self.assert_exit(self.run_child(), 0)

    def test_store_is_refused_and_writes_nothing(self):
        for backend in here(READ_ONLY):
            with self.subTest(backend=backend):
                self.pick(backend)
                done = self.store(SERVICE)
                self.assert_exit(done, 1)
                self.assertIn("yourself", done.stderr)
                self.assertEqual(len(done.stderr.strip().splitlines()), 1)
                self.assertNotIn("Traceback", done.stderr)
                self.assertIsNone(self.stored_value(backend, SERVICE))
                reads = [c["argv"][0] for c in self.tool_calls(backend)]
                self.assertTrue(all(r in ("item", "get") for r in reads), reads)
                self.assertEqual(list(self.stores.glob("*.json")), [])


class TestRun(BackendCase):
    @posix_only(f"{WRITES}, and {BW}")
    def test_missing_item_exits_3_without_running_the_command_and_names_the_backend(self):
        for backend in [*WRITABLE, "bw"]:
            with self.subTest(backend=backend):
                self.pick(backend)
                done = self.run_child(code="print('child ran')")
                self.assert_exit(done, 3)
                self.assertEqual(done.stdout, "")
                self.assertIn(SERVICE, done.stderr)
                self.assertIn(backend, done.stderr)
                self.assertNotIn("Keychain", done.stderr)

    @posix_only(LINUX)
    def test_secret_service_failure_is_exit_1_not_missing(self):
        self.pick("secret-service")
        self.env["FAKE_SECRET_TOOL_MODE"] = "unreachable"
        done = self.run_child(code="print('child ran')")
        self.assert_exit(done, 1)
        self.assertEqual(done.stdout, "")
        self.assertIn("secret-service", done.stderr)

    @posix_only(LINUX)
    def test_keyctl_read_failure_is_exit_1(self):
        self.pick("keyctl")
        self.seed("keyctl", SERVICE)
        self.env["FAKE_KEYCTL_MODE"] = "pipe-error"
        done = self.run_child(code="print('child ran')")
        self.assert_exit(done, 1)
        self.assertEqual(done.stdout, "")

    @posix_only(LINUX)
    def test_systemd_creds_decrypt_failure_is_exit_1(self):
        self.pick("systemd-creds")
        self.seed("systemd-creds", SERVICE)
        self.env["FAKE_SYSTEMD_CREDS_MODE"] = "error"
        done = self.run_child(code="print('child ran')")
        self.assert_exit(done, 1)
        self.assertEqual(done.stdout, "")

    @posix_only(LINUX)
    def test_keyctl_missing_key_is_exit_3_in_any_locale(self):
        self.pick("keyctl")
        self.env["LANG"] = "de_DE.UTF-8"
        self.assert_exit(self.run_child(code="print('child ran')"), 3)

    def test_failures_that_are_not_a_missing_item_are_exit_1(self):
        for backend in here(("pass", "op", "bw")):
            with self.subTest(backend=backend):
                self.pick(backend)
                self.seed(backend, SERVICE)
                self.env[f"FAKE_{backend.upper()}_MODE"] = "error"
                done = self.run_child(code="print('child ran')")
                self.assert_exit(done, 1)
                self.assertEqual(done.stdout, "")

    def test_cli_that_is_not_installed_is_exit_1_not_missing(self):
        for backend in here(("pass", "op", "bw")):
            with self.subTest(backend=backend):
                self.use()
                self.env["AGENT_SECRET_BACKEND"] = backend
                done = self.run_child(code="print('child ran')")
                self.assert_exit(done, 1)
                self.assertEqual(done.stdout, "")

    def test_op_has_no_missing_item_exit_because_its_not_found_text_is_not_matched(self):
        self.pick("op")
        self.assert_exit(self.run_child(code="print('child ran')"), 1)

    def test_service_starting_with_a_dash_is_refused_before_any_cli_runs(self):
        for backend in here(WRITABLE + READ_ONLY):
            with self.subTest(backend=backend):
                self.pick(backend)
                self.assert_exit(self.run_child(service="-c"), 5)
                self.assert_exit(self.store("-c"), 5)
                self.assertEqual(self.calls(), [])

    @posix_only(WRITES)
    def test_exit_code_of_the_command_is_kept_on_every_backend(self):
        for backend in WRITABLE:
            with self.subTest(backend=backend):
                self.pick(backend)
                self.seed(backend, SERVICE)
                self.assert_exit(self.run_child(code="import sys; sys.exit(7)"), 7)


@posix_only(LINUX)
class TestSecretServiceTimeout(BackendCase):
    def setUp(self):
        super().setUp()
        self.use("secret-tool", "keyctl")
        self.env["AGENT_SECRET_BACKEND"] = "secret-service"
        self.env["FAKE_SECRET_TOOL_MODE"] = "hang"
        self.env["AGENT_SECRET_TIMEOUT"] = "1"
        self.seed("keyctl", SERVICE)

    def assert_timed_out(self, done):
        self.assert_exit(done, 1)
        self.assertIn("unlock the collection", done.stderr)
        self.assertIn("AGENT_SECRET_BACKEND", done.stderr)
        self.assertIn("keyctl", done.stderr)
        self.assertEqual(self.tool_calls("keyctl"), [])

    def test_read_times_out_without_falling_back_or_running_the_command(self):
        done = self.run_child(code="print('child ran')")
        self.assert_timed_out(done)
        self.assertEqual(done.stdout, "")

    def test_store_times_out_without_falling_back(self):
        self.assert_timed_out(self.store(SERVICE))
        self.assertEqual(self.stored_value("keyctl", SERVICE), VALUE)
        self.assertEqual(self.tool_calls("keyctl"), [])


@posix_only(DETECTS)
class TestNoBackend(BackendCase):
    def test_both_helpers_exit_4_and_write_nothing(self):
        self.use()
        self.assert_exit(self.store(SERVICE), 4)
        done = self.run_child(code="print('child ran')")
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.calls(), [])
        self.assertEqual(list((self.root / "home").rglob("*")), [])
        self.assert_no_plaintext_file()


class TestLibsecretVariable(BackendCase):
    def setUp(self):
        super().setUp()
        self.env["SECRET_BACKEND"] = "secret-service"

    def assert_never_passed_on(self, tool):
        calls = [c for c in self.calls() if c.get("tool", "security") == tool]
        self.assertTrue(calls)
        self.assertEqual({c["secret_backend"] for c in calls}, {None}, tool)

    @posix_only(LINUX)
    def test_secret_tool_never_sees_it_from_detection_present_store_or_read(self):
        self.use("secret-tool")
        self.seed("secret-service", SERVICE)
        for step in (
            lambda: self.run_script("secret-backend.py"),
            lambda: self.run_script("secret-backend.py", "present", SERVICE),
            lambda: self.store(SERVICE),
            self.run_child,
        ):
            self.log_file.write_text("")
            self.assert_exit(step(), 0)
            self.assert_never_passed_on("secret-tool")

    def test_no_other_backend_cli_sees_it(self):
        for backend, tool in TOOL.items():
            if backend not in here(TOOL):
                continue
            with self.subTest(backend=backend):
                self.pick(backend)
                self.log_file.write_text("")
                if backend in READ_ONLY:
                    self.seed(backend, SERVICE)
                else:
                    self.assert_exit(self.store(SERVICE), 0)
                self.assert_exit(self.run_child(), 0)
                self.assert_never_passed_on(tool)

    def test_the_command_secret_run_runs_never_sees_it(self):
        backend = "op" if sys.platform == "win32" else "keyctl"
        self.pick(backend)
        self.seed(backend, SERVICE)
        done = self.run_child(code="import os, sys; sys.exit(9 if 'SECRET_BACKEND' in os.environ else 0)")
        self.assert_exit(done, 0)


if __name__ == "__main__":
    unittest.main()
