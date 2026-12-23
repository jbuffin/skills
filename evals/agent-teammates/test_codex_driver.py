"""The Codex driver's operations, run through drv with a fake `codex` on PATH."""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase, alive, first_prompt, needs_breakaway

from evals.helpers import skip_on_windows

CODEX_DRIVER = SCRIPTS / "drivers" / "codex"

live_turn = needs_breakaway

CALL_OP = f"""import sys
sys.path.insert(0, {str(SCRIPTS)!r})
import drv
code, out = drv.run({str(CODEX_DRIVER)!r}, "codex", sys.argv[1], sys.argv[2:], capture=True)
sys.stdout.write(out or "")
sys.exit(code)
"""

BAD_USAGE = 5
OLD = 1_600_000_000
MODEL = "gpt-5.5"
UUID = re.compile(r"[0-9a-f-]{36}")


def toml_path(path):
    return str(path).replace("\\", "\\\\")


def running(pid):
    if sys.platform == "win32":
        return alive(pid)
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return bool(state.stdout.strip()) and not state.stdout.strip().startswith("Z")


def wait_until(condition, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return bool(condition())


def grow(path, mtime):
    """Append to a transcript without moving its mtime, as NTFS does while the writer holds it open."""
    with open(path, "a") as out:
        out.write("{}\n")
    os.utime(path, (mtime, mtime))


def next_second(epoch):
    while int(time.time()) <= epoch:
        time.sleep(0.05)


def files_below(root):
    return {p for p in Path(root).rglob("*") if p.is_file()}


def without_change_time(record):
    data = json.loads(record)
    del data["changed"]
    return json.dumps(data).encode()


class CodexCase(WorldCase):
    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness="codex")
        self.w.ctl_write("codex.detector.level", "elevated")
        self.caller = self.w.root / "call_op.py"
        self.caller.write_text(CALL_OP)
        self.addCleanup(self.kill_fakes)
        self.reports = self.w.team / "reports"
        self.finished = 0

    def kill_fakes(self):
        path = self.w.ctl / "fake.pids"
        for pid in {int(p) for p in path.read_text().split()} if path.exists() else ():
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)
                continue
            with contextlib.suppress(OSError):
                group = os.getpgid(pid)
                if group != os.getpgrp():
                    os.killpg(group, signal.SIGKILL)
                os.kill(pid, signal.SIGKILL)

    def assert_own_group(self, pid, leader=False):
        if sys.platform == "win32":
            return  # a Windows turn is isolated in a Job Object, which test_supervisor covers
        self.assertNotEqual(os.getpgid(pid), os.getpgrp())
        if leader:
            self.assertEqual(os.getpgid(pid), pid)

    def op(self, name, *args, **env):
        return self.w.run(self.caller, name, *args, ship=None, **env)

    def launch(self, name="impl", ro=False, model=MODEL, **env):
        return self.op("launch", self.w.team, name, self.w.work, model, self.w.prompt(name), "1" if ro else "0", **env)

    def launched(self, name="impl", ro=False, **env):
        """Launch and return the thread id."""
        done = self.launch(name, ro, **env)
        self.assertEqual(done.code, 0, done.text)
        self.assertRegex(done.out.strip(), rf"^{UUID.pattern} -$")
        return done.out.split()[0]

    def send(self, thread, text="next job\n"):
        return self.op("send", self.w.team, thread, self.w.message(text))

    def status(self):
        done = self.op("status", self.w.team)
        self.assertEqual(done.code, 0, done.text)
        return {f[0]: f for f in (line.split() for line in done.out.splitlines())}

    def turn_ends(self):
        """Wait for the next fake codex turn to end and its process to exit."""
        self.finished += 1
        self.assertTrue(self.w.wait_finished("codex", count=self.finished), self.w.calls("codex"))
        pids = [int(p) for p in (self.w.ctl / "fake.pids").read_text().split()]
        self.assertTrue(wait_until(lambda: not running(pids[-1])))

    def codex_pids(self):
        return [int(p) for p in (self.w.ctl / "fake.pids").read_text().split()]

    def events(self, name="impl"):
        found = sorted(self.w.team.glob(f"codex-{name}.*.events"))
        self.assertEqual(len(found), 1, found)
        return found[0]

    def rollout(self, thread, mtime, day="2026/12/11", stamp="2026-12-11T10-00-00"):
        path = self.w.home / ".codex" / "sessions" / day / f"rollout-{stamp}-{thread}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        os.utime(path, (mtime, mtime))
        return path


@live_turn
class TestLaunch(CodexCase):
    def test_a_writer_turn_runs_in_the_workdir_with_workspace_write_in_its_own_process_group(self):
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        self.assertTrue(wait_until(lambda: self.w.calls("codex")))
        (call,) = self.w.calls("codex")
        prompt = self.w.team / "prompts" / "impl.md"
        self.assertEqual(
            call["argv"],
            [
                "exec",
                "--json",
                "--skip-git-repo-check",
                "-C",
                str(self.w.work),
                "-s",
                "workspace-write",
                "-c",
                "sandbox_workspace_write.network_access=true",
                "--add-dir",
                str(self.reports),
                "-m",
                MODEL,
                first_prompt("impl", prompt),
            ],
        )
        self.assertEqual(os.path.realpath(call["cwd"]), str(self.w.work))
        (pid,) = self.codex_pids()
        self.assertTrue(running(pid), "launch waits for the thread, not for the turn")
        self.assert_own_group(pid, leader=True)
        self.assertTrue((self.w.team / f"codex-{thread}.state").is_file())
        self.assertIn(thread, self.events().read_text())

    def test_a_read_only_turn_gets_read_only_flags_and_an_output_file_next_to_the_events(self):
        self.w.ctl_write("codex.sleep", "30")
        self.launched(ro=True)
        self.assertTrue(wait_until(lambda: self.w.calls("codex")))
        (call,) = self.w.calls("codex")
        argv = call["argv"]
        events = self.events()
        out = str(events)[: -len(".events")] + ".out"
        self.assertEqual(
            argv[:-1],
            [
                "exec",
                "--json",
                "--skip-git-repo-check",
                "-C",
                str(self.w.work),
                "-s",
                "read-only",
                "--ignore-rules",
                "-o",
                out,
                "-m",
                MODEL,
            ],
        )
        self.assertTrue(argv[-1].startswith(first_prompt("impl", self.w.team / "prompts" / "impl.md")))
        (pid,) = self.codex_pids()
        self.assert_own_group(pid)

    def test_the_role_effort_is_passed_as_a_config_value(self):
        self.launched(TEAMMATE_EFFORT="high")
        self.assertTrue(wait_until(lambda: self.w.calls("codex")))
        argv = self.w.calls("codex")[0]["argv"]
        i = argv.index('model_reasoning_effort="high"')
        self.assertEqual(argv[i - 1], "-c")
        self.assertNotIn("model_reasoning_effort", " ".join(self.w.calls("codex")[0]["argv"][: i - 1]))

    def test_a_live_session_with_the_same_name_blocks_a_second_launch_but_a_finished_one_does_not(self):
        self.w.ctl_write("codex.sleep", "30")
        self.launched()
        again = self.launch()
        self.assertEqual(again.code, BAD_USAGE, again.text)
        self.assertIn("impl", again.out)
        self.kill_fakes()
        self.assertTrue(wait_until(lambda: not running(self.codex_pids()[0])))
        self.w.ctl_write("codex.sleep", "0")
        self.assertEqual(self.launch().code, 0)

    def test_a_codex_that_prints_no_thread_fails_the_launch_and_keeps_its_stderr(self):
        self.w.ctl_write("codex.mode", "silent")
        done = self.launch()
        self.assertEqual(done.code, 1, done.text)
        self.assertIn("thread.started", done.out)
        self.assertIn("codex: boom", done.out)
        self.assertEqual(list(self.w.team.glob("codex-*.state")), [])
        self.assertEqual(len(list(self.w.team.glob("codex-impl.*.err"))), 1)

    def test_a_missing_codex_fails_the_launch(self):
        self.w.uninstall("codex")
        done = self.launch()
        self.assertEqual(done.code, 1, done.text)
        self.assertIn("codex is not on PATH", done.out)


@live_turn
class TestSend(CodexCase):
    def test_a_writer_resumes_its_thread_with_the_message_on_stdin_in_its_workdir(self):
        thread = self.launched()
        self.turn_ends()
        done = self.send(thread, "do the next thing\n")
        self.assertEqual(done.code, 0, done.text)
        self.turn_ends()
        resume = self.w.calls("codex")[1]
        self.assertEqual(
            resume["argv"],
            [
                "exec",
                "resume",
                "--json",
                "--skip-git-repo-check",
                "-c",
                'sandbox_mode="workspace-write"',
                "-c",
                "sandbox_workspace_write.network_access=true",
                "-c",
                f'sandbox_workspace_write.writable_roots=["{toml_path(self.reports)}"]',
                "-m",
                MODEL,
                thread,
                "-",
            ],
        )
        self.assertEqual(resume["stdin"], "do the next thing\n")
        self.assertEqual(os.path.realpath(resume["cwd"]), str(self.w.work))
        self.assertEqual((self.w.team / f"codex-{thread}.msg").read_text(), "do the next thing\n")

    def test_a_send_into_a_removed_workdir_exits_1_and_records_nothing(self):
        thread = self.launched()
        self.turn_ends()
        state = self.w.team / f"codex-{thread}.state"
        before = state.read_text()
        shutil.rmtree(self.w.work)
        done = self.send(thread)
        self.assertEqual(done.code, 1, done.text)
        self.assertEqual(state.read_text(), before)
        self.assertEqual(len(self.w.calls("codex")), 1)

    def test_a_read_only_session_resumes_read_only(self):
        thread = self.launched(ro=True)
        self.turn_ends()
        self.assertEqual(self.send(thread).code, 0)
        self.turn_ends()
        argv = self.w.calls("codex")[1]["argv"]
        out = str(self.events())[: -len(".events")] + ".out"
        self.assertEqual(
            argv,
            [
                "exec",
                "resume",
                "--json",
                "--skip-git-repo-check",
                "-c",
                'sandbox_mode="read-only"',
                "--ignore-rules",
                "-o",
                out,
                "-m",
                MODEL,
                thread,
                "-",
            ],
        )

    def test_a_running_turn_an_empty_message_and_an_unknown_session_are_refused(self):
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        busy = self.send(thread)
        self.assertEqual(busy.code, 1, busy.text)
        self.assertIn("still running", busy.out)
        self.assertEqual(len(self.w.calls("codex")), 1)
        empty = self.send(thread, "")
        self.assertEqual(empty.code, 1, empty.text)
        unknown = self.send("00000000-0000-0000-0000-000000000000")
        self.assertEqual(unknown.code, 1, unknown.text)
        self.assertIn("no Codex session", unknown.out)

    def test_a_stopped_session_can_be_sent_to_and_works_again(self):
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        self.assertEqual(self.op("stop", self.w.team, thread).code, 0)
        self.assertEqual(self.status()[thread][2], "stopped")
        self.assertEqual(self.send(thread).code, 0)
        self.assertEqual(self.status()[thread][2], "working")


@live_turn
class TestStatus(CodexCase):
    def test_a_session_reads_working_during_its_turn_and_done_after_it(self):
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        row = self.status()[thread]
        self.assertEqual(row[1:3], ["-", "working"], row)
        self.assertLess(abs(int(row[3]) - time.time()), 60)
        self.kill_fakes()
        self.assertTrue(wait_until(lambda: not running(self.codex_pids()[0])))
        self.assertEqual(self.status()[thread][2], "done")

    def test_stopped_is_reported_only_after_stop(self):
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        self.assertEqual(self.op("stop", self.w.team, thread).code, 0)
        self.assertEqual(self.status()[thread][1:3], ["-", "stopped"])

    def test_no_sessions_print_nothing_and_exit_0(self):
        done = self.op("status", self.w.team)
        self.assertEqual((done.code, done.out), (0, ""), done.text)

    def test_the_last_activity_is_the_rollout_of_the_thread_else_the_events_file(self):
        thread = self.launched()
        self.turn_ends()
        events = self.events()
        os.utime(events, (1_600_000_000, 1_600_000_000))
        self.assertEqual(self.status()[thread][3], "1600000000")
        self.rollout(thread, 1_700_000_000)
        self.rollout("11111111-1111-1111-1111-111111111111", 1_800_000_000)
        self.assertEqual(self.status()[thread][3], "1700000000")

    def old_session(self):
        """A finished session whose events file was last written long ago."""
        thread = self.launched()
        self.turn_ends()
        events = self.events()
        os.utime(events, (OLD, OLD))
        return thread, events

    def activity(self, thread):
        rows = self.status()
        self.assertEqual(list(rows), [thread])
        return int(rows[thread][3])

    def stamped(self, path, thread):
        """Grow `path` under a stale mtime and return the activity, which has to be the time of that status."""
        grow(path, OLD)
        before = int(time.time())
        seen = self.activity(thread)
        self.assertGreaterEqual(seen, before)
        self.assertLessEqual(seen, int(time.time()))
        return seen

    def test_growth_under_a_stale_mtime_counts_as_activity_and_holds_until_the_next_change(self):
        thread, events = self.old_session()
        self.assertEqual(self.activity(thread), OLD)
        seen = self.stamped(events, thread)
        next_second(seen)
        self.assertEqual(self.activity(thread), seen)
        later = int(time.time()) + 10_000
        os.utime(events, (later, later))
        self.assertEqual(self.activity(thread), later)

    def test_a_rollout_that_takes_over_from_the_events_file_starts_from_its_own_mtime(self):
        thread, events = self.old_session()
        self.activity(thread)
        self.stamped(events, thread)
        rollout = self.rollout(thread, OLD + 100)
        # the same size, so only the path tells the two transcripts apart
        rollout.write_bytes(events.read_bytes())
        os.utime(rollout, (OLD + 100, OLD + 100))
        self.assertEqual(self.activity(thread), OLD + 100)
        self.stamped(rollout, thread)

    def test_a_malformed_activity_record_counts_as_a_first_sight(self):
        thread, events = self.old_session()
        damages = {
            "empty": lambda _: b"",
            "text": lambda _: b"not a record\n",
            "not utf-8": lambda _: b"\xff\xfe\x00",
            "not an object": lambda _: b"[]\n",
            "a field missing": without_change_time,
        }
        for label, damage in damages.items():
            with self.subTest(label):
                before = files_below(self.w.team)
                self.activity(thread)
                records = files_below(self.w.team) - before
                self.assertTrue(records, "status recorded nothing under the team dir")
                for record in records:
                    record.write_bytes(damage(record.read_bytes()))
                self.assertEqual(self.activity(thread), OLD)
                self.stamped(events, thread)
                for record in records:
                    record.unlink()
                os.utime(events, (OLD, OLD))


@live_turn
class TestStop(CodexCase):
    def test_stop_ends_the_turns_process_group_and_the_tool_processes_below_it(self):
        for ro in (False, True):
            with self.subTest(read_only=ro):
                name = "ro" if ro else "rw"
                self.w.ctl_write("codex.sleep", "30")
                self.w.ctl_write("codex.child", "1")
                (self.w.ctl / "codex.child.pid").unlink(missing_ok=True)
                before = len(self.codex_pids()) if (self.w.ctl / "fake.pids").exists() else 0
                thread = self.launched(name, ro=ro)
                self.assertTrue(self.w.wait_for(self.w.ctl / "codex.child.pid"))
                pids = self.codex_pids()[before:]
                self.assertEqual(len(pids), 2, pids)
                done = self.op("stop", self.w.team, thread)
                self.assertEqual(done.code, 0, done.text)
                for pid in pids:
                    self.assertTrue(wait_until(lambda p=pid: not running(p)), f"{pid} survived stop")

    def test_stop_of_a_finished_turn_or_an_unknown_session_exits_1(self):
        thread = self.launched()
        self.turn_ends()
        self.assertEqual(self.op("stop", self.w.team, thread).code, 1)
        self.assertEqual(self.op("stop", self.w.team, "00000000-0000-0000-0000-000000000000").code, 1)

    def test_stop_never_signals_a_process_that_reuses_the_recorded_pid(self):
        skip_on_windows("Windows stops a turn through its named Job Object, never a recorded pid")
        self.w.ctl_write("codex.sleep", "30")
        thread = self.launched()
        (recorded,) = self.codex_pids()
        bystander = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", "codex"], start_new_session=True
        )
        self.addCleanup(bystander.wait)
        self.addCleanup(bystander.kill)
        state = self.w.team / f"codex-{thread}.state"
        record = json.loads(state.read_text())
        self.assertIn(record["pid"], {recorded, record["pgid"]}, "the state names the turn's pid")
        record.update(pid=bystander.pid, pgid=bystander.pid)
        state.write_text(json.dumps(record))
        done = self.op("stop", self.w.team, thread)
        self.assertEqual(done.code, 1, done.text)
        self.assertIsNone(bystander.poll())
        self.assertTrue(running(recorded))


@live_turn
class TestReadOnlyReport(CodexCase):
    def test_a_completed_read_only_turn_saves_its_final_message_as_the_report_and_marks_it_done(self):
        self.launched(ro=True)
        self.assertTrue(self.w.wait_for(self.reports / "impl.done"))
        self.assertEqual((self.reports / "impl.md").read_text(), "codex report text\n")
        self.assertEqual(list(self.w.team.glob("codex-impl.*.out*")), [])

    def test_a_turn_that_fails_or_leaves_no_report_makes_no_marker_and_clears_the_stale_one(self):
        for mode in ("fail", "empty", "incomplete"):
            with self.subTest(mode=mode):
                name = f"ro-{mode}"
                self.w.ctl_write("codex.mode", mode)
                self.reports.mkdir(exist_ok=True)
                (self.reports / f"{name}.done").write_text("")
                count = len(self.w.calls("codex")) + 1
                self.launched(name, ro=True)
                self.assertTrue(self.w.wait_finished("codex", count=count))
                self.assertTrue(wait_until(lambda n=name: not list(self.w.team.glob(f"codex-{n}.*.out"))))
                self.assertFalse((self.reports / f"{name}.done").exists())
                self.assertFalse((self.reports / f"{name}.md").exists())

    def test_a_report_path_that_is_a_symlink_is_replaced_not_followed(self):
        victim = self.w.root / "victim.txt"
        victim.write_text("keep\n")
        self.reports.mkdir(exist_ok=True)
        (self.reports / "impl.md").symlink_to(victim)
        self.launched(ro=True)
        self.assertTrue(self.w.wait_for(self.reports / "impl.done"))
        self.assertFalse((self.reports / "impl.md").is_symlink())
        self.assertEqual((self.reports / "impl.md").read_text(), "codex report text\n")
        self.assertEqual(victim.read_text(), "keep\n")

    def test_a_later_turn_is_judged_by_its_own_events_not_an_earlier_turns(self):
        thread = self.launched(ro=True)
        self.assertTrue(self.w.wait_for(self.reports / "impl.done"))
        self.turn_ends()
        self.w.ctl_write("codex.mode", "incomplete")
        self.assertEqual(self.send(thread).code, 0)
        self.turn_ends()
        self.assertTrue(wait_until(lambda: not list(self.w.team.glob("codex-impl.*.out"))))
        self.assertFalse((self.reports / "impl.done").exists())


@live_turn
class TestTail(CodexCase):
    def tail(self, thread, n="8"):
        return self.op("tail", self.w.team, "impl", thread, n)

    def events_with(self, thread, items):
        self.turn_ends()
        with open(self.events(), "a") as log:
            log.write("not json\n")
            for item in items:
                log.write(json.dumps({"type": "item.completed", "item": item}) + "\n")
            log.write(
                json.dumps({"type": "item.started", "item": {"type": "command_execution", "command": "no"}}) + "\n"
            )

    def test_it_prints_the_transcript_line_the_last_n_tool_calls_and_the_last_message(self):
        thread = self.launched()
        self.events_with(
            thread,
            [
                {"type": "command_execution", "command": "ls\t-la"},
                {"type": "reasoning", "text": "thinking"},
                {"type": "error", "message": "oops"},
                {"type": "mcp_tool_call", "tool": "search"},
                {"type": "web_search", "query": "cats"},
                {"type": "agent_message", "text": "a\tb" + "x" * 300},
            ],
        )
        done = self.tail(thread, "2")
        self.assertEqual(done.code, 0, done.text)
        lines = done.out.splitlines()
        self.assertTrue(lines[0].startswith(f"transcript: {self.events()}  (last write "), lines[0])
        self.assertEqual(
            lines[1:], ["TOOL  mcp_tool_call: search", "TOOL  web_search: cats", "SAID  " + ("a b" + "x" * 300)[:240]]
        )

    def test_it_names_the_rollout_and_its_age_when_the_thread_has_one(self):
        thread = self.launched()
        self.turn_ends()
        rollout = self.rollout(thread, int(time.time()) - 605)
        done = self.tail(thread)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual(done.out.splitlines()[0], f"transcript: {rollout}  (last write 10 min ago)")

    def test_a_tool_command_is_cut_at_160_characters(self):
        thread = self.launched()
        self.events_with(thread, [{"type": "command_execution", "command": "c" * 400}])
        self.assertIn("TOOL  command_execution: " + "c" * 160, self.tail(thread).out.splitlines())

    def test_an_unknown_session_exits_3_naming_the_label(self):
        done = self.op("tail", self.w.team, "ghost", "00000000-0000-0000-0000-000000000000", "8")
        self.assertEqual(done.code, 3, done.text)
        self.assertIn("ghost", done.out)


class TestSkills(CodexCase):
    def setUp(self):
        super().setUp()
        home = self.w.home
        self.paths = {}
        for name, root in {
            "alpha": home / ".agents" / "skills",
            "beta": home / ".codex" / "skills",
            "sys": home / ".codex" / "skills" / ".system",
            "delta": home / ".codex" / "plugins" / "cache" / "p" / "v" / "skills",
            "eps": self.w.checkout / ".agents" / "skills",
            "Zed": self.w.checkout / ".agents" / "skills",
            "_private": home / ".agents" / "skills",
        }.items():
            path = root / name / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(f"---\nname: {name}\n---\n")
            self.paths[name] = path
        shadow = self.w.checkout / ".agents" / "skills" / "alpha" / "SKILL.md"
        shadow.parent.mkdir(parents=True)
        shadow.write_text("---\nname: alpha\n---\n")

    def test_list_skills_prints_each_loadable_name_once_in_c_order_with_its_first_file(self):
        done = self.op("list-skills", self.w.team)
        self.assertEqual(done.code, 0, done.text)
        want = [f"{n}\t{self.paths[n]}" for n in ("Zed", "alpha", "beta", "delta", "eps", "sys")]
        self.assertEqual(done.out.splitlines(), want)

    def test_has_skill_accepts_a_skill_in_any_search_root_and_rejects_the_rest(self):
        for name in ("alpha", "beta", "sys", "delta", "eps"):
            with self.subTest(name=name):
                self.assertEqual(self.op("has-skill", self.w.team, name).code, 0)
        for name in ("nosuch", "_private", "../alpha"):
            with self.subTest(name=name):
                self.assertEqual(self.op("has-skill", self.w.team, name).code, 1)

    def test_a_team_env_with_only_the_old_worktree_key_still_finds_the_repos_skills(self):
        self.w.write_team_env(harness="codex", repo=False, extra=[f"WORKTREE={self.w.checkout}"])
        self.assertEqual(self.op("has-skill", self.w.team, "eps").code, 0)

    def test_the_codex_home_environment_variable_moves_the_search_root(self):
        elsewhere = self.w.root / "elsewhere"
        (elsewhere / "skills" / "moved").mkdir(parents=True)
        (elsewhere / "skills" / "moved" / "SKILL.md").write_text("---\nname: moved\n---\n")
        self.assertEqual(self.op("has-skill", self.w.team, "moved", CODEX_HOME=str(elsewhere)).code, 0)
        self.assertEqual(self.op("has-skill", self.w.team, "beta", CODEX_HOME=str(elsewhere)).code, 1)


class TestPreflight(CodexCase):
    RULES = (
        'prefix_rule(pattern=["git", "add"], decision="allow")\n'
        'prefix_rule(pattern=["git", "commit"], decision="allow")\n'
    )

    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.w.checkout)], check=True)

    def rules(self, text=RULES):
        path = self.w.home / ".codex" / "rules"
        path.mkdir(parents=True, exist_ok=True)
        (path / "default.rules").write_text(text)

    def preflight(self):
        return self.op("preflight", self.w.team, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")

    def test_codex_and_the_rules_writers_need_are_reported_ok(self):
        self.rules()
        done = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        lines = done.out.splitlines()
        self.assertGreaterEqual(len(lines), 4, lines)
        self.assertEqual([x for x in lines if not x.startswith("OK    ")], [])
        for start in ("OK    codex found", "OK    codex rules cover"):
            self.assertTrue(any(x.startswith(start) for x in lines), lines)

    def test_a_missing_codex_fails(self):
        self.rules()
        self.w.uninstall("codex")
        done = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        self.assertIn("FAIL  codex not on PATH", done.out.splitlines())
        self.assertNotIn("Traceback", done.err)

    def test_no_rule_for_a_command_writers_need_fails_naming_the_line_to_add(self):
        done = self.preflight()
        self.assertEqual(done.code, 1, done.text)
        fails = [line for line in done.out.splitlines() if line.startswith("FAIL  codex: writers need `git ")]
        self.assertEqual(len(fails), 2, done.out)
        self.assertIn('prefix_rule(pattern=["git", "add"], decision="allow")', fails[0])

    def test_a_forbidding_or_prompting_rule_fails_and_a_broad_allow_warns(self):
        commit = 'prefix_rule(pattern=["git", "commit"], decision="allow")\n'
        cases = (
            (
                'prefix_rule(pattern=["git", "add"], decision="forbidden")\n' + commit,
                "FAIL  codex: writers need `git add`",
                1,
            ),
            (
                'prefix_rule(pattern=["git", "add"], decision="prompt")\n' + commit,
                "FAIL  codex: writers need `git add`",
                1,
            ),
            ('prefix_rule(pattern=["git"], decision="allow")\n', 'WARN  codex: prefix_rule(pattern=["git"]', 0),
        )
        for text, line, code in cases:
            with self.subTest(rules=text):
                self.rules(text)
                done = self.preflight()
                self.assertEqual(done.code, code, done.text)
                self.assertTrue(any(x.startswith(line) for x in done.out.splitlines()), done.out)

    def test_a_hooks_path_a_writer_can_write_fails_and_one_outside_every_writable_root_passes(self):
        self.rules()
        git = ["git", "-C", str(self.w.checkout), "config", "--local", "core.hooksPath"]
        for path, code in (("hooks", 1), (str(self.reports / "hooks"), 1), (str(self.w.root / "safe-hooks"), 0)):
            with self.subTest(hooks_path=path):
                subprocess.run([*git, path], check=True)
                done = self.preflight()
                self.assertEqual(done.code, code, done.text)
                failed = [x for x in done.out.splitlines() if x.startswith("FAIL  codex: core.hooksPath in ")]
                self.assertEqual(len(failed), code, done.out)

    def test_a_team_env_with_no_repo_warns_that_hooks_were_not_checked(self):
        self.rules()
        self.w.write_team_env(harness="codex", repo=False)
        done = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        self.assertTrue(
            any(x.startswith("WARN  codex: team.env sets neither REPO nor WORKTREE") for x in done.out.splitlines()),
            done.out,
        )


class TestUsage(CodexCase):
    def test_every_operation_called_without_its_arguments_exits_5(self):
        for name in ("launch", "send", "status", "stop", "tail", "has-skill", "list-skills", "available", "preflight"):
            with self.subTest(op=name):
                self.assertEqual(self.op(name).code, BAD_USAGE)


if __name__ == "__main__":
    unittest.main()
