"""Windows paths, in either slash style, through the Admiral and Claude drivers."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import (
    ADMIRAL_DRIVER,
    CLAUDE_DRIVER,
    SCRIPTS,
    WorldCase,
    boat,
    rfc3339,
    split_launch,
    stub_harness_preflight,
)
from test_admiral_driver import edit_rules, with_stub_harness

from evals.helpers import write_fake

sys.path.insert(0, str(SCRIPTS))
from platform_paths import real, slashed

OK = 0
NOT_FOUND = 3

UNC = (r"\\server\share\wt", "//server/share/wt", r"\\?\UNC\server\share\wt")


class TestTailTranscriptPaths(WorldCase):
    def test_the_session_and_config_dir_come_from_a_windows_transcript_path(self):
        self.w.register("alpha")
        for transcript in (r"C:\Users\u\.claude\projects\p\abc.jsonl", "C:/Users/u/.claude/projects/p/abc.jsonl"):
            with self.subTest(transcript=transcript):
                self.w.boats(boat("alpha", transcript=transcript))
                done = self.w.run(ADMIRAL_DRIVER / "tail.py", self.w.team, "alpha", "alpha", 5)
                self.assertEqual(done.code, NOT_FOUND, done.text)
                line = done.out.strip().replace("\\", "/")
                self.assertIn("(abc)", line)
                self.assertIn("C:/Users/u/.claude", line)


class DriverLaunchCase(WorldCase):
    """A driver's launch.py called directly, as launch-teammate.py needs a workdir that exists on this platform."""

    driver = ADMIRAL_DRIVER

    def setUp(self):
        super().setUp()
        self.prompt = self.w.prompt("alpha")
        self.w.boats(boat("alpha", last_activity=rfc3339(time.time())))

    def launch(self, workdir, read_only=True):
        flag = "1" if read_only else "0"
        return self.w.run(self.driver / "launch.py", self.w.team, "alpha", workdir, "sonnet", self.prompt, flag)

    def assert_refused_in_one_line(self, done):
        self.assertNotEqual(done.code, OK, done.text)
        self.assertEqual((len(done.out.strip().splitlines()), done.err), (1, ""), done.text)


class TestAdmiralReadOnlyDeny(DriverLaunchCase):
    def denied(self, workdir):
        (self.w.ctl / "admiral.log").unlink(missing_ok=True)
        done = self.launch(workdir)
        self.assertEqual(done.code, OK, done.text)
        (call,) = self.w.crew_calls("launch")
        _, args = split_launch(self, call, "alpha")
        at = args.index("--disallowedTools")
        return args[at + 1 : at + 3]

    def test_a_windows_workdir_is_denied_in_posix_form(self):
        for workdir in (r"C:\work\wt", "C:/work/wt", r"c:\work\wt", r"\\?\C:\work\wt"):
            with self.subTest(workdir=workdir):
                self.assertEqual(self.denied(workdir), ["Edit(//c/work/wt/**)", "NotebookEdit(//c/work/wt/**)"])

    def test_a_posix_workdir_is_denied_as_it_is(self):
        self.assertEqual(self.denied("/Users/x/wt"), ["Edit(//Users/x/wt/**)", "NotebookEdit(//Users/x/wt/**)"])

    def test_a_read_only_launch_on_a_unc_workdir_is_refused(self):
        for workdir in UNC:
            with self.subTest(workdir=workdir):
                self.assert_refused_in_one_line(self.launch(workdir))
                self.assertEqual(self.w.crew_calls("launch"), [])

    def test_a_writer_launch_on_a_unc_workdir_goes_ahead(self):
        done = self.launch(UNC[0], read_only=False)
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual(len(self.w.crew_calls("launch")), 1)


class TestClaudeReadOnlyDeny(DriverLaunchCase):
    driver = CLAUDE_DRIVER

    def sessions(self):
        return [c["argv"] for c in self.w.calls("claude") if "--bg" in c["argv"]]

    # Windows-form only on Windows: claude starts inside the workdir, so it has to exist
    def test_the_workdir_is_denied_in_the_form_claude_code_matches(self):
        done = self.launch(self.w.work)
        self.assertEqual(done.code, OK, done.text)
        (argv,) = self.sessions()
        at = argv.index("--disallowedTools")
        self.assertEqual(argv[at + 1 : at + 3], edit_rules(self.w.work))

    def test_a_read_only_launch_on_a_unc_workdir_is_refused_without_an_in_process_fallback(self):
        for workdir in UNC:
            with self.subTest(workdir=workdir):
                done = self.launch(workdir)
                self.assertNotIn("NO_BG", done.out)
                self.assert_refused_in_one_line(done)
                self.assertEqual(self.sessions(), [])


class TestAdmiralCopilotExtraDirs(DriverLaunchCase):
    # Windows-form only on Windows
    def test_an_absolute_scripts_dir_from_team_env_is_added_on_windows(self):
        with tempfile.TemporaryDirectory() as extra:
            self.w.write_team_env(harness="copilot", extra=[f"TEAM_SCRIPTS={extra}"])
            self.w.fake_platform("win32")
            done = self.launch(self.w.work, read_only=False)
            self.assertEqual(done.code, OK, done.text)
            (call,) = self.w.crew_calls("launch")
            _, args = split_launch(self, call, "alpha")
            self.assertIn(extra, [value for flag, value in zip(args, args[1:]) if flag == "--add-dir"])


def stamped(kind, payload):
    return {"timestamp": rfc3339(time.time() + 1), "type": kind, "payload": payload}


class TestReadOnlyBoatReport(DriverLaunchCase):
    # the transcript path is Windows-form only on Windows
    def test_the_closing_message_in_the_transcript_is_the_report(self):
        self.w.write_team_env(harness="codex")
        done = self.launch(self.w.work)
        self.assertEqual(done.code, OK, done.text)
        self.w.register("alpha")
        asked = {"type": "item_completed", "turn_id": "t1", "item": {"type": "UserMessage"}}
        answered = {"type": "task_complete", "turn_id": "t1", "last_agent_message": "## Findings\nnone"}
        transcript = self.w.root / "transcript.jsonl"
        transcript.write_text("".join(json.dumps(stamped("event_msg", p)) + "\n" for p in (asked, answered)))
        self.w.boats(boat("alpha", "idle", last_activity=rfc3339(time.time()), transcript=str(transcript)))
        done = self.w.run(ADMIRAL_DRIVER / "status.py", self.w.team)
        self.assertEqual((done.code, done.err), (OK, ""), done.text)
        report = self.w.team / "reports" / "alpha.md"
        self.assertTrue(report.exists(), done.text)
        self.assertEqual(report.read_text(), "## Findings\nnone\n")
        self.assertTrue((self.w.team / "reports" / "alpha.done").exists())


class TrustCase(WorldCase):
    """REPO is a Windows path that needn't exist: a trust check compares the text of the paths."""

    covering = (
        (r"C:\work\repo", "C:/work/repo"),
        (r"C:\work\repo", "c:\\work\\repo\\"),
        ("C:/work/repo", r"c:\work"),
        (r"\\server\share\repo", "//server/share/repo"),
    )
    other = (r"C:\work\repo", r"C:\work\repo2")
    native = ("/work/repo", "/work/repo")


class TestAdmiralTrust(TrustCase):
    def setUp(self):
        super().setUp()
        self.script = stub_harness_preflight(self.w, "copilot") / "preflight.py"
        self.config = self.w.home / ".copilot" / "config.json"
        self.config.parent.mkdir(parents=True)

    def trust_warns(self, repo, trusted):
        self.w.write_team_env(harness="copilot", extra=[f"REPO={repo}"], repo=False)
        self.config.write_text(json.dumps({"trustedFolders": [trusted]}))
        done = self.w.run(self.script, self.w.team)
        self.assertEqual(done.code, OK, done.text)
        return [line for line in done.out.splitlines() if line.startswith("WARN  copilot:")]

    def test_a_trusted_folder_covers_the_repo_in_either_slash_style_and_drive_case(self):
        for repo, trusted in self.covering:
            with self.subTest(repo=repo, trusted=trusted):
                self.assertEqual(self.trust_warns(repo, trusted), [])

    def test_a_sibling_with_a_longer_name_does_not_cover_the_repo(self):
        self.assertEqual(len(self.trust_warns(*self.other)), 1)

    def test_a_path_in_the_platforms_own_form_is_covered(self):
        self.assertEqual(self.trust_warns(*self.native), [])


class TestClaudeTrust(TrustCase):
    def trust_check(self, repo, trusted):
        self.w.write_team_env(extra=[f"REPO={repo}"], repo=False)
        self.w.claude_config({"projects": {trusted: {"hasTrustDialogAccepted": True}}})
        done = self.w.run(CLAUDE_DRIVER / "preflight.py", self.w.team, ship=None, cwd=self.w.root)
        return done.code, [line for line in done.out.splitlines() if line.startswith("FAIL")]

    def test_a_trusted_folder_covers_the_repo_in_either_slash_style_and_drive_case(self):
        for repo, trusted in self.covering:
            with self.subTest(repo=repo, trusted=trusted):
                self.assertEqual(self.trust_check(repo, trusted), (OK, []))

    def test_a_sibling_with_a_longer_name_does_not_cover_the_repo(self):
        repo, trusted = self.other
        code, failures = self.trust_check(repo, trusted)
        self.assertNotEqual(code, OK)
        (line,) = failures
        self.assertIn(repo, line)

    def test_a_path_in_the_platforms_own_form_is_covered(self):
        self.assertEqual(self.trust_check(*self.native), (OK, []))


class TestUnreachableShare(unittest.TestCase):
    # Python 3.9 on Windows raises here instead of returning the path, so the error is injected
    def test_a_path_that_cannot_be_resolved_is_still_returned(self):
        with mock.patch("sys.platform", "win32"), mock.patch("os.path.realpath", side_effect=OSError):
            self.assertEqual(slashed(real("//server/share/repo")), "//server/share/repo")


class TestCliLookup(WorldCase):
    # only Windows looks in the current folder first, so this can only fail there
    def test_a_cli_in_the_current_folder_does_not_replace_the_one_on_path(self):
        planted = self.w.root / "planted"
        planted.mkdir()
        write_fake(planted, "claude", "raise SystemExit(1)\n")
        done = self.w.run(CLAUDE_DRIVER / "stop.py", self.w.team, "session", cwd=planted)
        self.assertEqual(done.code, OK, done.text)
        self.assertEqual([call["argv"] for call in self.w.calls("claude")], [["stop", "session"]])


class TestHarnessOpOnWindows(WorldCase):
    def test_an_op_hopped_to_the_harness_driver_keeps_its_exit_code_and_output(self):
        driver = with_stub_harness(self.w)
        (driver.parent / "stubh" / "has-skill.py").write_text('print("stub ran")\nraise SystemExit(42)\n')
        self.w.write_team_env(harness="stubh")
        self.w.fake_platform("win32")
        done = self.w.run(driver / "has-skill.py", self.w.team, "x")
        self.assertEqual((done.code, done.out.strip(), done.err), (42, "stub ran", ""), done.text)


if __name__ == "__main__":
    unittest.main()
