"""The turn supervisor: Job Object turns, breakaway refusal, npm shim resolution and the drivers' session state."""

import contextlib
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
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

import supervisor  # noqa: E402
import windows_jobs  # noqa: E402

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

# where this process's own Job Object refuses breakaway, as a CI runner's does, a live turn can only say NO_BG
needs_breakaway = unittest.skipUnless(
    ON_WINDOWS and subprocess.run([sys.executable, "-c", BREAKAWAY_PROBE], check=False).returncode != 0,
    "needs Windows and a Job Object that lets a child break away",
)


def driver_module(harness, name):
    """A driver's module imported in this process; both drivers have a stop.py, so it gets its own name."""
    folder = DRIVERS / harness
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"{harness}_{name}_under_test", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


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
        shim, js = self.layout()
        node = self.file("npm/node.exe", mode=0o755)
        self.node_on_path()
        argv = supervisor.resolve_shim(str(shim))
        self.assertEqual([Path(a).resolve() for a in argv], [node, js])

    def test_without_a_node_beside_the_shim_the_one_on_path_runs_codex_js(self):
        shim, js = self.layout()
        self.node_on_path()
        node, script = (Path(a).resolve() for a in supervisor.resolve_shim(str(shim)))
        self.assertEqual((node.parent, node.stem.lower(), script), (self.root / "onpath", "node", js))

    def test_a_shim_with_no_codex_behind_it_does_not_resolve(self):
        shim, _ = self.layout(script=False)
        self.node_on_path()
        self.assertIsNone(supervisor.resolve_shim(str(shim)))


class TestHarnessLookup(TempCase):
    def setUp(self):
        super().setUp()
        self.work = self.root / "work"
        for planted in ("work/codex.cmd", "work/codex.exe", "work/rel/codex.exe"):
            self.file(planted, mode=0o755)
        self.real = self.file("bin/codex.exe", mode=0o755)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.work)

    def lookup(self, *path):
        env = {"PATH": os.pathsep.join(map(str, path)), "PATHEXT": os.pathsep.join([".EXE", ".CMD"])}
        with mock.patch.dict(os.environ, env), mock.patch.object(supervisor, "WINDOWS", True):
            return supervisor.command(["codex", "--version"], str(self.work))

    def test_the_harness_comes_from_path_and_never_from_the_current_directory(self):
        self.assertEqual(self.lookup("", ".", "rel", self.real.parent), [str(self.real), "--version"])

    def test_a_path_entry_windows_refuses_to_look_into_is_passed_over(self):
        blocked = self.root / "junction"
        is_file = Path.is_file

        def refuse(path):
            if path.parent == blocked:
                raise OSError(22, "untrusted mount point")
            return is_file(path)

        with mock.patch.object(Path, "is_file", refuse):
            self.assertEqual(self.lookup(blocked, self.real.parent), [str(self.real), "--version"])

    def test_a_harness_found_inside_the_workdir_is_refused(self):
        with self.assertRaises(OSError):
            self.lookup(self.work, self.real.parent)


class TestCodexJobName(DriverCase):
    def test_two_turns_of_one_teammate_from_one_process_get_different_job_names(self):
        lib = driver_module("codex", "codex_lib")
        session = lib.Session(
            "impl", THREAD, 0, 0, "", "", False, str(self.work),
            str(self.team / "events"), str(self.team / "err"), str(self.root / "home"), False,
        )  # fmt: skip
        names = []
        with mock.patch.object(supervisor, "WINDOWS", True), mock.patch.object(supervisor, "spawn") as spawn:
            for _ in range(2):
                lib.start_turn(session, lib.Team(self.team, prepare=False), ["codex"], os.devnull)
                names.append(spawn.call_args.args[1])
        self.assertNotEqual(*names)
        for name in names:
            self.assertRegex(name, rf"\A(?:{supervisor.NAME.pattern})\Z")


class TestCopilotStopOnWindows(DriverCase):
    harness = "copilot"

    def stop(self, session_id, terminated=True):
        module = driver_module("copilot", "stop")
        with (
            mock.patch.object(supervisor, "WINDOWS", True),
            mock.patch.object(supervisor, "alive", return_value=True),
            mock.patch.object(supervisor, "stop", return_value=terminated) as job_stop,
            mock.patch("sys.stdout", new_callable=io.StringIO),
        ):
            return module.run([str(self.team), session_id]), job_stop.called

    def test_a_session_this_team_has_no_state_for_is_left_alone(self):
        self.assertEqual(self.stop(THREAD), (1, False))
        self.assertFalse((self.team / f"copilot-{THREAD}").exists())

    def test_an_id_that_is_not_a_uuid_is_refused(self):
        self.file("team/copilot-impl", "name=rev\n")
        self.assertEqual(self.stop("impl"), (1, False))

    def test_a_job_that_would_not_terminate_leaves_the_session_unmarked(self):
        self.copilot_session()
        self.assertEqual(self.stop(THREAD, terminated=False), (1, True))
        self.assertNotIn("stopped=1", (self.team / f"copilot-{THREAD}").read_text(encoding="utf-8"))


class TestDescendants(unittest.TestCase):
    """Rows are (pid, parent pid, creation time)."""

    def test_a_child_and_grandchild_outside_the_job_are_found(self):
        table = [(10, 1, 100), (20, 10, 200), (30, 20, 300)]
        self.assertEqual(supervisor.descendants(table, {10}), {20, 30})

    def test_a_process_older_than_its_parent_reused_the_pid_and_is_left_with_its_children(self):
        table = [(10, 1, 100), (40, 10, 50), (41, 40, 60)]
        self.assertEqual(supervisor.descendants(table, {10}), set())

    def test_unrelated_processes_are_left_alone_even_in_a_cycle(self):
        table = [(10, 1, 100), (50, 1, 400), (60, 70, 100), (70, 60, 100)]
        self.assertEqual(supervisor.descendants(table, {10}), set())

    def test_a_cycle_through_a_member_ends(self):
        table = [(10, 30, 100), (20, 10, 100), (30, 20, 100)]
        self.assertEqual(supervisor.descendants(table, {10}), {20, 30})

    def test_nothing_is_traced_through_a_process_that_could_not_be_read(self):
        table = [(10, 1, 100), (20, 10, None), (30, 20, 300), (80, 99, 100)]
        self.assertEqual(supervisor.descendants(table, {10, 99}), set())


class TestEscaped(unittest.TestCase):
    """Rows are (pid, parent pid, creation time); 10 is in the Job Object; adopted maps pid to creation time."""

    def test_a_child_and_grandchild_outside_the_job_are_adopted_with_their_creation_times(self):
        table = [(10, 1, 100), (20, 10, 200), (30, 20, 300)]
        self.assertEqual(supervisor.escaped(table, {10}, {}), {20: 200, 30: 300})

    def test_a_child_is_still_adopted_after_its_adopted_parent_has_exited(self):
        adopted = supervisor.escaped([(10, 1, 100), (20, 10, 200)], {10}, {})
        self.assertEqual(supervisor.escaped([(10, 1, 100), (30, 20, 300)], {10}, adopted), {30: 300})

    def test_a_process_older_than_its_adopted_parent_reused_the_pid_and_is_left_with_its_children(self):
        table = [(10, 1, 100), (30, 20, 150), (31, 30, 160)]
        self.assertEqual(supervisor.escaped(table, {10}, {20: 200}), {})

    def test_unrelated_processes_are_left_alone(self):
        table = [(10, 1, 100), (50, 1, 400), (51, 50, 500)]
        self.assertEqual(supervisor.escaped(table, {10}, {20: 200}), {})

    def test_an_adopted_process_and_a_job_member_are_not_adopted_again(self):
        table = [(10, 1, 100), (11, 10, 110), (20, 10, 200)]
        self.assertEqual(supervisor.escaped(table, {10, 11}, {20: 200}), {})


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
        module = supervisor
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


@needs_breakaway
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

    def test_a_turn_whose_stop_event_name_is_taken_is_refused(self):
        self.addCleanup(windows_jobs.close_handle, windows_jobs.create_event(f"{self.name}+stop"))
        with self.assertRaises(OSError):
            self.start_turn(self.name)

    def test_stop_asks_a_supervisor_that_cannot_answer_then_ends_the_job_itself(self):
        wait, slack = 5, 4
        with mock.patch.dict(os.environ, {"SUPERVISOR_CLOSE_WAIT": str(wait)}):
            module, record, pids = self.start_turn(self.name)
            turn, _, grandchild = self.processes(pids)
            holder = int(pids.read_text().split()[1])
            windows_jobs.set_suspended(holder, True)
            # runs before the cleanup that stops the turn
            self.addCleanup(windows_jobs.set_suspended, holder, False)
            stopping = threading.Thread(target=module.stop, args=(record,), daemon=True)
            stopping.start()
            ended = wait_until(lambda: turn.exited() and grandchild.exited(), wait + slack)
            self.assertTrue(ended, "the job's processes outlived the wait for the supervisor")
            stopping.join(2 * wait + slack)
            self.assertFalse(stopping.is_alive(), "stop never returned")
        self.assertIs(windows_jobs.event_is_set(f"{self.name}+stop"), True)

    def test_stop_returns_false_when_the_supervisor_never_answers(self):
        with mock.patch.dict(os.environ, {"SUPERVISOR_CLOSE_WAIT": "1"}):
            module, record, pids = self.start_turn(self.name)
            self.processes(pids)
            holder = int(pids.read_text().split()[1])
            windows_jobs.set_suspended(holder, True)
            # runs before the cleanup that stops the turn
            self.addCleanup(windows_jobs.set_suspended, holder, False)
            self.assertFalse(module.stop(record))


# A Store pwsh.exe that starts a sleeping child and records "<its pid> <child pid>".
STORE_PWSH = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "pwsh.exe"
PWSH_TURN = (
    "$c = Start-Process powershell.exe -PassThru -WindowStyle Hidden"
    " -ArgumentList '-NoProfile','-Command','Start-Sleep 300';"
    " Set-Content -LiteralPath '{0}.tmp' -Value \"$PID $($c.Id)\";"
    " Move-Item -LiteralPath '{0}.tmp' -Destination '{0}';"
    " Start-Sleep 300"
)


# Starts a hidden sleeping child, records its pid and exits, leaving the child without a parent.
ORPHANING_PWSH = (
    "$c = Start-Process powershell.exe -PassThru -WindowStyle Hidden"
    " -ArgumentList '-NoProfile','-Command','Start-Sleep 300';"
    " Set-Content -LiteralPath '{0}' -Value $c.Id"
)

# Runs a shell to its exit, goes on for a while, records its supervisor's pid, then ends once released.
ORPHANING_TURN = """
import os, subprocess, sys, time
subprocess.run(sys.argv[3:])
time.sleep(2)
with open(sys.argv[1] + ".tmp", "w") as out:
    out.write(str(os.getppid()))
os.replace(sys.argv[1] + ".tmp", sys.argv[1])
while not os.path.exists(sys.argv[2]):
    time.sleep(0.05)
"""


# lexists: stat fails on an app execution alias
@unittest.skipUnless(ON_WINDOWS and os.path.lexists(STORE_PWSH), f"needs Windows with the Store pwsh.exe: {STORE_PWSH}")
@needs_breakaway
class TestEscapedDescendants(Turns, TempCase):
    def test_stop_ends_a_store_pwsh_and_its_child_that_run_outside_the_job(self):
        pids = self.root / "pwsh.pids"
        # started by Python, as a CLI starts its shell, so the activation leaves the job
        python = "import subprocess, sys; subprocess.run(sys.argv[1:])"
        argv = [sys.executable, "-c", python, str(STORE_PWSH), "-NoProfile", "-Command", PWSH_TURN.format(pids)]
        record = supervisor.start(argv, name=f"agent-teammates-{uuid.uuid4()}", cwd=str(self.root))
        self.addCleanup(self.stop_leftover, supervisor, record)
        self.assertTrue(wait_until(pids.exists, 60), "pwsh never ran")
        processes = {int(pid): windows_jobs.Process(int(pid)) for pid in pids.read_text().split()}
        for process in processes.values():
            self.addCleanup(process.close)
        self.assertTrue(supervisor.stop(record))
        for pid, process in processes.items():
            self.assertTrue(wait_until(process.exited), f"{pid} still runs; (pid, parent, name): {running()}")

    def orphaning_turn(self):
        """A turn whose pwsh has exited: its record, the orphaned child, the supervisor and the release file."""
        child_pid, returned, release = (self.root / name for name in ("child.pid", "returned", "release"))
        shell = [str(STORE_PWSH), "-NoProfile", "-Command", ORPHANING_PWSH.format(child_pid)]
        argv = [sys.executable, "-c", ORPHANING_TURN, str(returned), str(release), *shell]
        record = supervisor.start(argv, name=f"agent-teammates-{uuid.uuid4()}", cwd=str(self.root))
        self.addCleanup(self.stop_leftover, supervisor, record)
        self.assertTrue(wait_until(returned.exists, 60), "pwsh never returned")
        child = windows_jobs.Process(int(child_pid.read_text(encoding="utf-8-sig")))
        self.addCleanup(child.close)
        holder = windows_jobs.Process(int(returned.read_text()))
        self.addCleanup(holder.close)
        self.assertFalse(child.exited(), "the child ended before the turn was over")
        return record, child, holder, release

    def test_stop_ends_the_child_of_a_store_pwsh_that_has_already_exited(self):
        record, child, _, _ = self.orphaning_turn()
        self.assertTrue(supervisor.stop(record))
        self.assertTrue(wait_until(child.exited, 2), f"the child still runs; (pid, parent, name): {running()}")

    def test_a_turn_that_ends_on_its_own_takes_the_child_of_an_exited_store_pwsh_with_it(self):
        _, child, holder, release = self.orphaning_turn()
        release.touch()
        self.assertTrue(wait_until(holder.exited), "the supervisor never exited")
        self.assertTrue(wait_until(child.exited, 2), f"the child still runs; (pid, parent, name): {running()}")


def running():
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | % { '({0}, {1}, {2})' -f $_.ProcessId, $_.ParentProcessId, $_.Name }"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    return " ".join(done.stdout.split("\n"))


@needs_breakaway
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


@needs_breakaway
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
        state = self.team / f"copilot-{THREAD}"
        before = state.read_bytes()
        self.send_refused()
        self.assertEqual(state.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
