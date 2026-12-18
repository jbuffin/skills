"""Codex and Copilot teammates in an Admiral ship are crew boats, writers and read-only ones alike."""

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import (
    ADMIRAL_DRIVER,
    SCRIPTS,
    WorldCase,
    boat,
    rfc3339,
    split_launch,
)

from evals.helpers import skip_on_windows

LAUNCH = SCRIPTS / "launch-teammate.py"
TAIL = SCRIPTS / "teammate-tail.py"
RETASK = SCRIPTS / "retask.py"
STATUS = ADMIRAL_DRIVER / "status.py"

OK = 0
FAILED = 1
USAGE = 5
NOT_LISTED = 3

AUTOPILOT = "Admiral takes no Codex or Copilot crew boats under autopilot on Windows"
# Copilot has no bash tool on Windows
SHELL = "powershell" if sys.platform == "win32" else "bash"
COPILOT_TOOLS = [SHELL, "view", "edit", "create", "glob", "grep"]
COPILOT_DENIES = [
    "shell(git push:*)",
    "shell(gh pr merge:*)",
    "shell(gh pr create:*)",
    "shell(gh api:*)",
    "shell(gh issue:*)",
]
# what drivers/copilot gives a read-only teammate outside a ship
COPILOT_READ_ONLY = [
    "--available-tools",
    SHELL,
    "view",
    "glob",
    "grep",
    "--deny-tool=write",
    "--allow-tool",
    "shell(git log)",
    "shell(git show)",
    "shell(git diff)",
    "shell(git status)",
    "shell(gh pr view)",
    "shell(gh pr diff)",
    "shell(gh issue view)",
]


def unquoted(value):
    """A -c value as codex reads it: TOML, or the raw string when that fails, so quotes don't matter."""
    return value.replace('"', "")


def flag_groups(args):
    """{flag: [values]} for an --arg list: a token that starts with '-' opens a group, the tokens after it fill it."""
    groups, order, current = {}, [], None
    for token in args:
        if token.startswith("-"):
            current = token
            order.append(token)
            groups.setdefault(token, [])
            groups[token].append([])
        else:
            groups[current][-1].append(token)
    return groups, order


class LaunchCase(WorldCase):
    """A harness's launch inside the ship; the boat it starts is already active (launch waits for the first hook)."""

    harness = "codex"

    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness=self.harness, extra=self.team_extra())
        self.w.prompt("alpha")
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time())))

    def team_extra(self):
        return []

    def launch(self, *opts, name="alpha", **env):
        return self.w.run(LAUNCH, *opts, self.w.team, name, self.w.work, **env)

    def crew_launched(self, *opts, **env):
        done = self.launch(*opts, **env)
        self.assertEqual((done.code, done.err), (OK, ""), done.text)
        calls = self.w.crew_calls("launch")
        self.assertEqual(len(calls), 1, self.w.admiral())
        flags, args = split_launch(self, calls[0], "alpha")
        return done, calls[0], flags, args


class TestCodexWriterLaunch(LaunchCase):
    """A Codex writer is a crew boat; the --arg values are the interactive flags, in order."""

    harness = "codex"

    def test_arg_values_in_order_without_an_effort(self):
        self.w.write_team_env(harness="codex", extra=["MODEL_TEST_WRITER=gpt-5.5"])
        _, _, _, args = self.crew_launched("--role", "test-writer")
        self.assertEqual(
            args,
            [
                "-s",
                "workspace-write",
                "-c",
                "sandbox_workspace_write.network_access=true",
                "--add-dir",
                f"{self.w.team}/reports",
                "-m",
                "gpt-5.5",
                "-a",
                "never",
            ],
        )
        self.assertEqual(self.w.calls("codex"), [])
        self.assertEqual([self.w.registry()[-1][i] for i in (0, 1, 3)], ["alpha", "alpha", "-"])

    def test_arg_values_in_order_with_an_effort(self):
        self.w.write_team_env(harness="codex", extra=["MODEL_TEST_WRITER=gpt-5.5", "EFFORT_TEST_WRITER=high"])
        _, _, _, args = self.crew_launched("--role", "test-writer")
        self.assertEqual(
            [unquoted(a) for a in args],
            [
                "-s",
                "workspace-write",
                "-c",
                "sandbox_workspace_write.network_access=true",
                "--add-dir",
                f"{self.w.team}/reports",
                "-m",
                "gpt-5.5",
                "-c",
                "model_reasoning_effort=high",
                "-a",
                "never",
            ],
        )

    def test_under_autopilot_a_writer_is_still_a_crew_boat(self):
        skip_on_windows(AUTOPILOT)
        _, _, flags, _ = self.crew_launched("--role", "test-writer", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(flags["--harness"], ["codex"])
        self.assertEqual(self.w.calls("codex"), [])

    def test_a_boat_admiral_refuses_stops_the_launch_with_its_reason(self):
        skip_on_windows(AUTOPILOT)
        self.w.ctl_write("launch.rc", "1")
        self.w.ctl_write("launch.msg", "admiral: risk codex-autopilot is not accepted; don't relaunch\n")
        done = self.launch("--role", "test-writer", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(len(self.w.crew_calls("launch")), 1, done.text)
        self.assertEqual(done.code, FAILED, done.text)
        self.assertIn("risk codex-autopilot is not accepted", done.text)
        self.assertEqual(self.w.calls("codex"), [])
        self.assertEqual(self.w.registry(), [])


class TestCopilotWriterLaunch(LaunchCase):
    """A Copilot writer is a crew boat; the list ends on --model, a single-value flag, before the prompt."""

    harness = "copilot"

    def groups(self, *opts, **env):
        _, _, _, args = self.crew_launched("--role", "test-writer", *opts, **env)
        return args, *flag_groups(args)

    def test_the_writer_flags_without_an_effort(self):
        self.w.write_team_env(harness="copilot", extra=["MODEL_TEST_WRITER=gpt-5.5"])
        args, groups, _ = self.groups()
        self.assertEqual(
            sorted(groups),
            ["--add-dir", "--allow-all-tools", "--available-tools", "--deny-tool", "--model", "--no-ask-user"],
        )
        self.assertEqual(groups["--no-ask-user"], [[]])
        self.assertEqual(groups["--allow-all-tools"], [[]])
        self.assertEqual(groups["--available-tools"], [COPILOT_TOOLS])
        self.assertEqual(groups["--deny-tool"], [COPILOT_DENIES])
        self.assertEqual(groups["--model"], [["gpt-5.5"]])
        self.assertEqual(args[-2:], ["--model", "gpt-5.5"])
        self.assertEqual(self.w.calls("copilot"), [])

    def test_under_autopilot_a_writer_is_still_a_crew_boat(self):
        skip_on_windows(AUTOPILOT)
        _, _, flags, _ = self.crew_launched("--role", "test-writer", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(flags["--harness"], ["copilot"])
        self.assertEqual(self.w.calls("copilot"), [])

    def test_an_effort_adds_reasoning_effort(self):
        self.w.write_team_env(harness="copilot", extra=["MODEL_TEST_WRITER=gpt-5.5", "EFFORT_TEST_WRITER=high"])
        args, groups, _ = self.groups()
        self.assertEqual(groups["--reasoning-effort"], [["high"]])
        self.assertEqual(args[-2:], ["--model", "gpt-5.5"])

    def test_no_effort_passes_no_reasoning_effort(self):
        _, groups, _ = self.groups()
        self.assertNotIn("--reasoning-effort", groups)

    def test_add_dir_has_the_team_dir_and_the_scripts_dir_and_the_extra_dirs(self):
        extra = self.w.root / "preflight-scripts"
        extra.mkdir()
        self.w.write_team_env(harness="copilot", extra=[f"PREFLIGHT_SCRIPTS={extra}"])
        _, groups, _ = self.groups()
        dirs = [d for values in groups["--add-dir"] for d in values]
        self.assertEqual(len(dirs), len(set(dirs)), dirs)
        self.assertIn(str(self.w.team), dirs)
        self.assertIn(str(SCRIPTS), dirs)
        self.assertIn(str(extra), dirs)

    def test_an_effort_with_the_wrong_shape_exits_5_before_any_launch(self):
        self.w.write_team_env(harness="copilot", extra=["EFFORT_TEST_WRITER='hi gh'"])
        done = self.launch("--role", "test-writer")
        self.assertEqual(done.code, USAGE, done.text)
        self.assertEqual(self.w.crew_calls("launch"), [])


class TestCodexReadOnlyLaunch(LaunchCase):
    """A read-only Codex teammate is a crew boat in a read-only sandbox."""

    harness = "codex"

    def team_extra(self):
        return ["MODEL_REVIEWER=gpt-5.5", "EFFORT_REVIEWER=high"]

    def assert_read_only(self, args):
        self.assertEqual([args[i + 1] for i, a in enumerate(args) if a == "-s"], ["read-only"], args)
        self.assertNotIn("workspace-write", args)
        self.assertNotIn(f"{self.w.team}/reports", args)
        self.assertEqual(self.w.calls("codex"), [])

    def test_a_reviewer_is_a_boat_with_its_model_and_effort(self):
        _, _, flags, args = self.crew_launched("--read-only", "--role", "reviewer")
        self.assertEqual(flags["--harness"], ["codex"])
        self.assert_read_only(args)
        self.assertEqual(args[args.index("-m") + 1], "gpt-5.5")
        self.assertIn("model_reasoning_effort=high", [unquoted(a) for a in args])

    def test_under_autopilot_a_crew_member_reviewer_is_a_boat_too(self):
        skip_on_windows(AUTOPILOT)
        _, _, flags, args = self.crew_launched(
            "--read-only", "--role", "reviewer", "--member", "crew-lead", ADMIRAL_AUTOPILOT="1"
        )
        self.assertEqual((flags["--harness"], flags["--member"]), (["codex"], ["crew-lead"]))
        self.assert_read_only(args)


class TestCopilotReadOnlyLaunch(LaunchCase):
    """A read-only Copilot teammate is a crew boat with the read-only tool lists."""

    harness = "copilot"

    def team_extra(self):
        return ["MODEL_REVIEWER=gpt-5.5", "EFFORT_REVIEWER=high"]

    def assert_read_only(self, args):
        self.assertIn("--available-tools", args)
        start = args.index("--available-tools")
        end = start + len(COPILOT_READ_ONLY)
        self.assertEqual(args[start:end], COPILOT_READ_ONLY)
        # nothing more is allowed: the list ends there
        self.assertTrue(end == len(args) or args[end].startswith("-"), args)
        self.assertEqual((args.count("--available-tools"), args.count("--allow-tool")), (1, 1), args)
        for loose in ("--allow-all-tools", "edit", "create"):
            self.assertNotIn(loose, args)
        self.assertEqual(self.w.calls("copilot"), [])

    def test_a_reviewer_is_a_boat_with_its_model_and_effort(self):
        _, _, flags, args = self.crew_launched("--read-only", "--role", "reviewer")
        self.assertEqual(flags["--harness"], ["copilot"])
        self.assert_read_only(args)
        self.assertEqual(args[args.index("--model") + 1], "gpt-5.5")
        self.assertEqual(args[args.index("--reasoning-effort") + 1], "high")

    def test_under_autopilot_a_crew_member_reviewer_is_a_boat_too(self):
        skip_on_windows(AUTOPILOT)
        _, _, flags, args = self.crew_launched(
            "--read-only", "--role", "reviewer", "--member", "crew-lead", ADMIRAL_AUTOPILOT="1"
        )
        self.assertEqual((flags["--harness"], flags["--member"]), (["copilot"], ["crew-lead"]))
        self.assert_read_only(args)

    def test_a_boat_admiral_refuses_is_not_replaced_by_a_session_of_its_own(self):
        skip_on_windows(AUTOPILOT)
        self.w.ctl_write("launch.rc", "1")
        self.w.ctl_write("launch.msg", 'admiral: --arg "--allow-tool" is refused\n')
        done = self.launch("--read-only", "--role", "reviewer", ADMIRAL_AUTOPILOT="1")
        self.assertEqual(len(self.w.crew_calls("launch")), 1, done.text)
        self.assertEqual(done.code, FAILED, done.text)
        self.assertIn('"--allow-tool" is refused', done.text)
        self.assertEqual(self.w.calls("copilot"), [])
        self.assertEqual(self.w.registry(), [])


class TestAutopilotOnWindows(LaunchCase):
    """Under autopilot Admiral refuses Codex and Copilot boats on Windows, so the launch stops before it."""

    def test_a_codex_or_copilot_launch_exits_1_and_launches_nothing(self):
        self.w.fake_platform("win32")
        for harness in ("codex", "copilot"):
            with self.subTest(harness):
                self.w.write_team_env(harness=harness)
                done = self.launch("--role", "test-writer", ADMIRAL_AUTOPILOT="1")
                self.assertEqual(done.code, FAILED, done.text)
                self.assertIn("autopilot", done.text)
                self.assertEqual(self.w.crew_calls("launch"), [])


class TestCopilotBoatShellToolOnWindows(LaunchCase):
    """Windows has no `bash` tool in Copilot, so a crew boat's tool list names `powershell`."""

    harness = "copilot"

    def team_extra(self):
        return ["MODEL_REVIEWER=gpt-5.5"]

    def setUp(self):
        super().setUp()
        self.w.fake_platform("win32")

    def tools(self, *opts, **env):
        _, _, _, args = self.crew_launched(*opts, **env)
        return flag_groups(args)[0]["--available-tools"]

    def test_a_read_only_boat_gets_powershell(self):
        tools = self.tools("--read-only", "--role", "reviewer")
        self.assertEqual(tools, [["powershell", "view", "glob", "grep"]])

    def test_a_writer_boat_gets_powershell(self):
        tools = self.tools("--role", "test-writer")
        self.assertEqual(tools, [["powershell", "view", "edit", "create", "glob", "grep"]])


class TestLaunchRefusedBeforeAdmiral(WorldCase):
    def test_a_read_only_codex_teammate_with_a_name_admiral_would_refuse_exits_5(self):
        self.w.write_team_env(harness="codex", extra=["MODEL_REVIEWER=gpt-5.5"])
        self.w.prompt("Mixed_Case.1")
        done = self.w.run(LAUNCH, "--read-only", "--role", "reviewer", self.w.team, "Mixed_Case.1", self.w.work)
        self.assertEqual(done.code, USAGE, done.text)
        self.assertIn("Mixed_Case.1", done.text)
        self.assertEqual(self.w.crew_calls("launch"), [])
        self.assertEqual(self.w.calls("codex"), [])

    def test_an_unknown_harness_read_only_launch_exits_5_with_a_message(self):
        self.w.write_team_env(harness="nosuch", extra=["MODEL_REVIEWER=x"])
        self.w.prompt("alpha")
        done = self.w.run(LAUNCH, "--read-only", "--role", "reviewer", self.w.team, "alpha", self.w.work)
        self.assertEqual(done.code, USAGE, done.text)
        self.assertIn("nosuch", done.text)
        self.assertEqual(self.w.admiral(), [])


class TestCodexRawTail(WorldCase):
    """For a writer boat, tail prints the transcript path and the last <n> lines raw, each cut to 300 characters."""

    CUT = 300

    def setUp(self):
        super().setUp()
        self.w.write_team_env(harness="codex")
        self.w.register("alpha")

    def transcript(self, lines):
        path = self.w.root / "transcripts" / "rollout-2026-10-25T10-00-00-abc.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="")
        return path

    def tail(self, path, n):
        self.w.boats(boat("alpha", "underway", transcript=str(path)))
        return self.w.run(TAIL, self.w.team, "alpha", n)

    def test_prints_the_path_and_the_last_n_lines_raw(self):
        events = [json.dumps({"type": "event_msg", "payload": {"type": "agent_message", "n": i}}) for i in range(25)]
        path = self.transcript(events)
        done = self.tail(path, 4)
        self.assertEqual(done.code, OK, done.text)
        lines = done.out.splitlines()
        self.assertIn(str(path), lines[0])
        self.assertTrue(lines[0].startswith("transcript:"), lines[0])
        self.assertEqual(lines[1:], events[-4:])

    def test_each_line_is_cut_to_300_characters(self):
        long = '{"type":"response_item","text":"' + "x" * 500 + '"}'
        short = '{"type":"event_msg","payload":{"type":"task_complete"}}'
        path = self.transcript([long, short])
        done = self.tail(path, 2)
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(done.out.splitlines()[1:], [long[: self.CUT], short])
        self.assertEqual(len(done.out.splitlines()[1]), self.CUT)

    def test_the_cut_counts_characters_not_bytes(self):
        long = "é" * 400
        path = self.transcript([long])
        done = self.tail(path, 1)
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(done.out.splitlines()[1:], [long[: self.CUT]])

    def test_only_newlines_split_lines(self):
        line = '{"text":"a\u2028b\u2029c"}'
        path = self.transcript([line, "next"])
        done = self.tail(path, 2)
        self.assertEqual(done.out.split("\n")[1:3], [line, "next"])

    def test_control_characters_are_blanked(self):
        path = self.transcript(["a\x1b[31mred\x07\x00b\ttab\x7f\x9bend"])
        done = self.tail(path, 1)
        self.assertEqual(done.out.split("\n")[1], "a [31mred  b\ttab  end")

    def test_a_null_transcript_exits_3(self):
        self.w.boats(boat("alpha", "underway", transcript=None))
        done = self.w.run(TAIL, self.w.team, "alpha", 5)
        self.assertEqual(done.code, NOT_LISTED, done.text)

    def test_an_unlisted_boat_exits_3(self):
        self.w.boats()
        done = self.w.run(TAIL, self.w.team, "alpha", 5)
        self.assertEqual(done.code, NOT_LISTED, done.text)
        self.assertEqual(len(self.w.crew_calls("list")), 1)

    def test_a_failed_listing_exits_3(self):
        self.w.ctl_write("list.rc", "1")
        done = self.w.run(TAIL, self.w.team, "alpha", 5)
        self.assertEqual(done.code, NOT_LISTED, done.text)
        self.assertEqual(len(self.w.crew_calls("list")), 1)


def stamped(at, kind, key, body):
    """A transcript line; both harnesses stamp theirs to the millisecond."""
    when = f"{time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at))}.{int(at % 1 * 1000):03d}Z"
    return {"timestamp": when, "type": kind, key: body}


def codex_job(at):
    """The line a Codex rollout records a message given to the session with."""
    payload = {"type": "item_completed", "turn_id": "t1", "item": {"type": "UserMessage"}}
    return stamped(at, "event_msg", "payload", payload)


def codex_end(message, at):
    """The line a Codex rollout ends a turn with."""
    payload = {"type": "task_complete", "turn_id": "t1", "last_agent_message": message}
    return stamped(at, "event_msg", "payload", payload)


def codex_turn(message, at):
    return [codex_job(at), codex_end(message, at)]


def copilot_job(at, **data):
    return stamped(at, "user.message", "data", {"content": "You are teammate alpha.", **data})


def copilot_end(message, at):
    """A Copilot turn's end: a message that calls a tool, then the closing one."""

    def said(text, tools):
        return stamped(at, "assistant.message", "data", {"content": text, "toolRequests": tools})

    closed = stamped(at, "assistant.turn_end", "data", {"turnId": "1"})
    return [said("looking first", [{"name": "view"}]), said(message, []), closed]


def copilot_turn(message, at):
    return [copilot_job(at, delivery="idle"), *copilot_end(message, at)]


class ReportCase(LaunchCase):
    """A read-only boat writes no file, so the status poll saves its closing message as its report."""

    def turns(self, *lines, state="idle"):
        transcript = self.w.root / "transcript.jsonl"
        transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
        self.w.boats(boat("alpha", state, last_activity=rfc3339(time.time()), transcript=str(transcript)))
        done = self.w.run(STATUS, self.w.team)
        self.assertEqual((done.code, done.err), (OK, ""), done.text)
        return done

    def report(self):
        report, marker = self.w.team / "reports" / "alpha.md", self.w.team / "reports" / "alpha.done"
        self.assertEqual(report.exists(), marker.exists())
        return report.read_text() if report.exists() else None

    def backdated_marker(self):
        marker = self.w.team / "reports" / "alpha.done"
        os.utime(marker, (0, 0))
        return marker

    def retask(self):
        message = self.w.root / "round2.md"
        message.write_text("again\n")
        done = self.w.run(RETASK, self.w.team, "alpha", message)
        self.assertEqual(done.code, OK, done.text)


class TestCodexReadOnlyReport(ReportCase):
    def test_the_closing_message_of_a_finished_turn_is_the_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.turns(*codex_turn("## Findings\nnone", time.time()))
        self.assertEqual(self.report(), "## Findings\nnone\n")

    def test_a_finished_turn_counts_when_the_boat_reads_as_underway_again(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.turns(*codex_turn("findings", time.time()), state="underway")
        self.assertEqual(self.report(), "findings\n")

    def test_a_turn_that_ended_before_the_job_was_given_is_not_its_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.turns(*codex_turn("an earlier job", time.time() - 60))
        self.assertIsNone(self.report())

    def test_a_writer_boat_writes_its_own_report(self):
        self.crew_launched("--role", "test-writer")
        self.turns(*codex_turn("done", time.time()))
        self.assertIsNone(self.report())

    def test_the_old_turn_that_ends_after_a_re_task_is_not_the_new_jobs_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        first_job = codex_job(time.time())
        self.retask()
        old_end = codex_end("first round", time.time() + 1)
        self.turns(first_job, old_end)
        self.assertIsNone(self.report())
        self.turns(first_job, old_end, *codex_turn("second round", time.time() + 2))
        self.assertEqual(self.report(), "second round\n")

    def test_a_re_tasked_boat_replaces_its_report_with_the_new_jobs(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        first = codex_turn("first round", time.time())
        self.turns(*first)
        marker = self.backdated_marker()
        self.retask()
        self.turns(*first)
        self.assertEqual(marker.stat().st_mtime, 0)
        self.turns(*first, *codex_turn("second round", time.time() + 1))
        self.assertEqual(self.report(), "second round\n")
        self.assertGreater(marker.stat().st_mtime, 0)

    def test_a_later_closing_message_replaces_the_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        first = codex_turn("half the findings", time.time())
        self.turns(*first)
        marker = self.backdated_marker()
        self.turns(*first, codex_end("all the findings", time.time() + 1))
        self.assertEqual(self.report(), "all the findings\n")
        self.assertGreater(marker.stat().st_mtime, 0)

    def test_a_closing_message_with_carriage_returns_is_saved_once(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        turn = codex_turn("## Findings\r\nnone", time.time())
        self.turns(*turn)
        marker = self.w.team / "reports" / "alpha.done"
        later = time.time() + 1000
        os.utime(marker, (later, later))
        self.turns(*turn)
        self.assertEqual(marker.stat().st_mtime, later)
        self.assertEqual((self.w.team / "reports" / "alpha.md").read_bytes(), b"## Findings\r\nnone\n")

    def test_a_report_that_cant_be_saved_still_lists_the_boat(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        reports = self.w.team / "reports"
        shutil.rmtree(reports, ignore_errors=True)
        reports.write_text("in the way\n")
        done = self.turns(*codex_turn("findings", time.time()))
        self.assertTrue(done.out.startswith("alpha "), done.text)


class TestCopilotReadOnlyReport(ReportCase):
    harness = "copilot"

    def test_a_boat_still_working_has_no_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.turns(*copilot_turn("half way", time.time()), state="underway")
        self.assertIsNone(self.report())

    def test_the_closing_message_of_a_finished_turn_is_the_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.turns(*copilot_turn("## Findings\nnone", time.time()))
        self.assertEqual(self.report(), "## Findings\nnone\n")

    def test_a_job_steered_into_a_running_turn_gets_its_report(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        first_job = copilot_job(time.time(), delivery="idle")
        self.retask()
        old = copilot_end("before the new job", time.time() + 1)
        self.turns(first_job, *old)
        self.assertIsNone(self.report())
        steered = copilot_job(time.time() + 2, delivery="steering")
        self.turns(first_job, *old, steered, *copilot_end("after it", time.time() + 3))
        self.assertEqual(self.report(), "after it\n")

    def test_a_message_copilot_writes_itself_is_not_a_new_job(self):
        self.crew_launched("--read-only", "--role", "reviewer")
        self.retask()
        injected = copilot_job(time.time() + 1, source="memory")
        sub = {**copilot_job(time.time() + 1), "agentId": "sub"}
        self.turns(injected, sub, *copilot_end("before the new job", time.time() + 2))
        self.assertIsNone(self.report())


if __name__ == "__main__":
    unittest.main()
