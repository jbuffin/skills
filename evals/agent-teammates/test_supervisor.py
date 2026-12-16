"""The turn supervisor: Job Object turns, breakaway refusal, npm shim resolution and the drivers' session state."""

import contextlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "skills" / "engineering" / "agent-teammates" / "scripts"
DRIVERS = SCRIPTS / "drivers"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))

import windows_jobs  # noqa: E402

# start(argv, name=, cwd=) -> a JSON-able record for alive() and stop(); resolve_shim(codex.cmd) -> argv or None
MODULE = "supervisor"
# The Codex session state's new field, holding its Job Object name.
JOB_FIELD = "job_object"

ON_WINDOWS = sys.platform == "win32"
NO_BG = 2
THREAD = "0b8f7c52-6a1e-4d3b-9c40-2f6e1a7d5b93"

# Starts a grandchild, records "<pid> <parent pid> <grandchild pid>", then sleeps.
TURN = """
import os, subprocess, sys, time
kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open(sys.argv[1] + ".tmp", "w") as out:
    out.write(f"{os.getpid()} {os.getppid()} {kid.pid}")
os.replace(sys.argv[1] + ".tmp", sys.argv[1])
time.sleep(float(sys.argv[2]))
"""

BREAKAWAY_PROBE = """
import subprocess, sys
try:
    subprocess.Popen([sys.executable, "-c", "pass"], creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB).wait()
except PermissionError as refused:
    sys.exit(0 if refused.winerror == 5 else 1)
sys.exit(1)
"""


def supervisor():
    return importlib.import_module(MODULE)


def wait_until(condition, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return bool(condition())


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def file(self, relative, text="", mode=0o644):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path


class DriverCase(TempCase):
    harness = "codex"

    def setUp(self):
        super().setUp()
        self.team = self.root / "team"
        self.work = self.root / "work"
        self.bin = self.root / "bin"
        for directory in (self.team / "reports", self.work, self.bin, self.root / "home"):
            directory.mkdir(parents=True)
        self.file("team/team.env", f"HARNESS={self.harness}\n")

    def env(self):
        drop = ("ADMIRAL_", "TEAMMATE_", "CODEX_", "COPILOT_")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(drop)}
        home = str(self.root / "home")
        path = f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"
        env.update(PATH=path, HOME=home, USERPROFILE=home, TEAMMATE_HARNESS=self.harness)
        return env

    def script(self, op, *args):
        return [sys.executable, str(DRIVERS / self.harness / f"{op}.py"), *map(str, args)]

    def run_argv(self, argv):
        return subprocess.run(
            argv, env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=90
        )

    def op(self, name, *args):
        return self.run_argv(self.script(name, *args))

    def states(self):
        done = self.op("status", self.team)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return {f[0]: f[2] for f in (line.split() for line in done.stdout.splitlines())}

    def codex_session(self, thread=THREAD, **extra):
        state = {
            "name": "impl",
            "thread": thread,
            "pid": 0,
            "pgid": 0,
            "model": "",
            "effort": "",
            "ro": False,
            "workdir": str(self.work),
            "events": str(self.team / "codex-impl.1.events"),
            "errlog": str(self.team / "codex-impl.1.err"),
            "cxhome": str(self.root / "home" / ".codex"),
            "stopped": False,
            **extra,
        }
        self.file(f"team/codex-{thread}.state", json.dumps(state) + "\n")

    def copilot_session(self):
        keys = f"name=rev\nworkdir={self.work}\nmodel=\neffort=\nro=1\nstarted={int(time.time())}\n"
        self.file(f"team/copilot-{THREAD}", keys)


class TestShimResolution(TempCase):
    SHIM = '@ECHO off\r\nnode "%~dp0\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n'

    def layout(self, script=True):
        shim = self.file("npm/codex.cmd", self.SHIM)
        js = self.root / "npm" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        if script:
            self.file(js.relative_to(self.root), "// codex\n")
        return shim, js

    def node_on_path(self):
        for name in ("node", "node.exe"):
            self.file(f"onpath/{name}", mode=0o755)
        patch = mock.patch.dict(os.environ, {"PATH": str(self.root / "onpath")})
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_shim_resolves_to_the_node_beside_it_running_codex_js_without_cmd_exe(self):
        module = supervisor()
        shim, js = self.layout()
        node = self.file("npm/node.exe", mode=0o755)
        self.node_on_path()
        argv = module.resolve_shim(str(shim))
        self.assertEqual([Path(a).resolve() for a in argv], [node, js])

    def test_without_a_node_beside_the_shim_the_one_on_path_runs_codex_js(self):
        module = supervisor()
        shim, js = self.layout()
        self.node_on_path()
        node, script = (Path(a).resolve() for a in module.resolve_shim(str(shim)))
        self.assertEqual((node.parent, node.stem.lower(), script), (self.root / "onpath", "node", js))

    def test_a_shim_with_no_codex_behind_it_does_not_resolve(self):
        module = supervisor()
        shim, _ = self.layout(script=False)
        self.node_on_path()
        self.assertIsNone(module.resolve_shim(str(shim)))


class TestSavedState(DriverCase):
    def test_status_loads_codex_state_written_before_and_after_the_job_object_name(self):
        newer = "11111111-1111-1111-1111-111111111111"
        self.codex_session()
        self.codex_session(newer, **{JOB_FIELD: "agent-teammates-impl.1"})
        self.assertEqual(self.states(), {THREAD: "done", newer: "done"})


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestSessionFiles(TempCase):
    def found(self, team, spelled):
        sys.path.insert(0, str(DRIVERS / "copilot"))
        lib = importlib.import_module("copilot_lib")
        for name in (f"copilot-{THREAD}", f"copilot-{THREAD}.out"):
            self.file(f"{team}/{name}")
        return [os.path.basename(p) for p in lib.session_files(spelled(self.root / team))]

    def test_a_backslash_team_dir_with_a_dot_lists_the_state_file_and_no_sidecar(self):
        self.assertEqual(self.found("run.v2", str), [f"copilot-{THREAD}"])

    def test_a_forward_slash_team_dir_with_a_dot_lists_the_state_file_and_no_sidecar(self):
        self.assertEqual(self.found("run.v2", Path.as_posix), [f"copilot-{THREAD}"])


class Turns:
    """Fake turns under a real Job Object, their processes held by handle and killed at cleanup."""

    def start_turn(self, name, seconds=120):
        module = supervisor()
        pids = self.root / f"{uuid.uuid4()}.pids"
        record = module.start([sys.executable, "-c", TURN, str(pids), str(seconds)], name=name, cwd=str(self.root))
        self.addCleanup(self.stop_leftover, module, record)
        return module, record, pids

    def stop_leftover(self, module, record):
        with contextlib.suppress(OSError):
            module.stop(record)

    def processes(self, pids):
        self.assertTrue(wait_until(pids.exists), "the turn never ran")
        turn, parent, grandchild = (int(p) for p in pids.read_text().split())
        found = [windows_jobs.Process(p) for p in (turn, parent, grandchild)]
        for process in found:
            self.addCleanup(process.close)
        return found

    def assertNothingLeft(self, name, *processes):
        for process in processes:
            self.assertTrue(wait_until(process.exited), "a process of the turn is still running")
        self.assertIn(windows_jobs.active_processes(name), (None, 0))


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestJobObjectTurns(Turns, TempCase):
    def setUp(self):
        super().setUp()
        self.name = f"agent-teammates-{uuid.uuid4()}"

    def test_a_started_turn_is_alive_in_its_named_job_object_and_stop_leaves_no_process(self):
        module, record, pids = self.start_turn(self.name)
        # the Job Object exists as soon as start returns
        self.assertIsNotNone(windows_jobs.active_processes(self.name))
        turn, _, grandchild = self.processes(pids)
        saved = json.loads(json.dumps(record))
        self.assertTrue(module.alive(saved))
        self.assertGreaterEqual(windows_jobs.active_processes(self.name), 2)
        module.stop(saved)
        self.assertTrue(wait_until(lambda: not module.alive(saved)))
        self.assertNothingLeft(self.name, turn, grandchild)

    def test_a_turn_that_exits_on_its_own_is_not_alive_and_takes_its_grandchild_with_it(self):
        module, record, pids = self.start_turn(self.name, seconds=3)
        turn, _, grandchild = self.processes(pids)
        self.assertTrue(wait_until(turn.exited))
        self.assertTrue(wait_until(lambda: not module.alive(record)))
        self.assertNothingLeft(self.name, turn, grandchild)

    def test_killing_the_supervisor_process_kills_the_turn_and_its_grandchild(self):
        module, record, pids = self.start_turn(self.name)
        turn, holder, grandchild = self.processes(pids)
        holder.kill()
        self.assertNothingLeft(self.name, turn, holder, grandchild)
        self.assertFalse(module.alive(record))


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestCodexLiveTurn(Turns, DriverCase):
    def test_status_and_stop_act_on_the_job_object_the_session_names(self):
        name = f"agent-teammates-impl.{os.getpid()}"
        _, _, pids = self.start_turn(name)
        turn, _, grandchild = self.processes(pids)
        self.codex_session(**{JOB_FIELD: name})
        self.assertEqual(self.states()[THREAD], "working")
        done = self.op("stop", self.team, THREAD)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNothingLeft(name, turn, grandchild)
        self.assertEqual(self.states()[THREAD], "stopped")


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestCopilotLiveTurn(Turns, DriverCase):
    harness = "copilot"

    def test_status_and_stop_act_on_the_job_object_named_for_the_session(self):
        name = f"agent-teammates-{THREAD}"
        _, _, pids = self.start_turn(name)
        turn, _, grandchild = self.processes(pids)
        self.copilot_session()
        self.assertEqual(self.states()[THREAD], "working")
        done = self.op("stop", self.team, THREAD)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNothingLeft(name, turn, grandchild)
        self.assertEqual(self.states()[THREAD], "stopped")


class Refusing(DriverCase):
    """Runs a driver operation inside a Job Object that refuses breakaway, as the MXC sandbox does."""

    def refused(self, op, *args):
        wrapper = [sys.executable, str(HERE / "windows_jobs.py")]
        probe = self.run_argv([*wrapper, sys.executable, "-c", BREAKAWAY_PROBE])
        self.assertEqual(probe.returncode, 0, "breakaway isn't refused here: " + probe.stderr)
        done = self.run_argv([*wrapper, *self.script(op, *args)])
        self.assertEqual(done.returncode, NO_BG, done.stdout + done.stderr)
        self.assertTrue(done.stdout.strip().splitlines()[-1].startswith("NO_BG:"), done.stdout)
        self.assertNotIn("working", self.states().values())

    def launch_refused(self):
        prompt = self.file("team/prompts/impl.md", "do the job\n")
        self.refused("launch", self.team, "impl", self.work, "", prompt, "0")
        self.assertEqual(self.states(), {})

    def send_refused(self):
        self.refused("send", self.team, THREAD, self.file("message.md", "next job\n"))


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestCodexBreakawayRefused(Refusing):
    def setUp(self):
        super().setUp()
        # an npm install that is found and resolves, and is never run
        self.file("bin/codex.cmd", TestShimResolution.SHIM)
        self.file("bin/node.exe")
        self.file("bin/node_modules/@openai/codex/bin/codex.js")

    def test_launch_exits_2_with_no_bg_and_records_no_session(self):
        self.launch_refused()

    def test_send_exits_2_with_no_bg_and_no_session_reads_working(self):
        self.codex_session()
        self.send_refused()


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestCopilotBreakawayRefused(Refusing):
    harness = "copilot"

    def setUp(self):
        super().setUp()
        self.file("bin/copilot.exe")

    def test_launch_exits_2_with_no_bg_and_records_no_session(self):
        self.launch_refused()

    def test_send_exits_2_with_no_bg_and_no_session_reads_working(self):
        self.copilot_session()
        self.send_refused()


if __name__ == "__main__":
    unittest.main()
