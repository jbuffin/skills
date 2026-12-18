"""The token a Copilot turn gets on Windows, by whether the session can reach Credential Manager."""

import base64
import inspect
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "run-preflight"))
from admiral_world import FAKE_PLATFORM, SCRIPTS, needs_breakaway
from secret_world import FAKE_WIN
from test_copilot_driver import SESSION, CopilotCase, split_command, writer_command

from evals.helpers import run_script, skip_on_windows

SERVICE = "agent-team/copilot/github-token"
TOKEN_VAR = "COPILOT_GITHUB_TOKEN"
STORED = "dummy-stored-token"
EXPORTED = "dummy-exported-token"
SECRET_WIN = SCRIPTS.parents[1] / "run-preflight" / "scripts" / "secret_win.py"


def quoted(path):
    """The path as PowerShell single quotes carry it, a quote or a curly quote doubled."""
    return "'" + str(path).replace("'", "''").replace("\u2019", "\u2019\u2019") + "'"


# Logs the token it was given. ctl/rc and ctl/err fail the call; ctl/hang keeps it running.
FAKE = """#!PYTHON
import json, os, subprocess, sys, time
SPLIT_SOURCE
ctl = CTL
def read(name, default=""):
    try:
        return open(os.path.join(ctl, name)).read()
    except OSError:
        return default
args = sys.argv[1:]
with open(os.path.join(ctl, "fake.pids"), "a") as pids:
    pids.write(str(os.getpid()) + "\\n")
call = {"argv": args, "token": os.environ.get("COPILOT_GITHUB_TOKEN"), "gh_token": os.environ.get("GH_TOKEN")}
with open(os.path.join(ctl, "copilot.log"), "a") as log:
    log.write(json.dumps(call) + "\\n")
if read("hang"):
    time.sleep(600)
prompt = args[args.index("-p") + 1] if "-p" in args else ""
if "the single word DONE: " in prompt:
    command = prompt.split("the single word DONE: ", 1)[1]
    # "& " is PowerShell's call operator
    subprocess.run(split_command(command[2:] if command.startswith("& ") else command), check=False)
print("copilot report text")
if read("err"):
    print(read("err"), file=sys.stderr)
with open(os.path.join(ctl, "copilot.finished"), "a") as done:
    done.write("1\\n")
sys.exit(int(read("rc", "0")))
"""

# Registers the fake Win32 calls, and logs which script decrypts a stored secret.
FAKE_WINDOWS = """
import os, sys

import fake_win

real_unprotect = fake_win.unprotect


def unprotect(blob):
    with open(os.path.join(os.environ["FAKE_WIN_DIR"], "reads.log"), "a") as log:
        log.write(os.path.basename(sys.argv[0]) + "\\n")
    return real_unprotect(blob)


fake_win.unprotect = unprotect
sys.modules["secret_win_adapter"] = fake_win
"""

# Makes preflight.py's clock jump, so its turn times out at once.
FAKE_CLOCK = """
real_monotonic, ticks = time.monotonic, []


def monotonic():
    if os.path.basename(sys._getframe(1).f_code.co_filename) != "preflight.py":
        return real_monotonic()
    ticks.append(None)
    return real_monotonic() + 1000 * len(ticks)


time.monotonic = monotonic
"""


@needs_breakaway
class TokenCase(CopilotCase):
    def setUp(self):
        super().setUp()
        self.fake_copilot(
            FAKE.replace("SPLIT_SOURCE", inspect.getsource(split_command))
            .replace("PYTHON", sys.executable)
            .replace("CTL", repr(str(self.w.ctl)))
        )

    def windows(self, session, clock=False):
        """Make every child Python a win32 one in an `ssh` or `console` logon session."""
        rig = self.w.root / "windows"
        rig.mkdir(exist_ok=True)
        (rig / "fake_win.py").write_text(FAKE_WIN)
        site = FAKE_WINDOWS
        if sys.platform != "win32":
            site += FAKE_PLATFORM.format(platform="win32")
        if clock:
            site += "import time\n" + FAKE_CLOCK
        if sys.platform != "win32":
            # this file replaces Homebrew's sitecustomize, which is what sets sys.executable there
            site += f"sys.executable = {sys.executable!r}\n"
            bash = self.w.bin / "bash.exe"
            bash.write_text('#!/bin/sh\nexec /bin/sh "$@"\n')
            bash.chmod(0o755)
        (rig / "sitecustomize.py").write_text(site)
        self.w.rig_env.update(
            PYTHONPATH=str(rig),
            PYTHONDONTWRITEBYTECODE="1",
            FAKE_WIN_DIR=str(rig),
            FAKE_WIN_SESSION=session,
            LOCALAPPDATA=str(self.w.root / "localappdata"),
            # the world's keychain override would hide the Windows backends
            AGENT_SECRET_BACKEND="",
        )
        # Python only warns when sitecustomize raises, and a script would then reach the real Credential Manager.
        probe = run_script(SECRET_WIN, "probe", capture_output=True, text=True, env=self.w.env(None), check=False)
        self.assertEqual(probe.stdout.strip(), {"ssh": "dpapi", "console": "wincred"}[session], probe.stderr)

    def store(self):
        path = self.w.root / "localappdata" / "agent-team" / "creds" / SERVICE.replace("/", "_")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-dpapi:" + base64.b64encode(STORED.encode()))

    def readers(self):
        """The scripts that decrypted a stored secret, one per read."""
        log = self.w.root / "windows" / "reads.log"
        return log.read_text().splitlines() if log.exists() else []

    def launched_token(self, **env):
        (self.w.ctl / "copilot.log").unlink(missing_ok=True)
        (self.w.ctl / "copilot.finished").unlink(missing_ok=True)
        self.launch(name=f"mate{len(list(self.w.team.glob('prompts/*')))}", **env)
        self.assertTrue(self.w.wait_finished("copilot"))
        call = self.calls()[0]
        self.assertIsNone(call["gh_token"])
        return call["token"]


class TestStoredToken(TokenCase):
    """Without Credential Manager, the stored token reaches every turn through secret-run.py."""

    def setUp(self):
        super().setUp()
        self.windows("ssh")
        self.store()

    def assert_stored_token(self, calls, turns):
        self.assertEqual([c["token"] for c in calls], [STORED] * turns)
        self.assertEqual([c["gh_token"] for c in calls], [None] * turns)
        self.assertEqual(self.readers(), ["secret-run.py"] * turns)

    def test_a_launched_teammate_gets_it(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        self.assert_stored_token(self.calls(), 1)

    def test_a_retasked_teammate_gets_it(self):
        self.write_state(pid=self.dead_pid(), pgid=1, started=1700000000)
        done = self.op("send.py", self.w.team, SESSION, self.w.message())
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("copilot"))
        self.assert_stored_token(self.calls(), 1)

    def test_both_preflight_turns_get_it(self):
        done = self.op("preflight.py", self.w.team)
        self.assertEqual(done.code, 0, done.text)
        self.assert_stored_token(self.calls(), 2)
        self.assertNotIn(STORED, done.text)


class TestCommandsForPowerShell(TokenCase):
    """On Windows the commands Copilot and the coordinator run are PowerShell."""

    def setUp(self):
        super().setUp()
        self.windows("console")

    def writer(self, folder):
        """The writer turn's command with its temp dirs under `folder`, and the run dir's own name."""
        temp = self.w.root / folder
        temp.mkdir()
        self.op("preflight.py", self.w.team, TMPDIR=str(temp))
        writer = self.calls()[1]["argv"]
        return writer_command(writer), Path(writer[writer.index("--add-dir") + 1]).name

    def test_the_writer_turn_says_python_when_that_is_the_running_interpreter(self):
        self.pin_python("python", running=True)
        command, leaf = self.writer("O'Brien tmp")
        self.assertTrue(command.startswith("python '"), command)
        self.assertIn(" " + quoted(self.w.root / "O'Brien tmp" / leaf) + " 'pf' 'clean'", command)

    def test_the_writer_turn_calls_the_running_interpreter_by_path_when_python_is_another(self):
        self.pin_python("python", running=False)
        command, leaf = self.writer("O\u2019Brien tmp")
        self.assertTrue(command.startswith(f"& '{sys.executable}' '"), command)
        self.assertIn(" " + quoted(self.w.root / "O\u2019Brien tmp" / leaf) + " 'pf' 'clean'", command)

    def watch_line(self):
        done = self.op("launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1")
        self.assertEqual(done.code, 0, done.text)
        return done.out

    def test_the_watch_line_says_python_too(self):
        self.pin_python("python", running=True)
        self.assertIn(f"watch: python '{SCRIPTS / 'teammate-tail.py'}' ", self.watch_line())

    def test_the_watch_line_calls_the_path_when_python_is_another(self):
        self.pin_python("python", running=False)
        self.assertIn(f"watch: & '{sys.executable}' '{SCRIPTS / 'teammate-tail.py'}' ", self.watch_line())


class TestTokenLeftAlone(TokenCase):
    def test_an_exported_token_is_used_and_the_stored_one_is_never_read(self):
        self.windows("ssh")
        self.store()
        self.assertEqual(self.launched_token(COPILOT_GITHUB_TOKEN=EXPORTED), EXPORTED)
        self.assertEqual(self.readers(), [])

    def test_a_session_with_credential_manager_gets_no_token(self):
        self.windows("console")
        self.store()
        # the backend override must not stand in for the session probe
        self.w.rig_env["AGENT_SECRET_BACKEND"] = "dpapi"
        self.assertIsNone(self.launched_token())
        self.assertEqual(self.readers(), [])

    def test_a_probe_that_fails_gets_no_token(self):
        self.windows("console")
        self.store()
        self.w.rig_env.update(FAKE_WIN_CRED_ERROR="5", AGENT_SECRET_BACKEND="dpapi")
        self.assertIsNone(self.launched_token())
        self.assertEqual(self.readers(), [])

    def test_off_windows_gets_no_token(self):
        skip_on_windows("this is about a host that is not Windows, which a Windows host cannot be")
        self.w.ctl_write("keychain.json", json.dumps({SERVICE: STORED}))
        self.assertIsNone(self.launched_token())


class TestRecordedWindowsBackend(TokenCase):
    """run-preflight records the backend it found in team.env."""

    def test_a_recorded_dpapi_backend_is_accepted_and_the_stored_token_used(self):
        self.windows("ssh")
        self.store()
        self.w.write_team_env(harness="copilot", extra=["SECRET_BACKEND=dpapi"])
        self.assertEqual(self.launched_token(), STORED)

    def test_a_recorded_wincred_backend_is_accepted(self):
        self.windows("console")
        self.w.write_team_env(harness="copilot", extra=["SECRET_BACKEND=wincred"])
        self.assertIsNone(self.launched_token())


class TestPreflightFailWithoutAToken(TokenCase):
    def fail_line(self, **env):
        done = self.op("preflight.py", self.w.team, **env)
        self.assertEqual(done.code, 1, done.text)
        fails = [line for line in done.out.splitlines() if line.startswith("FAIL")]
        self.assertEqual(len(fails), 1, done.text)
        return fails[0]

    def failing_copilot(self):
        self.w.ctl_write("rc", "3")
        self.w.ctl_write("err", "boom\nmore")

    def assert_names_both(self, line):
        self.assertIn(SERVICE, line)
        self.assertIn(TOKEN_VAR, line)

    def test_a_failed_turn_without_credential_manager_names_where_a_token_goes(self):
        self.windows("ssh")
        self.failing_copilot()
        line = self.fail_line()
        self.assert_names_both(line)
        self.assertEqual([c["token"] for c in self.calls()], [None])

    def test_a_store_that_cant_be_read_names_neither(self):
        self.windows("ssh")
        self.w.write_team_env(harness="copilot", extra=["SECRET_BACKEND=wincred"])
        self.failing_copilot()
        line = self.fail_line()
        self.assertNotIn(SERVICE, line)
        self.assertNotIn(TOKEN_VAR, line)

    def test_a_timed_out_turn_without_credential_manager_names_them_too(self):
        self.windows("ssh", clock=True)
        self.w.ctl_write("hang", "1")
        self.assert_names_both(self.fail_line())

    def test_a_failure_with_credential_manager_names_neither(self):
        self.windows("console")
        self.failing_copilot()
        line = self.fail_line()
        self.assertNotIn(SERVICE, line)
        self.assertNotIn(TOKEN_VAR, line)

    def test_a_failure_with_an_exported_token_doesnt_ask_for_one(self):
        self.windows("ssh")
        self.failing_copilot()
        self.assertNotIn(SERVICE, self.fail_line(COPILOT_GITHUB_TOKEN=EXPORTED))


if __name__ == "__main__":
    unittest.main()
