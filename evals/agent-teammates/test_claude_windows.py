"""A Claude lead on Windows: the Claude Code version floor, no viewer panes, and the bounded watchdog."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, FAKE_CLAUDE, SCRIPTS, WorldCase

from evals.helpers import write_fake

LAUNCH = SCRIPTS / "launch-teammate.py"
WATCH = SCRIPTS / "watch-teammates.py"
PREFLIGHT = CLAUDE_DRIVER / "preflight.py"
FLOOR = "2.1.257"
TMUX = "/tmp/tmux-1/default,1,0"
# answers --version from ctl/ ahead of the world's fixed reply, and behaves the same otherwise
VERSION_BRANCH = """args = sys.argv[1:]
if args == ["--version"]:
    ctl_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ctl")
    print(open(os.path.join(ctl_dir, "claude-version")).read())
    sys.exit(int(open(os.path.join(ctl_dir, "claude-version.rc")).read()))
"""


def lines(output, kind):
    return [line for line in output.splitlines() if line.startswith(kind)]


class PreflightCase(WorldCase):
    def setUp(self):
        super().setUp()
        source = FAKE_CLAUDE.format(python=sys.executable).replace("args = sys.argv[1:]\n", VERSION_BRANCH, 1)
        write_fake(self.w.bin, "claude", source)
        self.w.trust_checkout()
        self.version(f"{FLOOR} (Claude Code)")

    def version(self, printed, rc=0):
        self.w.ctl_write("claude-version", printed)
        self.w.ctl_write("claude-version.rc", str(rc))

    def preflight(self):
        return self.w.run(PREFLIGHT, self.w.team, ship=None)

    def assert_one_fail(self, done, naming):
        self.assertEqual(done.code, 1, done.text)
        found = lines(done.out, "FAIL")
        self.assertEqual(len(found), 1, done.text)
        self.assertIn(naming, found[0])


class TestVersionFloor(PreflightCase):
    def test_a_version_below_the_floor_fails_on_windows(self):
        self.w.fake_platform("win32")
        # 2.1.99 sorts above 2.1.257 as text
        for version in ("2.1.256", "2.1.99"):
            with self.subTest(version=version):
                self.version(f"{version} (Claude Code)")
                self.assert_one_fail(self.preflight(), FLOOR)

    def test_a_version_in_a_warning_is_not_the_version_on_windows(self):
        self.w.fake_platform("win32")
        self.version("Update available: 2.1.300\n2.1.200 (Claude Code)")
        self.assert_one_fail(self.preflight(), FLOOR)

    def test_the_floor_or_later_passes_on_windows(self):
        self.w.fake_platform("win32")
        for version in (FLOOR, "2.1.336", "2.2.0"):
            with self.subTest(version=version):
                self.version(f"{version} (Claude Code)")
                done = self.preflight()
                self.assertEqual(done.code, 0, done.text)
                self.assertTrue([ln for ln in lines(done.out, "OK") if version in ln], done.text)

    def test_a_version_that_cannot_be_read_fails_on_windows(self):
        self.w.fake_platform("win32")
        # the last is past what int() takes
        for printed, rc in (("Claude Code, build unknown", 0), ("", 1), ("9" * 5000 + ".1.1 (Claude Code)", 0)):
            with self.subTest(printed=printed, rc=rc):
                self.version(printed, rc)
                self.assert_one_fail(self.preflight(), FLOOR)

    def test_a_version_below_the_floor_passes_inside_a_ship(self):
        self.w.fake_platform("win32")
        self.version("2.1.256 (Claude Code)")
        done = self.w.run(PREFLIGHT, self.w.team, TEAMMATE_HARNESS="claude")
        self.assertEqual((done.code, lines(done.out, "FAIL")), (0, []), done.text)
        self.assertNotIn("2.1.256", done.out)
        self.assertNotIn(FLOOR, done.out)

    def test_a_version_that_cannot_be_read_passes_inside_a_ship(self):
        self.w.fake_platform("win32")
        self.version("Claude Code, build unknown")
        done = self.w.run(PREFLIGHT, self.w.team, TEAMMATE_HARNESS="claude")
        self.assertEqual((done.code, lines(done.out, "FAIL")), (0, []), done.text)
        self.assertNotIn(FLOOR, done.out)

    @unittest.skipIf(sys.platform == "win32", "the native platform there is the gated one")
    def test_only_windows_has_the_floor(self):
        self.version("2.1.256 (Claude Code)")
        done = self.preflight()
        self.assertEqual(done.code, 0, done.text)
        self.assertNotIn("2.1.256", done.out)
        self.assertNotIn(FLOOR, done.out)
        self.w.fake_platform("win32")
        self.assert_one_fail(self.preflight(), FLOOR)


class TestViewerPreflight(PreflightCase):
    def test_windows_fails_on_cmux_and_tmux_but_not_none(self):
        self.w.fake_platform("win32")
        self.w.write_team_env(extra=["VIEWER=none"])
        done = self.preflight()
        self.assertEqual((done.code, lines(done.out, "FAIL")), (0, []), done.text)
        for viewer in ("tmux", "cmux"):
            with self.subTest(viewer=viewer):
                self.w.write_team_env(extra=[f"VIEWER={viewer}"])
                self.assert_one_fail(self.preflight(), "VIEWER")

    def test_windows_allows_a_viewer_setting_inside_a_ship(self):
        self.w.fake_platform("win32")
        self.w.write_team_env(extra=["VIEWER=tmux"])
        done = self.w.run(PREFLIGHT, self.w.team, TEAMMATE_HARNESS="claude")
        self.assertEqual((done.code, lines(done.out, "FAIL")), (0, []), done.text)

    @unittest.skipIf(sys.platform == "win32", "the native platform there is the gated one")
    def test_only_windows_refuses_a_viewer(self):
        self.w.write_team_env(extra=["VIEWER=tmux"])
        done = self.preflight()
        self.assertEqual((done.code, lines(done.out, "FAIL")), (0, []), done.text)
        self.w.fake_platform("win32")
        self.assert_one_fail(self.preflight(), "VIEWER")


class TestViewerLaunch(WorldCase):
    def test_a_windows_launch_inside_tmux_runs_no_tmux(self):
        self.w.write_team_env(extra=["VIEWER=tmux"])
        self.w.fake_platform("win32")
        self.w.prompt("rev")
        done = self.w.run(LAUNCH, "--role", "reviewer", self.w.team, "rev", self.w.work, ship=None, TMUX=TMUX)
        self.assertEqual(done.code, 0, done.text)
        self.assertEqual((self.w.calls("tmux"), self.w.registry()[-1][3]), ([], "-"))


class TestBoundedWatch(WorldCase):
    """`--until-event`, the watchdog a lead without Monitor runs; a one-poll bound never waits."""

    def watch(self):
        done = self.w.run(WATCH, "--until-event", 1, self.w.team, ship=None, cwd=self.w.root)
        self.assertEqual(done.code, 0, done.text)
        return done.out.splitlines()

    def live(self):
        listing = json.dumps([{"id": "alpha", "name": "alpha", "state": "working", "status": "busy"}])
        self.w.ctl_write("claude-agents.json", listing)
        self.w.ctl_write("claude-agents-all.json", listing)

    def test_a_done_marker_is_reported(self):
        self.w.register("alpha")
        self.live()
        (self.w.team / "reports" / "alpha.done").touch()
        self.assertEqual(self.watch(), ["DONE alpha"])

    def test_no_event_ends_in_a_timeout_line(self):
        self.assertEqual(self.watch(), ["WATCH timeout 1"])

    def test_a_rerun_in_a_folder_with_a_space_reports_a_marker_once(self):
        self.w.team = self.w.team.rename(self.w.root / "team dir")
        self.w.register("alpha")
        self.live()
        (self.w.team / "reports" / "alpha.done").touch()
        self.assertEqual(self.watch(), ["DONE alpha"])
        self.assertEqual(self.watch(), ["WATCH timeout 1"])


if __name__ == "__main__":
    unittest.main()
