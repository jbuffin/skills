"""preflight.py checks the secret backend on every run, records it in the settings file and checks each item."""

import os
import stat
import subprocess
import sys
import unittest

from secret_world import SCRIPTS, TOOL, VALUE, write_executable
from test_preflight import BACKEND, PREFIX, PreflightCase

from evals.helpers import skip_on_windows

BACKENDS = (BACKEND,) if sys.platform == "win32" else tuple(TOOL)
SERVICE = PREFIX + "token"


class BackendCase(PreflightCase):
    def world(self, *tools):
        """PATH holds only a git that passes and these CLIs, with no backend named."""
        if sys.platform == "win32":
            self.env.pop("AGENT_SECRET_BACKEND", None)
            return
        for leftover in (*self.bin.iterdir(), *self.stores.iterdir(), *self.creds_dir().glob("*")):
            leftover.unlink()
        self.store_file.write_text("[]")
        self.log_file.write_text("")
        self.use(*tools)
        write_executable(self.bin / "git", "#!/bin/sh\nexit 0\n")

    def pick_world(self, backend):
        self.world(*([TOOL[backend]] if backend in TOOL else []))
        self.env["AGENT_SECRET_BACKEND"] = backend

    def stock(self, backend, service):
        if sys.platform == "win32":
            self.put(service, VALUE)
        else:
            self.seed(backend, service)

    def text(self, name="team.env"):
        return (self.dir / name).read_text()

    def settings_lines(self, name="team.env"):
        return self.text(name).splitlines()


class TestBackendCheck(BackendCase):
    def test_every_preflight_checks_the_backend_even_with_no_secrets(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.pick_world(backend)
                self.settings("REQUIRED_TOOLS=git")
                done = self.preflight()
                self.assert_exit(done, 0)
                self.line(done, "OK", "secret backend", backend)

    def test_no_backend_fails_naming_the_packages_and_writes_nothing(self):
        skip_on_windows("Windows always has wincred or dpapi, so detection never finds no backend")
        self.world()
        self.settings(f'SECRETS="{PREFIX}a {PREFIX}b"')
        before = self.text()
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        line = self.line(done, "FAIL", "libsecret-tools", "keyutils")
        self.assertNotIn("plaintext", line.lower())
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.text(), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["team.env"])

    def test_no_backend_fails_even_with_no_secrets(self):
        skip_on_windows("Windows always has wincred or dpapi, so detection never finds no backend")
        self.world()
        self.settings("REQUIRED_TOOLS=git")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "libsecret-tools", "keyutils")

    def test_an_unknown_override_fails_naming_it(self):
        self.world()
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.settings(f"SECRETS={SERVICE}")
        before = self.text()
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "no-such-backend")
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.text(), before)

    def test_an_unknown_recorded_name_fails_naming_it_and_leaves_the_file_alone(self):
        self.world()
        self.settings("SECRET_BACKEND=bogus-backend", "REQUIRED_TOOLS=git")
        before = self.text()
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "bogus-backend")
        self.assertEqual(self.text(), before)

    def test_the_recorded_backend_is_the_one_checked(self):
        # secret-tool answers too, and detection ranks it above keyctl.
        self.world("secret-tool", "keyctl")
        # on Windows the console session detects wincred, and the item is in dpapi
        recorded = "dpapi" if sys.platform == "win32" else "keyctl"
        self.settings(f"SECRET_BACKEND={recorded}", f"SECRETS={SERVICE}")
        self.stock(recorded, SERVICE)
        done = self.preflight()
        self.assert_exit(done, 0)
        self.line(done, "OK", recorded, SERVICE)
        if sys.platform != "win32":
            self.assertEqual([c for c in self.tool_calls("secret-tool") if SERVICE in c["argv"]], [])

    def test_no_child_gets_a_bare_secret_backend(self):
        skip_on_windows("it watches the environment keyctl is run with, and keyctl is a Linux backend")
        self.world("keyctl")
        # This git finds no identity when it sees the variable.
        write_executable(self.bin / "git", '#!/bin/sh\n[ -z "${SECRET_BACKEND+set}" ] && echo dummy@example.com\n')
        self.env["SECRET_BACKEND"] = "keyctl"
        self.settings("SECRET_BACKEND=keyctl", f"REPO={self.dir}", f"SECRETS={SERVICE}")
        self.seed("keyctl", SERVICE)
        done = self.preflight()
        self.assert_exit(done, 0)
        self.line(done, "OK", "git identity")
        self.assertEqual({c["secret_backend"] for c in self.tool_calls("keyctl")}, {None})

    def test_the_override_beats_the_recorded_backend(self):
        self.pick_world(BACKEND)
        self.settings(f"SECRET_BACKEND={'wincred' if sys.platform == 'win32' else 'keyctl'}", f"SECRETS={SERVICE}")
        self.put(SERVICE, VALUE)
        done = self.preflight()
        self.assert_exit(done, 0)
        self.line(done, "OK", BACKEND, SERVICE)
        if sys.platform != "win32":
            self.assertEqual(self.tool_calls("keyctl"), [])

    def test_no_present_check_runs_before_the_backend_passes(self):
        self.world("keyctl")
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.settings(f"SECRETS={SERVICE}")
        self.preflight()
        self.assertEqual(self.calls(), [])


class TestPresentChecks(BackendCase):
    def test_a_present_item_is_ok_for_every_backend(self):
        for backend in BACKENDS:
            with self.subTest(backend=backend):
                self.pick_world(backend)
                self.settings(f"SECRETS={SERVICE}")
                self.stock(backend, SERVICE)
                done = self.preflight()
                self.assert_exit(done, 0)
                self.line(done, "OK", backend, SERVICE)
                self.assert_hidden(done)

    def test_a_missing_item_fails_with_the_store_command_for_every_backend(self):
        # secret-store.py refuses op and bw.
        for backend in (b for b in BACKENDS if b not in ("op", "bw")):
            with self.subTest(backend=backend):
                self.pick_world(backend)
                self.settings(f"SECRETS={SERVICE}")
                done = self.preflight()
                self.assert_exit(done, 1)
                line = self.line(done, "FAIL", backend, SERVICE, "secret-store.py")
                self.assertTrue(line.endswith(SERVICE), line)

    def test_a_missing_bw_item_does_not_point_at_secret_store(self):
        skip_on_windows("bw installs as an npm .cmd shim, which a bare-name launch on Windows cannot start")
        self.pick_world("bw")
        self.settings(f"SECRETS={SERVICE}")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertNotIn("secret-store.py", self.line(done, "FAIL", "bw", SERVICE))

    def test_a_secret_backend_failure_relays_the_helpers_reason(self):
        skip_on_windows("it fails secret-service and keyctl, which are Linux backends")
        cases = (("secret-service", (), {}), ("keyctl", ("keyctl",), {"FAKE_KEYCTL_MODE": "error"}))
        for backend, tools, mode in cases:
            with self.subTest(backend=backend):
                self.world(*tools)
                self.env.update(mode, AGENT_SECRET_BACKEND=backend)
                self.settings(f"SECRETS={SERVICE}")
                helper = self.run_script("secret-backend.py", "present", SERVICE)
                self.assert_exit(helper, 1)
                done = self.preflight()
                self.assert_exit(done, 1)
                self.line(done, "FAIL", SERVICE, helper.stderr.strip().split("\n")[-1])

    def test_a_secret_backend_failure_is_a_fail_naming_the_secret_backend(self):
        skip_on_windows("it fails secret-service and keyctl, which are Linux backends")
        for backend, tool in (("secret-service", "SECRET_TOOL"), ("keyctl", "KEYCTL")):
            with self.subTest(backend=backend):
                self.pick_world(backend)
                self.env[f"FAKE_{tool}_MODE"] = "unreachable" if backend == "secret-service" else "error"
                self.settings(f"SECRETS={SERVICE}")
                done = self.preflight()
                self.assert_exit(done, 1)
                line = self.line(done, "FAIL", "secret backend", SERVICE)
                self.assertNotIn("secret-store.py", line)

    def test_each_service_is_checked_once_and_the_value_is_never_stored_in_a_file(self):
        skip_on_windows("it checks keyctl, a Linux backend")
        self.pick_world("keyctl")
        self.settings(f"SECRETS={PREFIX}a {PREFIX}b")
        self.seed("keyctl", PREFIX + "a")
        self.seed("keyctl", PREFIX + "b")
        done = self.preflight()
        self.assert_exit(done, 0)
        self.line(done, "OK", PREFIX + "a")
        self.line(done, "OK", PREFIX + "b")
        self.assert_hidden(done)
        self.assert_no_plaintext_file()


class TestKeyctlWarning(BackendCase):
    def test_keyctl_warns_that_secrets_are_lost_on_reboot(self):
        skip_on_windows("keyctl is a Linux backend")
        for secrets in ("", SERVICE):
            with self.subTest(secrets=secrets):
                self.pick_world("keyctl")
                self.settings(f"SECRETS={secrets}")
                if secrets:
                    self.seed("keyctl", SERVICE)
                done = self.preflight()
                self.assert_exit(done, 0)
                self.line(done, "WARN", "keyctl", "secret-store.py")

    def test_other_backends_give_no_keyctl_warning(self):
        for backend in (b for b in BACKENDS if b != "keyctl"):
            with self.subTest(backend=backend):
                self.pick_world(backend)
                self.settings("REQUIRED_TOOLS=git")
                done = self.preflight()
                self.assert_exit(done, 0)
                self.assertEqual([w for w in self.lines(done, "WARN") if "keyctl" in w], [])


class TestRecording(BackendCase):
    def test_the_name_is_appended_and_no_other_line_changes(self):
        self.pick_world(BACKEND)
        self.settings("# note", "REQUIRED_TOOLS=git", 'REPO=""')
        done = self.preflight()
        self.assert_exit(done, 0)
        self.assertEqual(
            self.settings_lines(), ["# note", "REQUIRED_TOOLS=git", 'REPO=""', f"SECRET_BACKEND={BACKEND}"]
        )

    def test_a_file_with_no_final_newline_still_gets_its_own_line(self):
        self.pick_world(BACKEND)
        (self.dir / "team.env").write_text("REQUIRED_TOOLS=git")
        self.preflight()
        self.assertEqual(self.settings_lines(), ["REQUIRED_TOOLS=git", f"SECRET_BACKEND={BACKEND}"])

    def test_an_existing_line_is_replaced_in_place(self):
        self.pick_world(BACKEND)
        self.settings("A=1", "SECRET_BACKEND=keyctl", "B=2")
        self.preflight()
        self.assertEqual(self.settings_lines(), ["A=1", f"SECRET_BACKEND={BACKEND}", "B=2"])

    def test_every_matching_line_collapses_into_one_where_the_first_was(self):
        self.pick_world(BACKEND)
        self.settings("A=1", "export SECRET_BACKEND=pass", "B=2", "  SECRET_BACKEND=op", "C=3")
        self.preflight()
        self.assertEqual(self.settings_lines(), ["A=1", f"SECRET_BACKEND={BACKEND}", "B=2", "C=3"])

    def test_a_commented_line_is_not_replaced(self):
        self.pick_world(BACKEND)
        self.settings("# SECRET_BACKEND=pass", "A=1")
        self.preflight()
        self.assertEqual(self.settings_lines(), ["# SECRET_BACKEND=pass", "A=1", f"SECRET_BACKEND={BACKEND}"])

    def test_what_is_recorded_is_the_name_the_helper_printed(self):
        named = "dpapi" if sys.platform == "win32" else "keyctl"
        self.world("keyctl")
        self.env["AGENT_SECRET_BACKEND"] = named
        self.settings(
            "SECRET_BACKEND=wincred" if sys.platform == "win32" else f"SECRET_BACKEND={BACKEND}", "REQUIRED_TOOLS=git"
        )
        self.preflight()
        self.assertEqual(self.settings_lines(), [f"SECRET_BACKEND={named}", "REQUIRED_TOOLS=git"])

    def test_a_second_run_changes_nothing(self):
        self.pick_world(BACKEND)
        self.settings("REQUIRED_TOOLS=git")
        self.preflight()
        first = self.text()
        self.preflight()
        self.assertEqual(self.text(), first)

    def test_the_file_keeps_its_mode_and_leaves_no_temp_file(self):
        skip_on_windows("Windows has no POSIX file modes to keep")
        self.pick_world(BACKEND)
        for mode in (0o600, 0o640):
            with self.subTest(mode=oct(mode)):
                path = self.settings("REQUIRED_TOOLS=git")
                path.chmod(mode)
                self.preflight()
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
                self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["team.env"])

    def test_a_symlink_at_the_temp_name_is_not_followed(self):
        skip_on_windows("Windows has no execv that keeps the pid, and creating a symlink needs a privilege")
        self.pick_world(BACKEND)
        self.settings("REQUIRED_TOOLS=git")
        victim = self.root / "victim"
        victim.write_text("untouched\n")
        # execv keeps the pid, so the planted name can use the one preflight runs as.
        code = (
            "import os, sys; script, folder, victim = sys.argv[1:]; "
            "os.symlink(victim, f'{folder}/team.env.{os.getpid()}.new'); "
            "os.execv(sys.executable, [sys.executable, script, folder])"
        )
        done = subprocess.run(
            [sys.executable, "-c", code, str(SCRIPTS / "preflight.py"), str(self.dir), str(victim)],
            capture_output=True,
            text=True,
            env=self.env,
            timeout=60,
            check=False,
        )
        self.assert_exit(done, 0)
        self.assertEqual(victim.read_text(), "untouched\n")
        self.assertFalse((self.dir / "team.env").is_symlink())
        self.assertIn(f"SECRET_BACKEND={BACKEND}", self.settings_lines())

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root writes to a read-only directory")
    def test_a_file_that_cannot_be_written_warns_and_the_other_checks_still_run(self):
        skip_on_windows("a Windows directory mode does not stop a write")
        self.pick_world(BACKEND)
        path = self.settings(f"SECRETS={SERVICE}")
        self.put(SERVICE, VALUE)
        (self.dir / "app.env").write_text("KEY=value\n")
        before = self.text()
        self.dir.chmod(0o555)
        self.addCleanup(self.dir.chmod, 0o755)
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "WARN", "SECRET_BACKEND", str(path))
        self.line(done, "OK", BACKEND, SERVICE)
        self.line(done, "FAIL", "plaintext env file app.env")
        self.assertEqual(self.text(), before)

    def test_preflight_env_is_recorded_when_there_is_no_team_env(self):
        self.pick_world(BACKEND)
        self.settings("REQUIRED_TOOLS=git", name="preflight.env")
        self.preflight()
        self.assertEqual(self.settings_lines("preflight.env"), ["REQUIRED_TOOLS=git", f"SECRET_BACKEND={BACKEND}"])

    def test_team_env_is_the_one_recorded_when_both_exist(self):
        self.pick_world(BACKEND)
        self.settings("A=1")
        self.settings("B=2", name="preflight.env")
        self.preflight()
        self.assertIn(f"SECRET_BACKEND={BACKEND}", self.settings_lines())
        self.assertEqual(self.settings_lines("preflight.env"), ["B=2"])

    def test_the_file_given_is_the_one_recorded(self):
        self.pick_world(BACKEND)
        path = self.settings("REQUIRED_TOOLS=git", name="custom.env")
        done = self.preflight(str(path))
        self.assertEqual(self.settings_lines("custom.env"), ["REQUIRED_TOOLS=git", f"SECRET_BACKEND={BACKEND}"])
        self.assertNotIn("team.env", [p.name for p in self.dir.iterdir()], done.stdout)

    def test_with_no_settings_file_nothing_is_written_and_the_line_says_so(self):
        self.pick_world(BACKEND)
        done = self.preflight()
        self.assert_exit(done, 0)
        self.line(done, "OK", "secret backend", BACKEND)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_a_failed_backend_check_records_nothing(self):
        self.world()
        if sys.platform == "win32":
            self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.settings("REQUIRED_TOOLS=git")
        before = self.text()
        self.preflight()
        self.assertEqual(self.text(), before)

    def test_a_secret_value_never_reaches_the_settings_file(self):
        self.pick_world(BACKEND)
        self.settings(f"SECRETS={SERVICE}")
        self.put(SERVICE, VALUE)
        done = self.preflight()
        self.assert_exit(done, 0)
        self.assert_hidden(done)
        self.assert_no_plaintext_file()
