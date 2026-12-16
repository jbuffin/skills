"""The wincred and dpapi secret backends, over a fake Win32 adapter."""

import os
import shutil
import sys
import unittest

from secret_world import SCRIPTS, VALUE, SecretCase, write_executable

from evals.helpers import skip_on_windows

SERVICE = "agent-team/fake-test/token"
FILE_NAME = "agent-team_fake-test_token"
SENTINEL = "agent-team/detect-probe"
BACKENDS = ("wincred", "dpapi")
DPAPI_HINT = "AGENT_SECRET_BACKEND=dpapi"
# The child learns the expected value from its environment, so the value is on no argv.
CHILD = "import os, sys; sys.exit(0 if os.environ.get('DEMO_TOKEN') == os.environ['EXPECTED'] else 9)"


class WindowsCase(SecretCase):
    def setUp(self):
        super().setUp()
        self.env["EXPECTED"] = VALUE

    def windows(self, backend=None, session="console"):
        self.fake_windows(session, backend)

    def script(self, name, *args, stdin=""):
        done = self.run_script(name, *args, stdin=stdin)
        self.assert_hidden(done)
        return done

    def store(self, value=VALUE, service=SERVICE):
        return self.script("secret-store.py", service, stdin=value + "\n")

    def present(self, service=SERVICE):
        return self.script("secret-backend.py", "present", service)

    def secret_run(self, service=SERVICE, code=CHILD):
        return self.script("secret-run.py", service, "DEMO_TOKEN", "--", sys.executable, "-c", code)

    def reset_items(self):
        (self.root / "windows" / "creds.json").unlink(missing_ok=True)
        shutil.rmtree(self.root / "localappdata", ignore_errors=True)


class TestDetection(WindowsCase):
    def detect(self, session="console"):
        # Reachable Linux CLIs, which win32 must leave alone.
        tools = ("secret-tool", "keyctl", "systemd-creds")
        self.use(*tools)
        # A win32 lookup only finds names with an extension from PATHEXT.
        for tool in tools:
            (self.bin / f"{tool}.EXE").symlink_to(self.shims[tool])
        self.env["PATHEXT"] = ".EXE"
        self.windows(session=session)
        return lambda: self.script("secret-backend.py")

    def assert_chosen(self, done, name):
        self.assert_exit(done, 0)
        self.assertEqual(done.stdout, name + "\n")
        self.assertEqual(self.calls(), [])

    def test_no_sentinel_item_means_wincred(self):
        self.assert_chosen(self.detect()(), "wincred")

    def test_a_readable_sentinel_means_wincred(self):
        run = self.detect()
        self.seed_windows("wincred", SENTINEL, "x")
        self.assert_chosen(run(), "wincred")

    def test_no_logon_session_means_dpapi(self):
        self.assert_chosen(self.detect(session="ssh")(), "dpapi")

    def test_any_other_probe_error_is_no_backend(self):
        run = self.detect()
        self.env["FAKE_WIN_CRED_ERROR"] = "1359"
        done = run()
        self.assert_exit(done, 4)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.calls(), [])
        self.assertIn("1359", done.stderr)
        self.assertIn("AGENT_SECRET_BACKEND", done.stderr)
        self.assertNotIn("libsecret-tools", done.stderr)
        self.assertNotIn("keyutils", done.stderr)

    def test_override_wins_over_the_probe(self):
        for variable in ("AGENT_SECRET_BACKEND", "AGENT_TEAM_SECRET_BACKEND"):
            for name, session in (("wincred", "ssh"), ("dpapi", "console")):
                with self.subTest(variable=variable, name=name):
                    self.windows(session=session)
                    self.env.pop("AGENT_TEAM_SECRET_BACKEND", None)
                    self.env[variable] = name
                    done = self.script("secret-backend.py")
                    self.assert_exit(done, 0)
                    self.assertEqual(done.stdout, name + "\n")

    def test_detected_backend_is_used_for_items(self):
        self.windows(session="ssh")
        self.assert_exit(self.store(), 0)
        self.assertTrue(self.dpapi_file(SERVICE).is_file())
        self.assert_exit(self.secret_run(), 0)


class TestRoundTrip(WindowsCase):
    def test_wincred_writes_one_generic_local_machine_credential_named_for_the_service(self):
        self.windows("wincred")
        self.assert_exit(self.store(), 0)
        self.assertEqual(list(self.credentials()), [SERVICE])
        item = self.credentials()[SERVICE]
        # CRED_TYPE_GENERIC and CRED_PERSIST_LOCAL_MACHINE.
        self.assertEqual((item["type"], item["persist"]), (1, 2))
        self.assert_exit(self.secret_run(), 0)
        self.assertFalse(self.dpapi_file(SERVICE).exists())
        self.assert_no_plaintext_file()

    def test_dpapi_writes_one_protected_file_under_localappdata(self):
        self.windows("dpapi")
        self.assert_exit(self.store(), 0)
        creds = self.root / "localappdata" / "agent-team" / "creds"
        self.assertEqual([p.name for p in creds.iterdir()], [FILE_NAME])
        self.assert_exit(self.secret_run(), 0)
        self.assertEqual(self.credentials(), {})
        self.assert_no_plaintext_file()

    def test_storing_again_replaces_the_value(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                self.assert_exit(self.store("old dummy"), 0)
                self.assert_exit(self.store(), 0)
                self.assert_exit(self.secret_run(), 0)

    def test_present_exits_0_with_an_item_and_3_without(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                self.reset_items()
                missing = self.present()
                self.assert_exit(missing, 3)
                self.assertIn(SERVICE, missing.stderr)
                self.seed_windows(backend, SERVICE)
                self.assert_exit(self.present(), 0)

    def test_a_value_that_does_not_read_back_fails(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                self.env["FAKE_WIN_MANGLE"] = "1"
                done = self.store()
                self.assert_exit(done, 1)
                self.assertIn(SERVICE, done.stderr)

    def test_dpapi_keeps_the_old_item_when_protect_fails(self):
        self.windows("dpapi")
        self.seed_windows("dpapi", SERVICE, "old dummy")
        before = self.dpapi_file(SERVICE).read_bytes()
        self.env["FAKE_WIN_PROTECT_ERROR"] = "5"
        self.assert_exit(self.store(), 1)
        self.assertEqual(self.dpapi_file(SERVICE).read_bytes(), before)

    def test_dpapi_keeps_the_old_item_when_the_write_fails_partway(self):
        skip_on_windows("the fake caps file size with `resource`, which Windows lacks")
        self.windows("dpapi")
        self.seed_windows("dpapi", SERVICE, "old dummy")
        before = self.dpapi_file(SERVICE).read_bytes()
        # Any file the script writes is cut off at 64 bytes.
        self.env["FAKE_WIN_FSIZE"] = "64"
        self.assert_exit(self.store("x" * 200), 1)
        self.assertEqual(self.dpapi_file(SERVICE).read_bytes(), before)
        self.assertEqual([p.name for p in self.dpapi_file(SERVICE).parent.iterdir()], [FILE_NAME])


class TestMismatch(WindowsCase):
    def mismatched(self):
        self.windows("wincred", session="ssh")
        self.seed_windows("wincred", SERVICE)

    def assert_mismatch(self, done):
        self.assert_exit(done, 1)
        self.assertIn(DPAPI_HINT, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertFalse(self.dpapi_file(SERVICE).exists())

    def test_read_fails_without_running_the_command(self):
        self.mismatched()
        self.assert_mismatch(self.secret_run(code="print('child ran')"))

    def test_store_fails(self):
        self.mismatched()
        self.assert_mismatch(self.store("another dummy"))

    def test_present_fails(self):
        self.mismatched()
        self.assert_mismatch(self.present())


class TestOversized(WindowsCase):
    def test_2561_bytes_in_wincred_is_refused_before_anything_is_written(self):
        self.windows("wincred")
        done = self.store("x" * 2561)
        self.assert_exit(done, 5)
        self.assertIn(DPAPI_HINT, done.stderr)
        self.assertEqual(self.credentials(), {})
        self.assertFalse(self.dpapi_file(SERVICE).exists())

    def test_2560_bytes_in_wincred_is_stored(self):
        self.windows("wincred")
        self.assert_exit(self.store("x" * 2560), 0)
        self.assertEqual(list(self.credentials()), [SERVICE])


class TestOffWindows(SecretCase):
    @unittest.skipIf(sys.platform == "win32", "needs a platform that is not Windows")
    def test_naming_a_windows_backend_fails_every_item_operation(self):
        calls = (
            ("secret-backend.py", "present", SERVICE),
            ("secret-run.py", SERVICE, "DEMO_TOKEN", "--", "true"),
            ("secret-store.py", SERVICE),
        )
        for backend in BACKENDS:
            self.env["AGENT_SECRET_BACKEND"] = backend
            named = self.run_script("secret-backend.py")
            with self.subTest(backend=backend, script="name"):
                self.assert_exit(named, 0)
                self.assertEqual(named.stdout, backend + "\n")
            for call in calls:
                with self.subTest(backend=backend, script=call[0]):
                    done = self.run_script(*call, stdin=VALUE + "\n")
                    self.assert_exit(done, 1)
                    self.assertIn(backend, done.stderr)
                    self.assert_hidden(done)
        self.assertEqual(self.calls(), [])


class TestLocalAppData(WindowsCase):
    def test_dpapi_without_localappdata_fails(self):
        for value in (None, ""):
            for call in (("secret-backend.py", "present", SERVICE), ("secret-store.py", SERVICE)):
                with self.subTest(value=value, script=call[0]):
                    self.windows("dpapi")
                    if value is None:
                        del self.env["LOCALAPPDATA"]
                    else:
                        self.env["LOCALAPPDATA"] = value
                    done = self.script(*call, stdin=VALUE + "\n")
                    self.assert_exit(done, 1)
                    self.assertIn("LOCALAPPDATA", done.stderr)
                    # An empty value must not turn into a path under the working directory.
                    self.assertFalse((self.root / "agent-team").exists())


class TestHelperCli(WindowsCase):
    def helper(self, *args, stdin=""):
        return self.run_script("secret_win.py", *args, stdin=stdin)

    def test_value_goes_in_on_stdin_and_comes_back_on_stdout(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                stored = self.helper("store", backend, SERVICE, stdin=VALUE)
                self.assert_exit(stored, 0)
                self.assert_hidden(stored)
                read = self.helper("read", backend, SERVICE)
                self.assert_exit(read, 0)
                self.assertEqual(read.stdout, VALUE)
                self.assertEqual(read.stderr, "")

    def test_present_and_read_exit_3_without_an_item(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                self.reset_items()
                for command in ("present", "read"):
                    done = self.helper(command, backend, SERVICE)
                    self.assert_exit(done, 3)
                    self.assertEqual(done.stdout, "")
                self.seed_windows(backend, SERVICE)
                found = self.helper("present", backend, SERVICE)
                self.assert_exit(found, 0)
                self.assertEqual(found.stdout, "")

    def test_probe_prints_the_backend_for_the_session(self):
        for session, backend in (("console", "wincred"), ("ssh", "dpapi")):
            with self.subTest(session=session):
                self.windows(session=session)
                done = self.helper("probe")
                self.assert_exit(done, 0)
                self.assertEqual(done.stdout, backend + "\n")


class TestSecretRunOnWindows(WindowsCase):
    def item_in(self, backend):
        self.windows(backend)
        self.seed_windows(backend, SERVICE)

    def test_child_gets_the_value_and_nothing_is_printed(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                done = self.secret_run()
                self.assert_exit(done, 0)
                self.assertEqual((done.stdout, done.stderr), ("", ""))

    def test_command_runs_as_a_child_process(self):
        # An exec keeps the test as the parent, and on Windows would lose the command's exit code.
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                done = self.secret_run(code="import os; print(os.getppid())")
                self.assert_exit(done, 0)
                self.assertNotEqual(int(done.stdout), os.getpid())

    def test_exit_code_is_the_commands(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                self.assert_exit(self.secret_run(code="import sys; sys.exit(7)"), 7)

    def test_missing_item_exits_3_without_running_the_command(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.windows(backend)
                done = self.secret_run(code="print('child ran')")
                self.assert_exit(done, 3)
                self.assertEqual(done.stdout, "")
                self.assertIn(SERVICE, done.stderr)

    def test_command_not_found_exits_127_without_the_value(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                done = self.script("secret-run.py", SERVICE, "DEMO_TOKEN", "--", "no-such-command-for-this-test")
                self.assert_exit(done, 127)
                self.assertIn("no-such-command-for-this-test", done.stderr)

    def test_command_that_cannot_start_exits_126(self):
        plain = self.root / "not-executable"
        plain.write_text("dummy")
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                done = self.script("secret-run.py", SERVICE, "DEMO_TOKEN", "--", str(plain))
                self.assert_exit(done, 126)
                self.assertIn(plain.name, done.stderr)

    def test_child_does_not_inherit_secret_backend(self):
        self.env["SECRET_BACKEND"] = "dummy-setting"
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.item_in(backend)
                done = self.secret_run(code="import os, sys; sys.exit(9 if 'SECRET_BACKEND' in os.environ else 0)")
                self.assert_exit(done, 0)


class TestUnpassableValues(WindowsCase):
    def test_a_wincred_value_that_is_not_printable_ascii_is_refused_without_showing_it(self):
        # UTF-16, as the Credential Manager UI stores it, and one with a byte that is not UTF-8.
        for text in ("ZQJ", "ZQJ\u00e9"):
            with self.subTest(text=text):
                self.windows("wincred")
                self.seed_windows("wincred", SERVICE, text.encode("utf-16-le"))
                done = self.secret_run(code="print('child ran')")
                self.assert_exit(done, 1)
                self.assertEqual(done.stdout, "")
                self.assertIn(SERVICE, done.stderr)
                self.assertIn("secret-store.py", done.stderr)
                for leak in ("Traceback", "ZQJ", "Z\x00", "0xe9", "\u00e9"):
                    self.assertNotIn(leak, done.stderr)


class TestDpapiServiceNames(WindowsCase):
    def test_a_name_that_is_not_a_plain_file_name_is_refused(self):
        names = [f"agent-team/a{char}b" for char in ":<>|?*"] + ["agent-team/token.", "agent-team/../token", ".."]
        self.windows("dpapi")
        for name in names:
            for call in (("secret-store.py", name), ("secret-backend.py", "present", name)):
                with self.subTest(name=name, script=call[0]):
                    done = self.script(*call, stdin=VALUE + "\n")
                    self.assert_exit(done, 5)
                    self.assertNotIn("Traceback", done.stderr)
        self.assertFalse((self.root / "localappdata").exists())


@unittest.skipIf(sys.platform == "win32", "the planted programs are shell scripts")
class TestProgramSearchOnWindows(WindowsCase):
    def setUp(self):
        super().setUp()
        self.windows("wincred")
        self.seed_windows("wincred", SERVICE)

    def program(self, folder, name, marker):
        write_executable(folder / name, f'#!/bin/sh\necho {marker} "$0"\n')

    def run_named(self, command):
        # "" and "." are how PATH names the working directory, where the scripts run from.
        self.env["PATH"] = os.pathsep.join(["", ".", str(self.bin), os.environ["PATH"]])
        return self.script("secret-run.py", SERVICE, "DEMO_TOKEN", "--", command)

    def test_a_bare_name_runs_the_program_on_path_and_not_the_one_in_the_working_directory(self):
        cases = (("demo-a", "demo-a.exe"), ("demo-b", "demo-b.com"), ("demo-c.exe", "demo-c.exe"))
        for command, file in cases:
            with self.subTest(command=command):
                self.program(self.root, file, "planted")
                self.program(self.bin, file, "real")
                done = self.run_named(command)
                self.assert_exit(done, 0)
                self.assertEqual(done.stdout, f"real {self.bin / file}\n")

    def test_a_name_only_in_the_working_directory_exits_127(self):
        self.program(self.root, "demo-tool.exe", "planted")
        for command in ("demo-tool", "demo-tool.exe"):
            with self.subTest(command=command):
                done = self.run_named(command)
                self.assert_exit(done, 127)
                self.assertEqual(done.stdout, "")
                self.assertIn(command, done.stderr)


class TestInstalledDirectory(WindowsCase):
    def test_no_pycache_is_written_beside_the_scripts(self):
        installed = self.root / "installed"
        shutil.copytree(SCRIPTS, installed, ignore=shutil.ignore_patterns("__pycache__"))
        self.windows("wincred")
        self.seed_windows("wincred", SERVICE)
        del self.env["PYTHONDONTWRITEBYTECODE"]
        done = self.run_script(installed / "secret-backend.py", "present", SERVICE)
        self.assert_exit(done, 0)
        self.assertFalse((installed / "__pycache__").exists())


if __name__ == "__main__":
    unittest.main()
