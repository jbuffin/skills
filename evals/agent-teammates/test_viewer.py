"""The Claude driver's viewer pane by VIEWER, platform and whether the lead is inside tmux."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import SCRIPTS, WorldCase

from evals.helpers import skip_on_windows

LAUNCH = SCRIPTS / "launch-teammate.py"
TMUX = "/tmp/tmux-1/default,1,0"


class TestViewerPane(WorldCase):
    def launch(self, platform, *lines, **env):
        """The viewer ref registered for a teammate launched on `platform`."""
        self.w.write_team_env(extra=lines)
        self.w.fake_platform(platform)
        self.w.prompt("rev")
        done = self.w.run(LAUNCH, "--role", "reviewer", self.w.team, "rev", self.w.work, ship=None, **env)
        self.assertEqual(done.code, 0, done.text)
        return self.w.registry()[-1][3]

    def cmux_launch(self, platform):
        # TMUX is set too: cmux must not fall back to a tmux pane
        return self.launch(
            platform,
            "VIEWER=cmux",
            "CMUX_WORKSPACE=workspace:1",
            CMUX_BUNDLED_CLI_PATH=str(self.w.bin / "cmux"),
            TMUX=TMUX,
        )

    def test_cmux_on_linux_opens_no_pane_and_runs_no_cmux(self):
        ref = self.cmux_launch("linux")
        self.assertEqual((self.w.calls("cmux"), self.w.calls("tmux"), ref), ([], [], "-"))

    def test_cmux_on_macos_still_splits_a_cmux_pane(self):
        skip_on_windows("the fake tmux and cmux are sh scripts, and a Windows lead has no tmux or cmux pane")
        ref = self.cmux_launch("darwin")
        self.assertEqual([c["argv"][0] for c in self.w.calls("cmux")], ["new-split"])
        self.assertEqual(ref, "surface:9")

    def test_tmux_outside_tmux_runs_no_tmux(self):
        ref = self.launch("linux", "VIEWER=tmux")
        self.assertEqual((self.w.calls("tmux"), ref), ([], "-"))

    def test_tmux_inside_tmux_splits_the_window(self):
        skip_on_windows("the fake tmux and cmux are sh scripts, and a Windows lead has no tmux or cmux pane")
        ref = self.launch("linux", "VIEWER=tmux", TMUX=TMUX)
        self.assertEqual([c["argv"][0] for c in self.w.calls("tmux")], ["split-window"])
        self.assertEqual(ref, "%9")


if __name__ == "__main__":
    unittest.main()
