"""The Copilot driver's operations: argv, state files, reports, status, stop, send, tail, skills and preflight."""

import contextlib
import inspect
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import (
    COPILOT_DRIVER,
    SCRIPTS,
    Result,
    WorldCase,
    alive,
    command,
    first_prompt,
    needs_breakaway,
)

from evals.helpers import skip_on_windows

BAD_CALL = 5
NO_EVENTS = 3
OLD = 1_600_000_000
SESSION = "0b8f7c52-6a1e-4d3b-9c40-2f6e1a7d5b93"
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

live_turn = needs_breakaway

# A copilot that logs its call and acts on the knob files in ctl/ (rc, err, out, silent, block, release, child, ...).
FAKE = """#!PYTHON
import json, os, shlex, shutil, signal, subprocess, sys, time
SPLIT_SOURCE
ctl = CTL
args = sys.argv[1:]
def knob(name, default=None):
    try:
        return open(os.path.join(ctl, name)).read()
    except OSError:
        return default
with open(os.path.join(ctl, "fake.pids"), "a") as pids:
    pids.write(str(os.getpid()) + "\\n")
sid = args[args.index("--session-id") + 1] if "--session-id" in args else ""
call = {"argv": args, "cwd": os.getcwd(), "home": os.environ.get("COPILOT_HOME"), "stdin": ""}
with open(os.path.join(ctl, "copilot.log"), "a") as log:
    log.write(json.dumps(call) + "\\n")
if knob("ignore_term") is not None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if knob("child") is not None:
    kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    with open(os.path.join(ctl, "child.pid"), "w") as out:
        out.write(str(kid.pid))
    with open(os.path.join(ctl, "fake.pids"), "a") as pids:
        pids.write(str(kid.pid) + "\\n")
prompt = args[args.index("-p") + 1] if "-p" in args else ""
if "the single word DONE: " in prompt:
    subprocess.run([p for p in split_command(prompt.split("the single word DONE: ", 1)[1]) if p != "&"], check=False)
if os.path.exists(os.path.join(ctl, "events.jsonl")) and sid:
    target = os.path.join(os.environ["HOME"], ".copilot", "session-state", sid)
    os.makedirs(target, exist_ok=True)
    shutil.copy(os.path.join(ctl, "events.jsonl"), os.path.join(target, "events.jsonl"))
if knob("block") is not None:
    while not os.path.exists(os.path.join(ctl, "release")):
        time.sleep(0.05)
print(knob("out", "copilot report text") if knob("silent") is None else "", end="")
if knob("err") is not None:
    print(knob("err"), file=sys.stderr)
with open(os.path.join(ctl, "copilot.finished"), "a") as done:
    done.write("1\\n")
sys.exit(int(knob("rc", "0")))
"""

LEADER = """
import os, signal, subprocess, sys, time
if sys.argv[2] == "1":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
kid = ""
if sys.argv[3] == "1":
    kid = str(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"]).pid)
with open(sys.argv[1], "w") as ready:
    ready.write(kid or "ready")
time.sleep(600)
"""

SHELL_TOOL = "powershell" if sys.platform == "win32" else "bash"
PYTHON = "python" if sys.platform == "win32" else "python3"
READ_ONLY_TOOLS = ["--available-tools", SHELL_TOOL, "view", "glob", "grep", "--deny-tool=write", "--allow-tool"]
READ_ONLY_ALLOWS = [
    "shell(git log)",
    "shell(git show)",
    "shell(git diff)",
    "shell(git status)",
    "shell(gh pr view)",
    "shell(gh pr diff)",
    "shell(gh issue view)",
]
WRITER_TOOLS = [
    "--available-tools",
    SHELL_TOOL,
    "view",
    "edit",
    "create",
    "glob",
    "grep",
    "--allow-all-tools",
    "--deny-tool",
]
WRITER_DENIES = [
    "shell(git push:*)",
    "shell(gh pr merge:*)",
    "shell(gh pr create:*)",
    "shell(gh api:*)",
    "shell(gh issue:*)",
]


def split_command(text):
    """Split a command line as the shell Copilot runs it in does: PowerShell on Windows, else sh."""
    if sys.platform != "win32":
        return shlex.split(text)
    words, word, quoted, i = [], None, False, 0
    while i < len(text):
        c = text[i]
        if quoted:
            if c != "'":
                word += c
            elif text[i + 1 : i + 2] == "'":
                word += "'"
                i += 1
            else:
                quoted = False
        elif c == "'":
            quoted = True
            word = word or ""
        elif c.isspace():
            if word is not None:
                words.append(word)
                word = None
        else:
            word = (word or "") + c
        i += 1
    return words if word is None else [*words, word]


def writer_command(argv):
    """The command the writer turn's prompt asks Copilot to run."""
    return argv[argv.index("-p") + 1].split("the single word DONE: ", 1)[1]


def message(text):
    return {"type": "assistant.message", "data": {"content": text}}


def tool(name, **arguments):
    return {"type": "tool.execution_start", "data": {"toolName": name, "arguments": arguments}}


RESUME = {"type": "session.resume"}


def grow(path, mtime):
    """Append to a transcript without moving its mtime, as NTFS does while the writer holds it open."""
    with open(path, "a") as out:
        out.write("{}\n")
    os.utime(path, (mtime, mtime))


def next_second(epoch):
    while int(time.time()) <= epoch:
        time.sleep(0.05)


class CopilotCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.fake_copilot(
            FAKE.replace("SPLIT_SOURCE", inspect.getsource(split_command))
            .replace("PYTHON", sys.executable)
            .replace("CTL", repr(str(self.w.ctl)))
        )
        self.copilot_home = self.w.root / "copilot-home"
        self.copilot_home.mkdir()
        self.w.rig_env["COPILOT_HOME"] = str(self.copilot_home)
        self.w.write_team_env(harness="copilot")
        self.addCleanup(self.release)

    def fake_copilot(self, text):
        if sys.platform == "win32":
            self.w.npm_shim("copilot", text)
            return
        path = self.w.bin / "copilot"
        path.write_text(text)
        path.chmod(0o755)

    def dead_pid(self):
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        return proc.pid

    def assertCode(self, code, done):
        self.assertEqual(done.code, code, done.text)

    def knob(self, name, text="1"):
        self.w.ctl_write(name, text)

    def release(self):
        self.knob("release")

    def pin_python(self, name, running):
        """Put `name` first on PATH: this interpreter itself, or another program that runs it."""
        if sys.platform == "win32":
            for old in ("python.exe", "python.cmd"):
                (self.w.bin / old).unlink(missing_ok=True)
            if running:
                os.link(sys.executable, self.w.bin / "python.exe")
            else:
                (self.w.bin / "python.cmd").write_bytes(f'@"{sys.executable}" %*\r\n'.encode())
            return
        path = self.w.bin / name
        path.unlink(missing_ok=True)
        if running:
            path.symlink_to(sys.executable)
        else:
            path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
            path.chmod(0o755)

    def op(self, name, *args, timeout=30, **env):
        """An operation run to its end, with its output in files so a leftover background process can't hold it."""
        script = COPILOT_DRIVER / name
        if not script.exists():
            return Result(subprocess.CompletedProcess([str(script)], 127, "", f"{script}: no such file\n"))
        with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
            proc = subprocess.Popen(
                [*command(script), *map(str, args)],
                env=self.w.env(None, **env),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                text=True,
            )
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail(f"{name} didn't return within {timeout} s")
            out.seek(0)
            err.seek(0)
            return Result(subprocess.CompletedProcess([name], proc.returncode, out.read(), err.read()))

    def launch(self, name="rev", ro="1", model="", **env):
        done = self.op("launch.py", self.w.team, name, self.w.work, model, self.w.prompt(name), ro, **env)
        self.assertEqual(done.code, 0, done.text)
        return done.out.splitlines()[0].split()[0]

    def state_path(self, sid=SESSION):
        return self.w.team / f"copilot-{sid}"

    def state(self, sid=SESSION):
        pairs = (line.partition("=") for line in self.state_path(sid).read_text().splitlines())
        return {key: value for key, _, value in pairs}

    def write_state(self, sid=SESSION, **keys):
        values = {"name": "rev", "workdir": str(self.w.work), "model": "", "effort": "", "ro": "1", **keys}
        self.state_path(sid).write_text("".join(f"{k}={v}\n" for k, v in values.items()))

    def calls(self):
        return self.w.calls("copilot")

    def events(self, entries, sid=SESSION):
        path = self.w.home / ".copilot" / "session-state" / sid / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(e if isinstance(e, str) else json.dumps(e) + "\n" for e in entries))
        return path

    def seed(self, entries):
        """What the fake copilot writes to its session's events.jsonl when it runs."""
        self.w.ctl_write("events.jsonl", "".join(e if isinstance(e, str) else json.dumps(e) + "\n" for e in entries))

    def wait_turn_end(self, sid):
        self.assertTrue(self.w.wait_for(f"{self.state_path(sid)}.rc"), "the turn never wrote its .rc")

    def leader(self, ignore_term=False, child=False):
        """A live process leading its own group, and the pid of the child it spawned (or None)."""
        skip_on_windows(
            "Windows tracks a copilot turn by its named Job Object, not by a recorded pid and process group"
        )
        ready = self.w.root / f"ready-{time.monotonic_ns()}"
        proc = subprocess.Popen(
            [sys.executable, "-c", LEADER, str(ready), str(int(ignore_term)), str(int(child))], start_new_session=True
        )
        threading.Thread(target=proc.wait, daemon=True).start()
        self.addCleanup(self.kill_group, proc.pid)
        self.assertTrue(self.w.wait_for(ready), "the leader never started")
        kid = ready.read_text()
        return proc.pid, int(kid) if kid.isdigit() else None

    @staticmethod
    def kill_group(pgid):
        with contextlib.suppress(OSError):
            os.killpg(pgid, signal.SIGKILL)

    def wait_dead(self, pid, timeout=10):
        end = time.time() + timeout
        while alive(pid) and time.time() < end:
            time.sleep(0.05)
        return not alive(pid)


@live_turn
class TestLaunch(CopilotCase):
    def test_a_read_only_session_runs_copilot_with_the_read_only_flags(self):
        sid = self.launch(model="sonnet", TEAMMATE_EFFORT="high")
        self.assertRegex(sid, UUID)
        self.assertTrue(self.w.wait_finished("copilot"))
        (call,) = self.calls()
        team = str(self.w.team)
        prompt = first_prompt("rev", self.w.team / "prompts" / "rev.md")
        want = ["--no-ask-user", "-s", "--session-id", sid, "--model", "sonnet", "--reasoning-effort", "high"]
        want += ["--add-dir", team, *READ_ONLY_TOOLS, *READ_ONLY_ALLOWS, "-p"]
        self.assertEqual(call["argv"][:-1], want)
        self.assertTrue(call["argv"][-1].startswith(prompt), call["argv"][-1])
        self.assertEqual(call["cwd"], str(self.w.work))

    def test_a_session_with_no_model_or_effort_passes_neither_flag(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        argv = self.calls()[0]["argv"]
        self.assertNotIn("--model", argv)
        self.assertNotIn("--reasoning-effort", argv)

    def test_a_writer_gets_the_scripts_dirs_and_its_own_allow_and_deny_lists(self):
        sid = self.launch(ro="0")
        self.assertTrue(self.w.wait_finished("copilot"))
        scripts = str(SCRIPTS)
        want = ["--no-ask-user", "-s", "--session-id", sid, "--add-dir", str(self.w.team), "--add-dir", scripts]
        want += [*WRITER_TOOLS, *WRITER_DENIES, "-p"]
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[:-1], want)
        self.assertNotIn("write no files", argv[-1])

    def test_a_writer_adds_each_existing_absolute_scripts_dir_from_team_env_once(self):
        extra = self.w.root / "extra"
        extra.mkdir()
        cases = {
            "both": ([f"PREFLIGHT_SCRIPTS={extra}", f"TEAM_SCRIPTS={SCRIPTS}"], [str(extra)]),
            "missing and relative": ([f"PREFLIGHT_SCRIPTS={extra}/nope", "TEAM_SCRIPTS=relative-dir"], []),
            "repeated": ([f"PREFLIGHT_SCRIPTS={extra}", f"TEAM_SCRIPTS={extra}"], [str(extra)]),
        }
        for n, (name, (lines, added)) in enumerate(cases.items()):
            with self.subTest(name):
                self.w.write_team_env(harness="copilot", extra=lines)
                self.launch(f"w{n}", ro="0")
                self.assertTrue(self.w.wait_finished("copilot", count=n + 1))
                argv = self.calls()[n]["argv"]
                dirs = [argv[i + 1] for i, a in enumerate(argv) if a == "--add-dir"]
                self.assertEqual(dirs, [str(self.w.team), str(SCRIPTS), *added])

    def test_launch_prints_the_id_and_a_watch_line_and_records_the_session_state(self):
        done = self.op(
            "launch.py", self.w.team, "rev", self.w.work, "sonnet", self.w.prompt("rev"), "1", TEAMMATE_EFFORT="high"
        )
        self.assertEqual(done.code, 0, done.text)
        first, second = done.out.splitlines()
        sid, viewer = first.split()
        self.assertRegex(sid, UUID)
        self.assertEqual(viewer, "-")
        self.assertIn("watch:", second)
        self.assertIn(f"output: {self.state_path(sid)}.out", second)
        state = self.state(sid)
        keys = ("name", "workdir", "model", "effort", "ro")
        self.assertEqual([state[k] for k in keys], ["rev", str(self.w.work), "sonnet", "high", "1"])
        self.assertRegex(state["pid"], r"^\d+$")
        self.assertEqual(state["pgid"], state["pid"])
        self.assertRegex(state["started"], r"^\d+$")

    def watch_argv(self):
        done = self.op("launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1")
        self.assertEqual(done.code, 0, done.text)
        argv = split_command(done.out.splitlines()[1].split("watch: ", 1)[1].split("  |", 1)[0])
        argv = [a for a in argv if a != "&"]
        self.assertEqual(argv[1:], [str(SCRIPTS / "teammate-tail.py"), str(self.w.team), "rev"])
        return argv

    def test_the_watch_line_says_python3_when_that_is_the_running_interpreter(self):
        self.pin_python("python3", running=True)
        self.assertEqual(self.watch_argv()[0], PYTHON)

    def test_the_watch_line_names_the_running_interpreter_when_python3_is_another(self):
        self.pin_python("python3", running=False)
        self.assertEqual(self.watch_argv()[0], sys.executable)

    def test_launch_returns_while_the_turn_runs_and_the_turn_leads_its_own_group(self):
        self.knob("block")
        sid = self.launch()
        self.assertFalse(self.w.wait_finished("copilot", timeout=0.5))
        pid = int(self.state(sid)["pid"])
        self.assertTrue(alive(pid))
        self.assertTrue(self.w.wait_for(self.w.ctl / "copilot.log"))
        (fake,) = {int(p) for p in (self.w.ctl / "fake.pids").read_text().split()}
        if sys.platform != "win32":
            self.assertEqual(os.getpgid(fake), pid)
            self.assertEqual(os.getpgid(pid), pid)

    def test_a_second_launch_under_a_live_name_exits_5_and_starts_nothing(self):
        self.knob("block")
        self.launch()
        done = self.op("launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1")
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("rev", done.out)
        self.assertTrue(self.w.wait_for(self.w.ctl / "copilot.log"))
        self.assertEqual(len(self.calls()), 1)

    def test_a_finished_session_doesnt_hold_its_name(self):
        sid = self.launch()
        self.wait_turn_end(sid)
        self.assertTrue(self.wait_dead(int(self.state(sid)["pid"])))
        self.launch()

    def test_an_effort_with_the_wrong_shape_exits_5_before_copilot_runs(self):
        for bad in ("-high", "hi gh", "high\nro=0"):
            with self.subTest(effort=bad):
                done = self.op(
                    "launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1", TEAMMATE_EFFORT=bad
                )
                self.assertEqual(done.code, BAD_CALL, done.text)
                self.assertEqual(self.calls(), [])
                self.assertEqual(list(self.w.team.glob("copilot-*")), [])

    def test_a_copilot_that_exits_at_once_fails_the_launch_and_leaves_no_state(self):
        self.knob("rc", "3")
        self.knob("err", "unknown option '--bogus'\nsecond line")
        done = self.op("launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1")
        self.assertEqual(done.code, 1, done.text)
        self.assertTrue(done.out.startswith("copilot exited at once with 3: unknown option '--bogus'"), done.text)
        self.assertNotIn("second line", done.out)
        self.assertEqual(list(self.w.team.glob("copilot-*")), [])

    def test_a_copilot_that_exits_0_at_once_is_a_launch(self):
        done = self.op("launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1")
        self.assertEqual(done.code, 0, done.text)

    def test_launch_without_copilot_on_path_says_so_and_exits_1(self):
        self.w.uninstall("copilot")
        done = self.op(
            "launch.py", self.w.team, "rev", self.w.work, "", self.w.prompt("rev"), "1", PATH="/usr/bin:/bin"
        )
        self.assertEqual(done.code, 1, done.text)
        self.assertIn("copilot", done.out)

    def test_team_env_copilot_home_replaces_the_exported_one(self):
        elsewhere = self.w.root / "elsewhere"
        self.w.write_team_env(harness="copilot", extra=[f"COPILOT_HOME={elsewhere}"])
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        self.assertEqual(self.calls()[0]["home"], str(elsewhere))

    def test_an_exported_copilot_home_reaches_copilot_when_team_env_has_none(self):
        self.launch()
        self.assertTrue(self.w.wait_finished("copilot"))
        self.assertEqual(self.calls()[0]["home"], str(self.copilot_home))

    def test_a_wrong_argument_count_prints_usage_and_exits_5(self):
        done = self.op("launch.py", self.w.team, "rev")
        self.assertEqual(done.code, BAD_CALL, done.text)
        self.assertIn("usage", done.text)


@live_turn
class TestShellToolOnWindows(CopilotCase):
    """Windows has no `bash` tool in Copilot, so the tool list names `powershell`."""

    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")

    def tool_flags(self, ro):
        self.launch(ro=ro)
        self.assertTrue(self.w.wait_finished("copilot"))
        argv = self.calls()[0]["argv"]
        return argv[argv.index("--available-tools") : argv.index("-p")]

    def test_a_read_only_session_gets_powershell_and_the_same_allows(self):
        tools = ["--available-tools", "powershell", "view", "glob", "grep", "--deny-tool=write", "--allow-tool"]
        self.assertEqual(self.tool_flags("1"), [*tools, *READ_ONLY_ALLOWS])

    def test_a_writer_gets_powershell_and_the_same_denies(self):
        tools = ["--available-tools", "powershell", "view", "edit", "create", "glob", "grep"]
        self.assertEqual(self.tool_flags("0"), [*tools, "--allow-all-tools", "--deny-tool", *WRITER_DENIES])


@live_turn
class TestReadOnlyReport(CopilotCase):
    def report(self, name="rev"):
        return self.w.team / "reports" / f"{name}.md"

    def run_turn(self, entries=(), name="rev", ro="1", rc="0", **knobs):
        """Launch a session whose copilot waits, then let it finish with `rc` and wait for its .rc."""
        (self.w.ctl / "release").unlink(missing_ok=True)
        self.knob("block")
        self.knob("rc", rc)
        for key, text in knobs.items():
            self.knob(key, text)
        if entries:
            self.seed(entries)
        sid = self.launch(name, ro)
        self.release()
        self.wait_turn_end(sid)
        return sid

    def test_the_final_message_after_the_last_resume_becomes_the_report_and_marker(self):
        entries = [
            message("old report"),
            RESUME,
            message("first"),
            tool("bash", command="ls"),
            message(""),
            message("new\nreport"),
        ]
        self.run_turn(entries)
        self.assertEqual(self.report().read_text(), "new\nreport\n")
        self.assertTrue((self.w.team / "reports" / "rev.done").exists())

    def test_a_silent_resumed_turn_doesnt_reuse_the_old_report(self):
        self.run_turn([message("old report"), RESUME])
        self.assertEqual(self.report().read_text(), "copilot report text\n")

    def test_one_bad_line_in_events_falls_back_to_the_output(self):
        self.run_turn([message("from events"), "{not json\n"])
        self.assertEqual(self.report().read_text(), "copilot report text\n")

    def test_no_events_falls_back_to_the_output(self):
        self.run_turn()
        self.assertEqual(self.report().read_text(), "copilot report text\n")

    def test_no_events_and_no_output_writes_no_report(self):
        self.run_turn(silent="1")
        self.assertEqual(list((self.w.team / "reports").iterdir()), [])

    def test_a_failed_turn_writes_no_report(self):
        self.run_turn([message("report")], rc="2")
        self.assertEqual(list((self.w.team / "reports").iterdir()), [])

    def test_a_writer_session_writes_no_report(self):
        self.run_turn([message("report")], ro="0")
        self.assertEqual(list((self.w.team / "reports").iterdir()), [])

    def test_a_name_that_isnt_a_plain_file_name_writes_no_report(self):
        for name in ("a b", ".hid"):
            with self.subTest(name=name):
                self.run_turn([message("report")], name=name)
                self.assertEqual(list((self.w.team / "reports").iterdir()), [])

    def test_a_finished_turn_leaves_the_marker_rc_0_and_its_output(self):
        sid = self.run_turn([message("report")])
        self.assertTrue((self.w.team / "reports" / "rev.done").exists())
        self.assertEqual(Path(f"{self.state_path(sid)}.rc").read_text().strip(), "0")
        self.assertEqual(Path(f"{self.state_path(sid)}.out").read_text().strip(), "copilot report text")


@live_turn
class TestStatus(CopilotCase):
    def w_events_clear(self):
        shutil.rmtree(self.w.home / ".copilot", ignore_errors=True)

    def lines(self):
        done = self.op("status.py", self.w.team)
        self.assertEqual(done.code, 0, done.text)
        return {line.split()[0]: line.split()[1:] for line in done.out.splitlines()}

    def test_a_live_session_is_working_and_an_exited_one_is_done(self):
        pid, _ = self.leader()
        self.write_state("live", pid=pid, pgid=pid, started=1700000000)
        self.write_state("gone", pid=self.dead_pid(), pgid=self.dead_pid(), started=1700000050)
        self.assertEqual(self.lines(), {"live": ["-", "working", "1700000000"], "gone": ["-", "done", "1700000050"]})

    def test_a_stopped_session_is_stopped_even_while_its_process_lives(self):
        pid, _ = self.leader()
        self.write_state("held", pid=pid, pgid=pid, started=1700000000, stopped=1)
        self.assertEqual(self.lines(), {"held": ["-", "stopped", "1700000000"]})

    def test_a_cleared_stopped_key_doesnt_count(self):
        self.write_state("again", pid=self.dead_pid(), pgid=1, started=1700000000, stopped="")
        self.assertEqual(self.lines(), {"again": ["-", "done", "1700000000"]})

    def test_last_activity_is_the_events_mtime_unless_a_resume_is_newer(self):
        cases = {
            "events newer than start": (1700000000, 1700000500, None, "1700000500"),
            "resume newer than events": (1700000000, 1700000500, 1700000900, "1700000900"),
            "resume older than events": (1700000000, 1700000500, 1700000100, "1700000500"),
            "no events": (1700000000, None, None, "1700000000"),
            "no events, newer resume": (1700000000, None, 1700000300, "1700000300"),
        }
        for name, (started, mtime, resumed, want) in cases.items():
            with self.subTest(name):
                self.w_events_clear()
                keys = {"pid": self.dead_pid(), "pgid": 1, "started": started}
                if resumed is not None:
                    keys["resumed"] = resumed
                self.write_state("one", **keys)
                if mtime is not None:
                    os.utime(self.events([message("x")], "one"), (mtime, mtime))
                self.assertEqual(self.lines(), {"one": ["-", "done", want]})
                self.state_path("one").unlink()

    def test_a_dash_stands_for_an_unknown_activity_time(self):
        self.write_state("bare", pid=self.dead_pid(), pgid=1)
        self.assertEqual(self.lines(), {"bare": ["-", "done", "-"]})

    def test_sidecar_files_are_not_sessions(self):
        self.write_state("one", pid=self.dead_pid(), pgid=1, started=1700000000)
        for suffix in (".out", ".err", ".rc", ".tmp"):
            Path(f"{self.state_path('one')}{suffix}").write_text("0\n")
        self.assertEqual(list(self.lines()), ["one"])

    def test_no_sessions_prints_nothing_and_exits_0(self):
        done = self.op("status.py", self.w.team)
        self.assertEqual((done.code, done.out), (0, ""), done.text)

    def test_a_pid_or_pgid_that_isnt_digits_is_not_alive_and_is_never_signaled(self):
        pid, _ = self.leader()
        for bad in ("abc", "-1", "$(kill)", ""):
            with self.subTest(pgid=bad):
                self.write_state("odd", pid=pid, pgid=bad, started=1700000000)
                self.assertEqual(self.lines(), {"odd": ["-", "done", "1700000000"]})
        self.write_state("odd", pid="1 2", pgid=pid, started="1700000000 x")
        self.assertEqual(self.lines(), {"odd": ["-", "done", "-"]})
        self.assertTrue(alive(pid))

    def test_a_pid_whose_group_isnt_the_recorded_one_is_not_alive(self):
        pid, _ = self.leader()
        self.write_state("reused", pid=pid, pgid=pid + 1, started=1700000000)
        self.assertEqual(self.lines(), {"reused": ["-", "done", "1700000000"]})

    def test_a_launched_session_is_working_until_its_turn_ends_and_then_done(self):
        self.knob("block")
        sid = self.launch()
        self.assertEqual(self.lines()[sid][1], "working")
        self.release()
        self.wait_turn_end(sid)
        end = time.time() + 10
        while self.lines()[sid][1] != "done" and time.time() < end:
            time.sleep(0.1)
        self.assertEqual(self.lines()[sid][1], "done")

    def old_session(self, **keys):
        """A finished session whose events file was last written long ago."""
        self.write_state("one", pid=self.dead_pid(), pgid=1, started=OLD, **keys)
        events = self.events([message("x")], "one")
        os.utime(events, (OLD, OLD))
        return events

    def activity(self):
        rows = self.lines()
        self.assertEqual(list(rows), ["one"])
        return int(rows["one"][2])

    def stamped(self, events):
        """Grow `events` under a stale mtime and return the activity, which has to be the time of that status."""
        grow(events, OLD)
        before = int(time.time())
        seen = self.activity()
        self.assertGreaterEqual(seen, before)
        self.assertLessEqual(seen, int(time.time()))
        return seen

    def test_growth_under_a_stale_mtime_counts_as_activity_and_holds_until_the_next_change(self):
        events = self.old_session()
        self.assertEqual(self.activity(), OLD)
        seen = self.stamped(events)
        next_second(seen)
        self.assertEqual(self.activity(), seen)
        later = int(time.time()) + 10_000
        os.utime(events, (later, later))
        self.assertEqual(self.activity(), later)

    def test_a_resume_newer_than_the_last_growth_still_wins(self):
        events = self.old_session()
        self.activity()
        self.stamped(events)
        resumed = int(time.time()) + 10_000
        self.write_state("one", pid=self.dead_pid(), pgid=1, started=OLD, resumed=resumed)
        self.assertEqual(self.activity(), resumed)

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("status.py"))


@live_turn
class TestStop(CopilotCase):
    def test_stop_ends_the_whole_group_and_marks_the_session_stopped(self):
        self.knob("block")
        self.knob("child")
        sid = self.launch()
        self.assertTrue(self.w.wait_for(self.w.ctl / "child.pid"))
        pid = int(self.state(sid)["pid"])
        kid = int((self.w.ctl / "child.pid").read_text())
        done = self.op("stop.py", self.w.team, sid)
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.wait_dead(pid), "the supervisor survived")
        self.assertTrue(self.wait_dead(kid), "a process in the group survived")
        self.assertEqual(self.state(sid)["stopped"], "1")
        status = self.op("status.py", self.w.team)
        self.assertEqual(status.out.split()[:3], [sid, "-", "stopped"])

    def test_stop_kills_a_group_that_ignores_term(self):
        pid, kid = self.leader(ignore_term=True, child=True)
        self.write_state(pid=pid, pgid=pid)
        done = self.op("stop.py", self.w.team, SESSION)
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.wait_dead(pid))
        self.assertTrue(self.wait_dead(kid))

    def test_stop_exits_1_for_a_session_that_isnt_running_and_marks_nothing(self):
        gone = self.dead_pid()
        self.write_state(pid=gone, pgid=gone)
        done = self.op("stop.py", self.w.team, SESSION)
        self.assertEqual(done.code, 1, done.text)
        self.assertNotEqual(self.state().get("stopped"), "1")

    def test_stop_exits_1_for_an_unknown_session(self):
        self.assertCode(1, self.op("stop.py", self.w.team, SESSION))

    def test_stop_signals_nothing_when_the_recorded_numbers_arent_digits(self):
        pid, kid = self.leader(child=True)
        for pgid in ("abc", "-1", "0 1"):
            with self.subTest(pgid=pgid):
                self.write_state(pid=pid, pgid=pgid)
                self.assertCode(1, self.op("stop.py", self.w.team, SESSION))
                self.assertTrue(alive(pid))
                self.assertTrue(alive(kid))
                self.assertNotEqual(self.state().get("stopped"), "1")

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("stop.py", self.w.team))


@live_turn
class TestSend(CopilotCase):
    def message_file(self):
        return self.w.message("next job\n")

    def test_a_busy_session_refuses_exits_1_and_runs_nothing(self):
        pid, _ = self.leader()
        self.write_state(pid=pid, pgid=pid, started=1700000000)
        before = self.state_path().read_text()
        done = self.op("send.py", self.w.team, SESSION, self.message_file(), COPILOT_SEND_WAIT="1")
        self.assertEqual(done.code, 1, done.text)
        self.assertIn("still running", done.out)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.state_path().read_text(), before)

    def test_a_session_whose_workdir_is_gone_fails_and_keeps_its_last_output(self):
        gone = self.w.root / "removed"
        self.write_state(workdir=gone, pid=self.dead_pid(), pgid=1)
        Path(f"{self.state_path()}.out").write_text("last turn\n")
        done = self.op("send.py", self.w.team, SESSION, self.message_file())
        self.assertCode(1, done)
        self.assertEqual(self.calls(), [])
        self.assertEqual(Path(f"{self.state_path()}.out").read_text(), "last turn\n")

    def test_a_turn_that_ends_while_send_waits_lets_it_go_ahead(self):
        pid, _ = self.leader()
        self.write_state(pid=pid, pgid=pid, started=1700000000)
        threading.Timer(0.7, self.kill_group, (pid,)).start()
        done = self.op("send.py", self.w.team, SESSION, self.message_file(), COPILOT_SEND_WAIT="10")
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("copilot"))

    def test_send_resumes_the_same_session_with_its_recorded_settings(self):
        self.write_state(model="sonnet", effort="high", pid=self.dead_pid(), pgid=1, started=1700000000, stopped=1)
        message = self.message_file()
        before = int(time.time())
        done = self.op("send.py", self.w.team, SESSION, message)
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(self.w.wait_finished("copilot"))
        argv = self.calls()[0]["argv"]
        want = ["--no-ask-user", "-s", "--session-id", SESSION, "--model", "sonnet", "--reasoning-effort", "high"]
        self.assertEqual(argv[: len(want)], want)
        self.assertEqual(argv[-2], "-p")
        self.assertIn("rev", argv[-1])
        self.assertIn(str(message), argv[-1])
        self.assertEqual(self.calls()[0]["cwd"], str(self.w.work))
        state = self.state()
        self.assertGreaterEqual(int(state["resumed"]), before)
        self.assertEqual(state["stopped"], "")
        self.assertRegex(state["pid"], r"^\d+$")
        self.assertEqual(state["pgid"], state["pid"])

    def test_a_writer_resumes_without_the_report_suffix_and_anything_else_gets_it(self):
        for ro, suffix in (("0", False), ("1", True), ("", True), ("x", True)):
            with self.subTest(ro=ro):
                self.write_state(ro=ro, pid=self.dead_pid(), pgid=1)
                before = len(self.calls())
                self.assertCode(0, self.op("send.py", self.w.team, SESSION, self.message_file()))
                self.assertTrue(self.w.wait_finished("copilot", count=before + 1))
                prompt = self.calls()[before]["argv"][-1]
                self.assertEqual("write no files" in prompt, suffix, prompt)
                end = time.time() + 10
                while alive(int(self.state()["pid"])) and time.time() < end:
                    time.sleep(0.05)

    def test_a_resumed_read_only_session_reports_from_its_new_turn(self):
        self.write_state(pid=self.dead_pid(), pgid=1)
        self.events([message("first turn"), RESUME])
        self.seed([message("first turn"), RESUME, message("second turn")])
        self.assertCode(0, self.op("send.py", self.w.team, SESSION, self.message_file()))
        self.wait_turn_end(SESSION)
        self.assertEqual((self.w.team / "reports" / "rev.md").read_text(), "second turn\n")

    def test_a_copilot_that_exits_at_once_fails_the_send(self):
        self.write_state(pid=self.dead_pid(), pgid=1)
        self.knob("rc", "4")
        self.knob("err", "session not found")
        done = self.op("send.py", self.w.team, SESSION, self.message_file())
        self.assertEqual(done.code, 1, done.text)
        self.assertTrue(done.out.startswith("copilot exited at once with 4: session not found"), done.text)

    def test_send_to_an_unknown_session_says_so_and_exits_1(self):
        done = self.op("send.py", self.w.team, SESSION, self.message_file())
        self.assertEqual(done.code, 1, done.text)
        self.assertIn(SESSION, done.out)
        self.assertEqual(self.calls(), [])

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("send.py", self.w.team, SESSION))


@live_turn
class TestTail(CopilotCase):
    def tail(self, entries, n="8", age=None):
        path = self.events(entries, "sess")
        if age is not None:
            when = time.time() - age
            os.utime(path, (when, when))
        done = self.op("tail.py", self.w.team, "rev", "sess", n)
        self.assertEqual(done.code, 0, done.text)
        return path, done.out.splitlines()

    def test_no_events_file_exits_3_and_names_the_teammate(self):
        done = self.op("tail.py", self.w.team, "rev", "sess", "8")
        self.assertEqual(done.code, NO_EVENTS, done.text)
        self.assertIn("rev", done.out)

    def test_the_first_line_names_the_transcript_and_how_long_ago_it_was_written(self):
        path, lines = self.tail([message("x")], age=605)
        self.assertEqual(lines[0], f"transcript: {path}  (last write 10 min ago)")

    def test_it_prints_the_last_n_tool_calls_then_the_latest_message(self):
        entries = [tool("a", command="one"), message("early"), tool("b", command="two"), tool("c", command="three")]
        entries += [message(""), message("latest"), {"type": "other"}]
        _, lines = self.tail(entries, n="2")
        self.assertEqual(lines[1:], ["TOOL  b: two", "TOOL  c: three", "SAID  latest"])

    def test_a_tool_shows_its_description_then_command_path_pattern_or_nothing(self):
        entries = [
            tool("t1", description="why", command="ls"),
            tool("t2", description=None, command="ls", path="p"),
            tool("t3", path="/a/b", pattern="x"),
            tool("t4", pattern="*.py"),
            tool("t5"),
            tool("t6", description=0, command="ls"),
        ]
        _, lines = self.tail(entries)
        self.assertEqual(
            lines[1:],
            ["TOOL  t1: why", "TOOL  t2: ls", "TOOL  t3: /a/b", "TOOL  t4: *.py", "TOOL  t5: ", "TOOL  t6: 0"],
        )

    def test_an_empty_description_still_wins_over_the_command(self):
        _, lines = self.tail([tool("t", description="", command="ls")])
        self.assertEqual(lines[1:], ["TOOL  t: "])

    def test_long_lines_are_cut_and_newlines_become_spaces(self):
        entries = [tool("t", command="a\nb" + "x" * 300), message("m\nn" + "y" * 300)]
        _, lines = self.tail(entries)
        self.assertEqual(lines[1], "TOOL  t: a b" + "x" * (160 - 3))
        self.assertEqual(lines[2], "SAID  m n" + "y" * (240 - 3))

    def test_a_line_that_isnt_json_is_skipped(self):
        _, lines = self.tail([tool("t", command="ls"), "{broken\n", "\n", message("done")])
        self.assertEqual(lines[1:], ["TOOL  t: ls", "SAID  done"])

    def test_a_transcript_without_messages_prints_no_said_line(self):
        _, lines = self.tail([tool("t", command="ls")])
        self.assertEqual(lines[1:], ["TOOL  t: ls"])

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("tail.py", self.w.team, "rev", "sess"))


class SkillsCase(CopilotCase):
    def skill(self, base, name, text="---\nname: x\n---\n"):
        path = Path(base) / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def listing(self, **env):
        done = self.op("list-skills.py", self.w.team, **env)
        self.assertEqual(done.code, 0, done.text)
        return done.out.splitlines()

    def has(self, name, **env):
        return self.op("has-skill.py", self.w.team, name, **env).code


class TestListSkills(SkillsCase):
    def test_the_first_file_for_a_name_wins_in_the_search_order(self):
        home = self.copilot_home / "skills"
        mine = self.skill(home, "dup")
        self.skill(self.w.home / ".agents" / "skills", "dup")
        self.skill(self.w.checkout / ".claude" / "skills", "dup")
        repo_only = self.skill(self.w.checkout / ".github" / "skills", "only-repo")
        agents = self.skill(self.w.home / ".agents" / "skills", "only-agents")
        self.skill(self.w.checkout / ".agents" / "skills", "only-agents")
        self.assertEqual(self.listing(), [f"dup\t{mine}", f"only-agents\t{agents}", f"only-repo\t{repo_only}"])

    def test_the_listing_is_sorted_bytewise(self):
        for name in ("alpha", "Zed", "Beta", "a.b", "a-b", "a_b"):
            self.skill(self.copilot_home / "skills", name)
        names = [line.split("\t")[0] for line in self.listing()]
        self.assertEqual(names, sorted(names))
        self.assertEqual(names[:2], ["Beta", "Zed"])

    def test_a_name_with_a_colon_or_a_bad_first_character_is_left_out(self):
        skip_on_windows("Windows file names can't hold ':'")
        for name in ("ns:thing", "-dash", ".hid", "_under", "fine"):
            self.skill(self.copilot_home / "skills", name)
        self.assertEqual([line.split("\t")[0] for line in self.listing()], ["fine"])

    def test_the_newest_installed_package_supplies_the_builtins_and_agents(self):
        pkg = self.copilot_home / "pkg" / "darwin-arm64"
        (pkg / "1.0.9" / "definitions").mkdir(parents=True)
        (pkg / "1.0.9" / "definitions" / "old.agent.yaml").write_text("description: old\n")
        new = pkg / "1.0.124"
        (new / "definitions").mkdir(parents=True)
        (new / "definitions" / "sec.agent.yaml").write_text("description: sec\n")
        with_file = self.skill(new / "builtin-skills", "withmd")
        (new / "builtin-skills" / "nomd").mkdir()
        self.assertEqual(
            self.listing(),
            ["nomd\t-", f"sec\t{new / 'definitions' / 'sec.agent.yaml'}", f"withmd\t{with_file}"],
        )

    def test_a_package_dir_cant_mask_a_skill_found_earlier(self):
        mine = self.skill(self.copilot_home / "skills", "review")
        new = self.copilot_home / "pkg" / "linux-x64" / "2.0.0"
        (new / "definitions").mkdir(parents=True)
        (new / "definitions" / "review.agent.yaml").write_text("description: r\n")
        self.assertEqual(self.listing(), [f"review\t{mine}"])

    def test_a_team_env_without_repo_falls_back_to_worktree(self):
        repo_skill = self.skill(self.w.checkout / ".claude" / "skills", "from-repo")
        (self.w.team / "team.env").write_text(f"HARNESS=copilot\nWORKTREE={self.w.checkout}\n")
        self.assertEqual(self.listing(), [f"from-repo\t{repo_skill}"])
        self.assertEqual(self.has("from-repo"), 0)

    def test_team_env_copilot_home_replaces_the_exported_one_and_home_dot_copilot_is_the_default(self):
        exported = self.skill(self.copilot_home / "skills", "exported")
        team_home = self.w.root / "team-home"
        chosen = self.skill(team_home / "skills", "chosen")
        default = self.skill(self.w.home / ".copilot" / "skills", "default")
        self.w.write_team_env(harness="copilot", extra=[f"COPILOT_HOME={team_home}"])
        self.assertEqual(self.listing(), [f"chosen\t{chosen}"])
        self.assertEqual((self.has("exported"), self.has("chosen")), (1, 0))
        self.w.write_team_env(harness="copilot")
        self.assertEqual(self.listing(), [f"exported\t{exported}"])
        del self.w.rig_env["COPILOT_HOME"]
        self.assertEqual(self.listing(), [f"default\t{default}"])

    def test_team_env_is_read_as_data(self):
        marker = self.w.root / "ran"
        self.skill(self.copilot_home / "skills", "fine")
        (self.w.team / "team.env").write_text(f"HARNESS=copilot\nREPO=$(touch {marker})\nWORKTREE=`touch {marker}`\n")
        self.assertEqual([line.split("\t")[0] for line in self.listing()], ["fine"])
        self.assertEqual(self.has("fine"), 0)
        self.assertFalse(marker.exists())

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("list-skills.py"))


class TestHasSkill(SkillsCase):
    def test_a_skill_the_driver_lists_is_found_and_another_is_not(self):
        self.skill(self.w.checkout / ".github" / "skills", "here")
        self.assertEqual((self.has("here"), self.has("absent")), (0, 1))

    def test_a_name_with_a_colon_is_accepted_when_the_directory_has_it(self):
        skip_on_windows("Windows file names can't hold ':'")
        self.skill(self.copilot_home / "skills", "ns:thing")
        self.assertEqual((self.has("ns:thing"), self.has("ns:other")), (0, 1))

    def test_a_builtin_agent_is_found_by_its_bare_name(self):
        defs = self.copilot_home / "pkg" / "darwin-arm64" / "1.0.124" / "definitions"
        defs.mkdir(parents=True)
        (defs / "security-review.agent.yaml").write_text("description: s\n")
        self.assertEqual(self.has("security-review"), 0)

    def test_a_name_that_could_climb_out_or_match_a_glob_is_refused(self):
        self.skill(self.copilot_home / "skills", "real")
        for bad in ("../skills/real", "-real", "re*", "a b", ""):
            with self.subTest(name=bad):
                self.assertEqual(self.has(bad), 1)

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("has-skill.py", self.w.team))


class TestAvailable(CopilotCase):
    def test_a_copilot_on_path_is_available(self):
        done = self.op("available.py", self.w.team)
        self.assertEqual((done.code, done.out), (0, ""), done.text)

    def test_without_copilot_it_prints_one_reason_line_and_exits_1(self):
        self.w.uninstall("copilot")
        done = self.op("available.py", self.w.team, PATH="/usr/bin:/bin")
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(len(done.out.splitlines()), 1)
        self.assertIn("copilot", done.out)

    def test_a_wrong_argument_count_exits_5(self):
        self.assertCode(BAD_CALL, self.op("available.py"))


@live_turn
class TestPreflight(CopilotCase):
    def write_env(self, **models):
        lines = ["HARNESS=copilot", *(f"{k}={v}" for k, v in models.items())]
        (self.w.team / "team.env").write_text("\n".join(lines) + "\n")

    def preflight(self):
        done = self.op("preflight.py", self.w.team)
        return done, done.out.splitlines()

    def preflight_ok(self):
        done, lines = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        return lines

    def test_a_working_copilot_gets_three_ok_lines(self):
        self.write_env(MODEL_REVIEWER="haiku")
        done, lines = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual([line.split()[0] for line in lines], ["OK", "OK", "OK"], done.text)
        self.assertIn("copilot found", lines[0])

    def test_the_read_only_turn_and_the_writer_turn_use_their_own_flags(self):
        self.write_env(MODEL_REVIEWER="haiku")
        self.preflight_ok()
        read_only, writer = (c["argv"] for c in self.calls())
        self.assertEqual(read_only[read_only.index("--model") + 1], "haiku")
        self.assertIn("--deny-tool=write", read_only)
        self.assertNotIn("--add-dir", read_only)
        self.assertEqual(read_only[-2], "-p")
        self.assertIn("--allow-all-tools", writer)
        self.assertIn(str(SCRIPTS), writer)
        self.assertNotIn("--deny-tool=write", writer)

    def test_each_turn_takes_its_model_from_team_env(self):
        cases = {
            "reviewer first": ({"MODEL_REVIEWER": "r", "MODEL_IMPLEMENTER": "i", "MODEL": "m"}, ["r", "i"]),
            "implementer for the writer": ({"MODEL_IMPLEMENTER": "i", "MODEL": "m"}, ["i", "i"]),
            "model for both": ({"MODEL": "m"}, ["m", "m"]),
            "none": ({}, [None, None]),
        }
        for name, (models, want) in cases.items():
            with self.subTest(name):
                self.write_env(**models)
                (self.w.ctl / "copilot.log").unlink(missing_ok=True)
                self.preflight_ok()
                argvs = [c["argv"] for c in self.calls()]
                seen = [a[a.index("--model") + 1] if "--model" in a else None for a in argvs]
                self.assertEqual(seen, want)

    def test_a_copilot_that_exits_non_zero_fails_with_its_first_error_line(self):
        self.write_env()
        self.knob("rc", "3")
        self.knob("err", "boom\nmore")
        done, lines = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        fail = [line for line in lines if line.startswith("FAIL")]
        self.assertEqual(len(fail), 1, done.text)
        self.assertIn("3", fail[0])
        self.assertIn("boom", fail[0])
        self.assertEqual(len(self.calls()), 1)

    def test_a_copilot_that_prints_nothing_fails(self):
        self.write_env()
        self.knob("silent")
        done, lines = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        self.assertTrue(any(line.startswith("FAIL") for line in lines), done.text)
        self.assertEqual(len(self.calls()), 1)

    def test_a_writer_turn_that_doesnt_run_the_script_fails(self):
        self.write_env()
        self.fake_copilot(f'#!{sys.executable}\nprint("OK")\n')
        done, lines = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual([line.split()[0] for line in lines], ["OK", "OK", "FAIL"], done.text)

    def writer_argv(self):
        """The writer turn's command, split, and the run dir it was given."""
        self.write_env()
        temp = self.w.root / "O'Brien tmp"
        temp.mkdir()
        done = self.op("preflight.py", self.w.team, TMPDIR=str(temp))
        self.assertEqual(done.code, 0, done.text)
        writer = self.calls()[1]["argv"]
        run_dir = writer[writer.index("--add-dir") + 1]
        argv = [a for a in split_command(writer_command(writer)) if a != "&"]
        self.assertEqual(argv[1:], [str(SCRIPTS / "evidence.py"), run_dir, "pf", "clean"])
        return argv

    def test_the_writer_turn_says_python3_when_that_is_the_running_interpreter(self):
        self.pin_python("python3", running=True)
        self.assertEqual(self.writer_argv()[0], PYTHON)

    def test_the_writer_turn_names_the_running_interpreter_when_python3_is_another(self):
        self.pin_python("python3", running=False)
        self.assertEqual(self.writer_argv()[0], sys.executable)

    def writer_fail_line(self, script):
        """The FAIL line when the writer turn does `script` in place of running the command."""
        self.write_env()
        self.fake_copilot(f"#!{sys.executable}\nimport os, sys\n{script}")
        done, lines = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        (fail,) = [line for line in lines if line.startswith("FAIL")]
        return fail

    def test_a_writer_turn_with_no_proof_log_shows_what_copilot_said(self):
        self.assertIn("interpreter-not-found", self.writer_fail_line("print('interpreter-not-found')"))

    def test_a_writer_turn_whose_proof_failed_shows_the_log_s_last_lines(self):
        script = """
prompt = sys.argv[sys.argv.index("-p") + 1]
if "DONE: " in prompt:
    log = os.path.join(sys.argv[sys.argv.index("--add-dir") + 1], "reports", "pf-evidence")
    os.makedirs(log)
    with open(os.path.join(log, "clean.log"), "w") as out:
        out.write("$ clean\\nshell-went-missing\\nexit: 9009\\n")
print("DONE")
"""
        fail = self.writer_fail_line(script)
        self.assertIn("shell-went-missing", fail)
        self.assertIn("9009", fail)

    def test_without_copilot_on_path_it_fails_first(self):
        self.write_env()
        self.w.uninstall("copilot")
        done = self.op("preflight.py", self.w.team, PATH="/usr/bin:/bin")
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(done.out.split()[0], "FAIL")
        self.assertEqual(len(done.out.splitlines()), 1)

    def test_the_temp_dirs_are_gone_afterward(self):
        self.write_env()
        self.preflight_ok()
        writer = self.calls()[1]
        self.assertFalse(Path(writer["cwd"]).exists())
        argv = writer["argv"]
        self.assertFalse(Path(argv[argv.index("--add-dir") + 1]).exists())

    def test_a_run_dir_without_team_env_prints_usage_and_exits_5(self):
        self.assertCode(BAD_CALL, self.op("preflight.py", self.w.root / "nope"))
        self.assertCode(BAD_CALL, self.op("preflight.py"))


if __name__ == "__main__":
    unittest.main()
