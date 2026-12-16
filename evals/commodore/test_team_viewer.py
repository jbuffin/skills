"""The teammate viewer by platform: team-preflight.py's viewer line and the VIEWER settings team-init.py writes."""

import json
import re
import sys
import unittest

from crew_world import PreflightCase, WorldCase, env_values, fake_platform, fake_tool

from evals.helpers import skip_on_windows

skip_on_windows("commodore isn't ported to Windows yet: #300")


class TestPreflightViewer(PreflightCase):
    def viewer_run(self, platform, *lines, **env):
        self.team_env(*lines, advisor="none")
        return self.run_preflight(probe=False, **fake_platform(self.root, platform), **env)

    def about_viewer(self, done, prefix):
        return [ln for ln in self.lines(done, prefix) if re.search(r"cmux|\bviewer\b", ln, re.IGNORECASE)]

    def test_cmux_on_linux_warns_to_use_tmux_or_none_and_runs_no_cmux(self):
        for case, configured in (("cmux settings present", True), ("no CMUX settings", False)):
            with self.subTest(case):
                cmux, calls = fake_tool(self.root / f"cmux-{configured}" / "cmux")
                lines = (f"CMUX={cmux}", "CMUX_WORKSPACE=workspace:1") if configured else ()
                done = self.viewer_run("linux", "VIEWER=cmux", *lines)
                self.assertEqual(calls(), [], done.stdout)
                warns = self.about_viewer(done, "WARN")
                self.assertEqual(len(warns), 1, done.stdout)
                self.assertRegex(warns[0], r"\btmux\b")
                self.assertRegex(warns[0], r"\bnone\b")
                self.assertEqual(self.about_viewer(done, "FAIL"), [], done.stdout)

    def test_cmux_on_macos_still_looks_up_the_workspace(self):
        cmux, calls = fake_tool(self.bin / "cmux")
        done = self.viewer_run("darwin", "VIEWER=cmux", f"CMUX={cmux}", "CMUX_WORKSPACE=workspace:1")
        self.assertEqual(calls(), ["list-panes --workspace workspace:1"], done.stdout)
        self.assertEqual(self.about_viewer(done, "WARN"), [], done.stdout)

    def test_tmux_outside_tmux_warns_and_runs_no_tmux(self):
        _, calls = fake_tool(self.bin / "tmux")
        done = self.viewer_run("linux", "VIEWER=tmux")
        self.assertEqual(calls(), [], done.stdout)
        self.assertEqual(len(self.about_viewer(done, "WARN")), 1, done.stdout)
        self.assertEqual(self.about_viewer(done, "FAIL"), [], done.stdout)

    def test_tmux_inside_tmux_does_not_warn(self):
        done = self.viewer_run("linux", "VIEWER=tmux", TMUX="/tmp/tmux-1/default,1,0")
        self.assertEqual(self.about_viewer(done, "WARN"), [], done.stdout)
        self.assertEqual(len(self.about_viewer(done, "OK")), 1, done.stdout)


class TestTeamInitViewer(WorldCase):
    IDENTIFY = json.dumps({"caller": {"workspace_ref": "workspace:3", "surface_ref": "surface:7"}})

    def init(self, platform, **env):
        """team.env's lines from a Claude run on `platform`, with a fake cmux as the one the session bundles."""
        self.cmux, self.cmux_calls = fake_tool(self.w.root / "fake-bin" / "cmux", self.IDENTIFY)
        teams = self.w.root / "teams"
        env = self.w.env(
            AGENT_TEAMS_DIR=str(teams),
            HARNESS="claude",
            CMUX_BUNDLED_CLI_PATH=str(self.cmux),
            **fake_platform(self.w.root, platform),
            **env,
        )
        done = self.w.sh([sys.executable, self.w.scripts / "team-init.py", "viewer", self.w.repo], env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.team_env_path = teams / "viewer" / "team.env"
        return self.team_env_path.read_text().splitlines()

    def test_linux_writes_no_cmux_settings_runs_no_cmux_and_offers_none_or_tmux(self):
        lines = self.init("linux")
        self.assertEqual(self.cmux_calls(), [])
        self.assertEqual([ln for ln in lines if ln.startswith("CMUX")], [])
        self.assertNotIn("cmux.app", "\n".join(lines))
        offered = re.compile(r"VIEWER: none \| tmux(?!\s*\|)")
        self.assertTrue([ln for ln in lines if ln.startswith("#") and offered.search(ln)], lines)

    def test_macos_writes_the_cmux_settings_from_cmux_identify(self):
        lines = self.init("darwin")
        self.assertEqual(self.cmux_calls(), ["identify"])
        self.assertEqual(
            [ln for ln in lines if ln.startswith("CMUX")],
            [f"CMUX={self.cmux}", "CMUX_WORKSPACE=workspace:3", "CMUX_SURFACE=surface:7"],
        )

    def test_the_viewer_stays_none_inside_tmux(self):
        self.init("linux", TMUX="/tmp/tmux-1/default,1,0")
        self.assertEqual(env_values(self.team_env_path, "VIEWER"), ["none"])


if __name__ == "__main__":
    unittest.main()
