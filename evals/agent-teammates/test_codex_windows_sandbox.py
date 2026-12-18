"""The Codex driver on Windows: its sandbox level, what preflight says of it, and which read-only turns it refuses."""

import getpass
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import FAKE_CODEX, SCRIPTS, WorldCase

from evals.helpers import run_script, write_fake

CODEX_DRIVER = SCRIPTS / "drivers" / "codex"
DETECTOR = CODEX_DRIVER / "sandbox_level.py"
PREFLIGHT = CODEX_DRIVER / "preflight.py"
LAUNCH = CODEX_DRIVER / "launch.py"
SEND = CODEX_DRIVER / "send.py"
LEVELS = ("none", "unelevated", "mxc", "elevated")
# the two ways the detector's run fails over SSH: Python's ctypes crashing, and Codex's own sandbox timing out
CRASH = (
    "Traceback (most recent call last):\n"
    '  File "sandbox_level.py", line 12, in <module>\n'
    "    import ctypes\n"
    "ImportError: DLL load failed while importing _ctypes: A dynamic link library (DLL) initialization routine failed."
)
TIMEOUT = "windows sandbox failed: timed out after 15000ms connecting runner pipe-in"
FAILED_RUNS = {"the detector crashing": CRASH, "codex's sandbox timing out": TIMEOUT}
READ_ONLY = 'sandbox_mode="read-only"'
WORKSPACE_WRITE = 'sandbox_mode="workspace-write"'
THREAD = "0b8f7c52-6a1e-4d3b-9c40-2f6e1a7d5b93"
UUID_LINE = re.compile(r"[0-9a-f-]{36} -")
MODEL = "gpt-5.5"
RULES = (
    'prefix_rule(pattern=["git", "add"], decision="allow")\nprefix_rule(pattern=["git", "commit"], decision="allow")\n'
)

# the fake `codex` answers the detector's run with ctl/codex.sandbox.level, exits with ctl/codex.sandbox.level.rc and
# writes ctl/codex.sandbox.level.stderr to stderr
ANCHOR = '    command = args[args.index("--") + 1 :]\n'
DETECTOR_ANSWER = (
    ANCHOR
    + f"""    if 'sandbox_mode="read-only"' in args and "{DETECTOR.name}" in map(os.path.basename, command):
        print(read("codex.sandbox.level"))
        sys.stderr.write(read("codex.sandbox.level.stderr"))
        sys.exit(int(read("codex.sandbox.level.rc", "0")))
"""
)

# the faked platform can't stand in there: the runner refuses a turn's breakaway, and a plain .cmd fake isn't run
needs_faked_windows = unittest.skipIf(
    sys.platform == "win32", "a real Windows runner can't start a turn or run the plain .cmd fake codex"
)


def starting(prefix, out):
    return [line for line in out.splitlines() if line.startswith(prefix)]


def is_detector_call(argv):
    return argv[:1] == ["sandbox"] and any(Path(arg).name == DETECTOR.name for arg in argv)


class TestClassification(unittest.TestCase):
    """The pure function, on facts a test makes up."""

    def classify(self, app_container=False, restricted=False, user="lead", caller="lead"):
        if not DETECTOR.is_file():
            self.fail(f"no level detector at {DETECTOR}")
        spec = importlib.util.spec_from_file_location("sandbox_level_under_test", DETECTOR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.classify(app_container=app_container, restricted=restricted, user=user, caller=caller)

    def test_each_level_from_its_own_fact(self):
        cases = {
            "none": {},
            "unelevated": {"restricted": True},
            "mxc": {"app_container": True},
            "elevated": {"user": "CodexSandboxUser"},
        }
        for level, facts in cases.items():
            with self.subTest(level):
                self.assertEqual(self.classify(**facts), level)

    def test_an_app_container_wins_over_everything(self):
        self.assertEqual(self.classify(app_container=True, restricted=True, user="CodexSandboxUser"), "mxc")

    def test_a_different_user_with_a_restricted_token_is_elevated(self):
        self.assertEqual(self.classify(restricted=True, user="CodexSandboxUser"), "elevated")

    def test_user_names_that_differ_only_in_case_are_the_same_user(self):
        self.assertEqual(self.classify(user="Lead", caller="lEAD"), "none")
        self.assertEqual(self.classify(user="LEAD", caller="lead", restricted=True), "unelevated")

    def test_an_unreadable_fact_never_gives_a_level_above_none(self):
        cases = {
            "app container": {"app_container": None, "restricted": True, "user": "CodexSandboxUser"},
            "restricted": {"restricted": None},
            "own user": {"user": None, "restricted": True},
            "own user empty": {"user": ""},
            "caller's user empty": {"caller": ""},
        }
        for case, facts in cases.items():
            with self.subTest(case):
                self.assertIn(self.classify(**facts), (None, "none"))


class TestDetectorScript(unittest.TestCase):
    def detect(self):
        self.assertTrue(DETECTOR.is_file(), f"no level detector at {DETECTOR}")
        return run_script(DETECTOR, getpass.getuser(), capture_output=True, text=True, timeout=60)

    @unittest.skipUnless(os.name == "nt", "the token facts are read with Win32 calls")
    def test_on_windows_it_reads_its_own_process_and_prints_one_level(self):
        done = self.detect()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(done.stdout.strip(), LEVELS)

    @unittest.skipIf(os.name == "nt", "Windows can read the facts")
    def test_where_the_facts_cannot_be_read_it_exits_non_zero_and_names_no_level(self):
        done = self.detect()
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertNotIn(done.stdout.strip(), LEVELS)


class SandboxCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness="codex")
        source = FAKE_CODEX.format(python=sys.executable)
        self.assertIn(ANCHOR, source)
        write_fake(self.w.bin, "codex", source.replace(ANCHOR, DETECTOR_ANSWER, 1))

    def level(self, printed, rc=0, stderr=""):
        self.w.ctl_write("codex.sandbox.level", printed)
        self.w.ctl_write("codex.sandbox.level.rc", str(rc))
        self.w.ctl_write("codex.sandbox.level.stderr", stderr)

    def assert_detector_failure(self, line, stderr, stdout=""):
        """A line that says the detector run failed, quotes its last stderr (else stdout) line and sets no setting."""
        quoted = next((text.splitlines()[-1] for text in (stderr, stdout) if text.strip()), "no output")
        self.assertIn("detector", line)
        self.assertIn(quoted, line)
        self.assertNotIn("windows.sandbox", line)

    def argvs(self, command):
        return [c["argv"] for c in self.w.calls("codex") if c["argv"][:1] == [command]]

    def detector_calls(self):
        return [argv for argv in self.argvs("sandbox") if is_detector_call(argv)]

    def assert_detector_runs_in(self, folder):
        (cwd,) = [c["cwd"] for c in self.w.calls("codex") if is_detector_call(c["argv"])]
        self.assertTrue(os.path.samefile(cwd, folder), cwd)

    def assert_detector_argv(self, argv):
        self.assertEqual(argv[:4], ["sandbox", "-c", READ_ONLY, "--"], argv)
        self.assertEqual(len(argv), 8, argv)
        python, isolated, script, caller = argv[4:]
        self.assertEqual(isolated, "-I", argv)
        self.assertTrue(os.path.samefile(python, sys.executable), argv)
        self.assertEqual(os.path.realpath(script), os.path.realpath(DETECTOR))
        self.assertTrue(caller, argv)


class PreflightCase(SandboxCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.w.checkout)], check=True)
        rules = self.w.home / ".codex" / "rules"
        rules.mkdir(parents=True)
        (rules / "default.rules").write_text(RULES)
        self.tmp = self.w.root / "tmp"
        self.tmp.mkdir()

    def preflight(self):
        env = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "TMPDIR": str(self.tmp)}
        done = self.w.run(PREFLIGHT, self.w.team, ship=None, **env)
        self.assertNotIn("Traceback", done.err)
        return done

    def workspace_write_commands(self):
        return [a[a.index("--") + 1 :] for a in self.argvs("sandbox") if WORKSPACE_WRITE in a]


@needs_faked_windows
class TestWindowsPreflight(PreflightCase):
    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")

    def assert_sandbox_line(self, done, kind, code):
        self.assertEqual(done.code, code, done.text)
        found = starting(kind, done.out)
        self.assertEqual(len(found), 1, done.out)
        self.assertTrue(found[0].startswith(f"{kind}  codex sandbox:"), found[0])
        return found[0]

    def test_no_sandbox_fails_naming_the_setting_that_fixes_it(self):
        self.level("none")
        line = self.assert_sandbox_line(self.preflight(), "FAIL", 1)
        self.assertIn("windows.sandbox", line)

    def test_unelevated_warns_and_passes(self):
        self.level("unelevated")
        done = self.preflight()
        self.assert_sandbox_line(done, "WARN", 0)
        self.assertEqual(starting("FAIL", done.out), [])

    def test_mxc_and_elevated_pass_naming_the_level(self):
        for level in ("mxc", "elevated"):
            with self.subTest(level):
                self.level(level)
                done = self.preflight()
                self.assertEqual(done.code, 0, done.text)
                self.assertEqual(starting("FAIL", done.out) + starting("WARN", done.out), [])
                lines = starting("OK    codex sandbox:", done.out)
                self.assertEqual(len(lines), 1, done.out)
                self.assertIn(level, lines[0])

    def test_a_run_that_reads_no_level_fails_as_a_detector_failure(self):
        cases = {
            "garbage with no stderr": ("Access is denied.", 0, ""),
            "garbage with stderr": ("Access is denied.", 0, "the detector printed garbage"),
            "no output at all": ("", 0, ""),
            "a level from a failed run": ("mxc", 1, "the run was cut short"),
            **{case: ("", 1, err) for case, err in FAILED_RUNS.items()},
        }
        for case, (printed, rc, err) in cases.items():
            with self.subTest(case):
                self.level(printed, rc, err)
                line = self.assert_sandbox_line(self.preflight(), "FAIL", 1)
                self.assert_detector_failure(line, err, printed)
                self.assertIn("console", line)

    def test_a_detector_failure_with_failing_writers_still_names_no_setting(self):
        self.level("", 1, TIMEOUT)
        self.w.ctl_write("codex.sandbox.workspace-write.rc", "1")
        self.w.ctl_write("codex.sandbox.stderr", "writer run failed")
        line = self.assert_sandbox_line(self.preflight(), "FAIL", 1)
        self.assert_detector_failure(line, TIMEOUT)
        self.assertIn("writer run failed", line)

    def test_the_level_is_read_by_this_python_inside_the_read_only_sandbox(self):
        self.level("mxc")
        done = self.preflight()
        calls = self.detector_calls()
        self.assertEqual(len(calls), 1, done.text)
        self.assert_detector_argv(calls[0])

    def test_writers_are_probed_with_this_python_and_no_unix_command_runs(self):
        self.level("mxc")
        self.preflight()
        (probe,) = self.workspace_write_commands()
        self.assertEqual(probe[1:], ["-c", "pass"])
        self.assertTrue(os.path.samefile(probe[0], sys.executable), probe)
        commands = [a[a.index("--") + 1] for a in self.argvs("sandbox")]
        self.assertNotIn("sh", commands)

    def test_unelevated_with_writers_that_cannot_start_warns_and_fails(self):
        self.level("unelevated")
        self.w.ctl_write("codex.sandbox.workspace-write.rc", "1")
        done = self.preflight()
        self.assert_sandbox_line(done, "WARN", 1)
        self.assert_sandbox_line(done, "FAIL", 1)


@needs_faked_windows
class TestPreflightElsewhere(PreflightCase):
    def test_only_windows_reads_a_level(self):
        self.level("none")
        done = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(self.detector_calls(), [])
        probes = {a[2]: a[a.index("--") + 1 :] for a in self.argvs("sandbox")}
        self.assertEqual(probes[READ_ONLY][:2], ["sh", "-c"])
        self.assertEqual(probes[WORKSPACE_WRITE], ["true"])
        self.w.fake_platform("win32")
        done = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(len(self.detector_calls()), 1, done.text)


class LaunchCase(SandboxCase):
    def launch(self, name="impl", ro=True):
        args = (self.w.team, name, self.w.work, MODEL, self.w.prompt(name), "1" if ro else "0")
        return self.w.run(LAUNCH, *args, ship=None)

    def finish(self, name="impl"):
        """Wait for a read-only turn's wrapper to save its report."""
        self.assertTrue(self.w.wait_for(self.w.team / "reports" / f"{name}.done"), self.w.calls("codex"))

    def session_files(self):
        return sorted(p.name for p in self.w.team.glob("codex-*"))


@needs_faked_windows
class TestReadOnlyLaunch(LaunchCase):
    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")

    def assert_refused(self, done, stderr=None):
        """One refusal line: level none with the setting that fixes it, or the detector failure and its stderr."""
        self.assertEqual(done.code, 1, done.text)
        lines = done.out.splitlines()
        self.assertEqual(len(lines), 1, done.text)
        if stderr is None:
            self.assertIn("none", lines[0])
            self.assertIn("windows.sandbox", lines[0])
        else:
            self.assert_detector_failure(lines[0], stderr)
        self.assertEqual(self.argvs("exec"), [])
        self.assertEqual(self.session_files(), [])

    def test_with_no_sandbox_it_is_refused_before_anything_is_written(self):
        self.level("none")
        self.assert_refused(self.launch())
        calls = self.detector_calls()
        self.assertEqual(len(calls), 1, calls)
        self.assert_detector_argv(calls[0])
        self.assert_detector_runs_in(self.w.work)

    def test_a_failed_detector_run_is_refused_as_a_detector_failure(self):
        for case, err in FAILED_RUNS.items():
            with self.subTest(case):
                self.level("", 1, err)
                self.assert_refused(self.launch(), err)
        self.level("Access is denied.", 0, "no level here")
        self.assert_refused(self.launch(), "no level here")

    def test_unelevated_starts_the_turn_and_warns_on_stderr(self):
        self.level("unelevated")
        done = self.launch()
        self.assertEqual(done.code, 0, done.text)
        self.assertRegex(done.out.strip(), UUID_LINE)
        self.assertEqual(len(starting("WARN", done.err)), 1, done.err)
        self.finish()
        self.assertEqual(len(self.argvs("exec")), 1)

    def test_mxc_and_elevated_start_the_turn_silently(self):
        for level in ("mxc", "elevated"):
            with self.subTest(level):
                self.level(level)
                done = self.launch(level)
                self.assertEqual(done.code, 0, done.text)
                self.assertRegex(done.out.strip(), UUID_LINE)
                self.assertEqual(len(done.out.splitlines()), 1, done.out)
                self.assertEqual(done.err, "")
                self.finish(level)
        self.assertEqual((len(self.detector_calls()), len(self.argvs("exec"))), (2, 2))

    def test_the_turn_gets_the_same_read_only_flags_at_every_level(self):
        for level in ("unelevated", "mxc", "elevated"):
            with self.subTest(level):
                self.level(level)
                done = self.launch(level)
                self.assertEqual(done.code, 0, done.text)
                self.finish(level)
                argv = self.argvs("exec")[-1]
                flags = argv[argv.index("-C") + 2 : argv.index("-m")]
                self.assertEqual(flags[:4], ["-s", "read-only", "--ignore-rules", "-o"], argv)
                self.assertEqual(len(flags), 5, argv)
        self.assertEqual(len(self.detector_calls()), 3)


@needs_faked_windows
class TestWhoRunsTheDetector(LaunchCase):
    def test_a_writer_launch_runs_none(self):
        self.w.fake_platform("win32")
        self.level("none")
        done = self.launch("writer", ro=False)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(self.detector_calls(), [])
        self.assertEqual(self.launch("reviewer").code, 1)
        self.assertEqual(len(self.detector_calls()), 1)

    def test_only_windows_runs_one_for_a_read_only_launch(self):
        self.level("none")
        done = self.launch("first")
        self.assertEqual(done.code, 0, done.text)
        self.finish("first")
        self.assertEqual(self.detector_calls(), [])
        self.w.fake_platform("win32")
        done = self.launch("second")
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(len(self.detector_calls()), 1)


@needs_faked_windows
class TestReadOnlyRetask(SandboxCase):
    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")
        events, errlog = self.w.team / "codex-impl.1.events", self.w.team / "codex-impl.1.err"
        events.write_text("")
        errlog.write_text("")
        self.state = self.w.team / f"codex-{THREAD}.state"
        session = {
            "name": "impl",
            "thread": THREAD,
            "pid": 0,
            "pgid": 0,
            "model": MODEL,
            "effort": "",
            "ro": True,
            "workdir": str(self.w.work),
            "events": str(events),
            "errlog": str(errlog),
            "cxhome": str(self.w.home / ".codex"),
            "stopped": False,
        }
        self.state.write_text(json.dumps(session) + "\n")

    def send(self):
        return self.w.run(SEND, self.w.team, THREAD, self.w.message(), ship=None)

    def team_files(self):
        return {p.name: p.read_bytes() for p in self.w.team.glob("codex-*")}

    def assert_resumed_read_only(self):
        self.assertTrue(self.w.wait_for(self.w.team / "reports" / "impl.done"), self.w.calls("codex"))
        (argv,) = self.argvs("exec")
        self.assertEqual(argv[1], "resume", argv)
        self.assertIn(READ_ONLY, argv)
        self.assertIn("--ignore-rules", argv)

    def test_with_no_sandbox_it_is_refused_before_anything_is_written(self):
        self.level("none")
        before = self.team_files()
        done = self.send()
        self.assertEqual(done.code, 1, done.text)
        lines = done.out.splitlines()
        self.assertEqual(len(lines), 1, done.text)
        self.assertIn("none", lines[0])
        self.assertIn("windows.sandbox", lines[0])
        self.assertEqual(self.argvs("exec"), [])
        self.assertEqual(self.team_files(), before)
        calls = self.detector_calls()
        self.assertEqual(len(calls), 1, calls)
        self.assert_detector_argv(calls[0])
        self.assert_detector_runs_in(self.w.work)

    def test_a_failed_detector_run_is_refused_as_a_detector_failure(self):
        before = self.team_files()
        for case, err in FAILED_RUNS.items():
            with self.subTest(case):
                self.level("", 1, err)
                done = self.send()
                self.assertEqual(done.code, 1, done.text)
                lines = done.out.splitlines()
                self.assertEqual(len(lines), 1, done.text)
                self.assert_detector_failure(lines[0], err)
                self.assertEqual(self.argvs("exec"), [])
                self.assertEqual(self.team_files(), before)

    def test_a_writer_is_resumed_without_reading_a_level(self):
        self.level("none")
        session = json.loads(self.state.read_text())
        self.state.write_text(json.dumps({**session, "ro": False}) + "\n")
        done = self.send()
        self.assertEqual((done.code, done.out), (0, ""), done.text)
        self.assertTrue(self.wait_turn_over())
        self.assertEqual(self.detector_calls(), [])
        (argv,) = self.argvs("exec")
        self.assertEqual(argv[1], "resume", argv)

    def test_a_removed_workdir_is_not_reported_as_no_sandbox(self):
        self.level("mxc")
        self.w.work.rename(self.w.root / "moved")
        before = self.team_files()
        done = self.send()
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(self.detector_calls(), [])
        self.assertEqual(self.argvs("exec"), [])
        self.assertEqual(self.team_files(), before)

    def test_unelevated_resumes_the_turn_and_warns_on_stderr(self):
        self.level("unelevated")
        done = self.send()
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(len(starting("WARN", done.err)), 1, done.err)
        self.assert_resumed_read_only()

    def test_mxc_and_elevated_resume_the_turn_silently(self):
        for level in ("mxc", "elevated"):
            with self.subTest(level):
                self.level(level)
                (self.w.ctl / "codex.log").unlink(missing_ok=True)
                (self.w.team / "reports" / "impl.done").unlink(missing_ok=True)
                done = self.send()
                self.assertEqual((done.code, done.out, done.err), (0, "", ""))
                self.assert_resumed_read_only()
                self.assertEqual(len(self.detector_calls()), 1)
                self.assertTrue(self.wait_turn_over())

    def wait_turn_over(self):
        """The wrapper outlives its marker for a moment, and a send to a live turn is refused."""
        pid = json.loads(self.state.read_text())["pid"]
        for _ in range(300):
            try:
                os.kill(pid, 0)
            except OSError:
                return True
            time.sleep(0.05)
        return False


if __name__ == "__main__":
    unittest.main()
