"""The Codex driver's preflight proves the sandbox holds and codex is logged in, and names one fix when not."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import FAKE_BWRAP, FAKE_LOGGER, SCRIPTS, WorldCase

PREFLIGHT = SCRIPTS / "drivers" / "codex" / "preflight.py"
RULES = (
    'prefix_rule(pattern=["git", "add"], decision="allow")\nprefix_rule(pattern=["git", "commit"], decision="allow")\n'
)
READ_ONLY = 'sandbox_mode="read-only"'
WORKSPACE_WRITE = 'sandbox_mode="workspace-write"'
DOCS = "https://developers.openai.com/codex/sandboxing"
# a Rust panic as codex prints it: an empty line, the panic header, then the message
FIRST = "bubblewrap is unavailable: sandbox-broke-first-line"
SECOND = "sandbox-broke-second-line"
PANIC = f"\nthread 'main' (12345) panicked at linux-sandbox/src/launcher.rs:68:13:\n{FIRST}\n{SECOND}\n"
CLONE = "kernel.unprivileged_userns_clone"
MAX_NS = "user.max_user_namespaces"
APPARMOR = "kernel.apparmor_restrict_unprivileged_userns"
OK = 0
FAILED = 1


# preflight reads the Windows sandbox level there instead; test_codex_windows_sandbox covers that
posix_sandbox = unittest.skipIf(sys.platform == "win32", "Windows has no bubblewrap, AppArmor or sysctl to probe")


def starting(prefix, out):
    return [line for line in out.splitlines() if line.startswith(prefix)]


class PreflightCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness="codex")
        subprocess.run(["git", "init", "-q", str(self.w.checkout)], check=True)
        rules = self.w.home / ".codex" / "rules"
        rules.mkdir(parents=True)
        (rules / "default.rules").write_text(RULES)
        self.tmp = self.w.root / "tmp"
        self.tmp.mkdir()
        self.w.install("sudo", FAKE_LOGGER, tool="sudo", answer="")

    def preflight(self, **env):
        settings = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "TMPDIR": str(self.tmp)}
        done = self.w.run(PREFLIGHT, self.w.team, ship=None, **{**settings, **env})
        self.assertNotIn("Traceback", done.err)
        return done

    def codex(self, command):
        return [c for c in self.w.calls("codex") if c["argv"][:1] == [command]]

    def assert_probed_both_modes(self):
        argvs = [c["argv"] for c in self.codex("sandbox")]
        for mode in (READ_ONLY, WORKSPACE_WRITE):
            self.assertEqual(sum(mode in argv for argv in argvs), 1, argvs)

    def assert_only_login_status(self):
        self.assertEqual([c["argv"] for c in self.codex("login")], [["login", "status"]])


@posix_sandbox
class TestPassing(PreflightCase):
    def assert_clean_pass(self, done):
        self.assertEqual(done.code, OK, done.text)
        self.assert_probed_both_modes()
        self.assert_only_login_status()
        self.assertEqual(starting("FAIL", done.out) + starting("WARN", done.out), [])
        self.assertTrue(starting("OK", done.out), done.out)
        self.assertEqual(self.w.calls("sysctl"), [])

    def test_with_bwrap_on_path_both_probes_pass_without_reading_system_state(self):
        self.w.install("bwrap", FAKE_BWRAP)
        self.assert_clean_pass(self.preflight())

    def test_without_bwrap_on_path_a_pass_carries_no_warning(self):
        path = f"{self.w.bin}:{Path(sys.executable).parent}"
        git = self.w.bin / "git"
        git.symlink_to(shutil.which("git"))
        if shutil.which("bwrap", path=path):
            self.skipTest("the interpreter's directory holds a bwrap")
        self.assert_clean_pass(self.preflight(PATH=path))


@posix_sandbox
class TestProbes(PreflightCase):
    def assert_sandbox_failed(self, done):
        self.assertEqual(done.code, FAILED, done.text)
        self.assert_probed_both_modes()
        self.assertTrue(starting("FAIL", done.out), done.out)
        self.assertEqual(list(self.tmp.iterdir()), [], "preflight removes its probe directory")
        self.assertEqual(self.w.calls("sudo"), [])

    def test_a_write_that_goes_through_read_only_fails(self):
        self.w.ctl_write("codex.sandbox.read-only", "allow")
        self.assert_sandbox_failed(self.preflight())

    def test_a_write_that_lands_fails_even_when_the_read_only_run_exits_non_zero(self):
        self.w.ctl_write("codex.sandbox.read-only", "allow-fail")
        self.assert_sandbox_failed(self.preflight())

    def test_a_read_only_run_that_is_not_refused_fails_even_with_nothing_written(self):
        self.w.ctl_write("codex.sandbox.read-only", "noop")
        self.assert_sandbox_failed(self.preflight())

    def test_a_workspace_write_run_that_exits_non_zero_fails(self):
        self.w.ctl_write("codex.sandbox.workspace-write.rc", "1")
        self.assert_sandbox_failed(self.preflight())


@posix_sandbox
class TestFix(PreflightCase):
    def setUp(self):
        super().setUp()
        self.w.ctl_write("codex.sandbox.workspace-write.rc", "101")
        self.w.ctl_write("codex.sandbox.stderr", PANIC)

    def sysctls(self, values):
        for key in (CLONE, MAX_NS, APPARMOR):
            (self.w.ctl / f"sysctl.{key}").unlink(missing_ok=True)
        for key, value in values.items():
            self.w.ctl_write(f"sysctl.{key}", value)

    def fix(self, marker, **env):
        """The one FAIL line that carries `marker`, and the whole output."""
        done = self.preflight(**env)
        self.assertEqual(done.code, FAILED, done.text)
        lines = [x for x in starting("FAIL", done.out) if marker.lower() in x.lower()]
        self.assertEqual(len(lines), 1, done.out)
        self.assertEqual(self.w.calls("sudo"), [])
        return lines[0], done.out

    def without_bwrap(self):
        path = f"{self.w.bin}:{Path(sys.executable).parent}"
        if shutil.which("bwrap", path=path):
            self.skipTest("the interpreter's directory holds a bwrap")
        # no git on this PATH, so leave the hooks check nothing to read
        self.w.write_team_env(harness="codex", repo=False)
        return path

    def test_no_bwrap_and_user_namespaces_off_says_to_install_bubblewrap(self):
        path = self.without_bwrap()
        cases = {
            "clone is 0": {CLONE: "0", MAX_NS: "15000"},
            "max is 0 on a kernel without the clone key": {MAX_NS: "0"},
            "ahead of the AppArmor restriction": {CLONE: "0", APPARMOR: "1"},
        }
        for case, values in cases.items():
            with self.subTest(case):
                self.sysctls(values)
                line, out = self.fix("apt install bubblewrap", PATH=path)
                self.assertIn("dnf install bubblewrap", line)
                self.assertNotIn("apparmor", out.lower())

    def assert_apparmor_fix(self, **env):
        line, out = self.fix("apparmor", **env)
        self.assertIn(DOCS, line)
        for unwanted in ("sysctl -w", "=0", FIRST):
            self.assertNotIn(unwanted, out)
        return line

    def test_an_apparmor_restriction_says_to_add_the_bwrap_profile_and_never_to_lift_it(self):
        self.w.install("bwrap", FAKE_BWRAP)
        self.sysctls({CLONE: "1", MAX_NS: "15000", APPARMOR: "1"})
        self.assertNotIn("install", self.assert_apparmor_fix())

    def test_an_apparmor_restriction_is_named_without_bwrap_when_user_namespaces_are_on(self):
        path = self.without_bwrap()
        self.sysctls({CLONE: "1", MAX_NS: "15000", APPARMOR: "1"})
        line = self.assert_apparmor_fix(PATH=path)
        self.assertIn("apt install bubblewrap", line)
        self.assertIn("dnf install bubblewrap", line)

    def test_a_read_only_failure_also_gets_a_fix(self):
        self.w.ctl_write("codex.sandbox.workspace-write.rc", "0")
        self.w.ctl_write("codex.sandbox.read-only", "allow-fail")
        self.w.install("bwrap", FAKE_BWRAP)
        self.sysctls({APPARMOR: "1"})
        self.assert_apparmor_fix()

    def assert_stderr_fix(self, **env):
        line, out = self.fix(FIRST, **env)
        self.assertIn(DOCS, line)
        for unwanted in (SECOND, "panicked at", "apt install", "apparmor", "Operation not permitted"):
            self.assertNotIn(unwanted.lower(), out.lower())

    def test_any_other_failure_shows_the_failing_runs_first_message_line_and_the_docs(self):
        self.w.install("bwrap", FAKE_BWRAP)
        cases = {
            "nothing restricted": {CLONE: "1", MAX_NS: "15000", APPARMOR: "0"},
            "user namespaces off but bwrap present": {CLONE: "0", MAX_NS: "0"},
        }
        for case, values in cases.items():
            with self.subTest(case):
                self.sysctls(values)
                self.assert_stderr_fix()

    def test_a_silent_read_only_run_does_not_hide_the_workspace_write_message(self):
        self.w.ctl_write("codex.sandbox.read-only", "allow")
        self.w.install("bwrap", FAKE_BWRAP)
        line, _ = self.fix(FIRST)
        self.assertIn(DOCS, line)

    def test_the_copied_message_line_is_printable_and_short(self):
        self.w.ctl_write("codex.sandbox.stderr", "\x1b[31mcoloured-failure " + "x" * 2000 + "\n")
        self.w.install("bwrap", FAKE_BWRAP)
        line, out = self.fix("coloured-failure")
        self.assertNotIn("\x1b", out)
        self.assertLess(len(line), 700)

    def test_sysctls_that_cannot_be_read_count_as_not_set(self):
        path = self.without_bwrap()
        with self.subTest("unknown keys"):
            self.assert_stderr_fix(PATH=path)
        with self.subTest("no sysctl on PATH"):
            (self.w.bin / "sysctl").unlink()
            if shutil.which("sysctl", path=path):
                self.skipTest("the interpreter's directory holds a sysctl")
            self.assert_stderr_fix(PATH=path)


class TestLogin(PreflightCase):
    def test_no_login_fails_naming_both_headless_fixes_and_never_logs_in(self):
        self.w.ctl_write("codex.login.rc", "1")
        done = self.preflight()
        self.assertEqual(done.code, FAILED, done.text)
        self.assert_only_login_status()
        fails = starting("FAIL", done.out)
        if sys.platform == "win32":
            # preflight also fails the sandbox level check there, which this test doesn't set up
            fails = [line for line in fails if "login" in line]
        [line] = fails
        self.assertIn("codex login --device-auth", line)
        self.assertIn("printenv OPENAI_API_KEY | codex login --with-api-key", line)


class TestEnvironment(PreflightCase):
    def test_probes_and_login_get_the_codex_home_other_codex_calls_get(self):
        team_home = str(self.w.root / "team-codex")
        self.w.write_team_env(harness="codex", extra=[f"CODEX_HOME={team_home}"])
        cases = {
            "the caller exports one, so team.env's replaces it": (
                {"CODEX_HOME": str(self.w.home / ".codex")},
                team_home,
            ),
            "the caller exports none, so none is added": ({}, None),
        }
        for case, (env, want) in cases.items():
            with self.subTest(case):
                (self.w.ctl / "codex.log").unlink(missing_ok=True)
                self.preflight(**env)
                calls = self.codex("sandbox") + self.codex("login")
                self.assertEqual([c["codex_home"] for c in calls], [want] * 3)


if __name__ == "__main__":
    unittest.main()
