"""team-preflight.py's crew, worktrees and gh-stack checks, and the team.env team-init.py writes."""

import sys
import unittest
from typing import ClassVar

from crew_world import PreflightCase, WorldCase, env_values, parse_table

from evals.helpers import write_fake


class TestPreflightPassThrough(PreflightCase):
    def setUp(self):
        super().setUp()
        self.team_env(advisor="none")
        self.user_crew = self.home / ".config" / "commodore" / "crew"

    def put(self, directory, name, role, skills=()):
        directory.mkdir(parents=True, exist_ok=True)
        listed = f"skills: [{', '.join(skills)}]\n" if skills else ""
        (directory / f"{name}.md").write_text(
            f"---\nname: {name}\nrole: {role}\npick-me-when: Pick {name}.\n{listed}---\n\nBody.\n"
        )

    def test_cast_warnings_appear_in_the_preflight_output(self):
        self.put(self.user_crew, "reviewer", "reviewer", skills=["zzz-not-installed"])
        done = self.run_preflight(probe=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        warns = self.lines(done, "WARN  ")
        self.assertTrue([ln for ln in warns if "reviewer" in ln and "/zzz-not-installed" in ln], done.stdout)
        self.assertTrue([ln for ln in warns if ln.startswith("WARN  security-reviewer")], done.stdout)

    def test_a_cast_error_fails_the_preflight(self):
        self.user_crew.mkdir(parents=True)
        (self.user_crew / "broken.md").write_text("---\nrole: reviewer\npick-me-when: x\n---\n")
        done = self.run_preflight(probe=False)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertTrue([ln for ln in done.stdout.splitlines() if ln.startswith("FAIL")], done.stdout)
        self.assertIn("broken.md", done.stdout)

    def test_a_bad_call_to_cast_reports_the_reason_not_the_usage_text(self):
        self.team_env(advisor="none", harness="Not A Harness")
        done = self.run_preflight(probe=False)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        fails = [ln for ln in done.stdout.splitlines() if ln.startswith("FAIL") and "crew" in ln]
        self.assertEqual(len(fails), 1, done.stdout)
        self.assertIn("HARNESS", fails[0])
        self.assertNotIn("--admiral", done.stdout)

    def test_two_run_layer_members_for_one_role_fail_the_preflight(self):
        run_crew = self.team / "crew"
        self.put(run_crew, "pin-a", "reviewer")
        self.put(run_crew, "pin-b", "reviewer")
        done = self.run_preflight(probe=False)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("pin-a, pin-b", done.stdout)


class TestPreflightWorktreesDir(PreflightCase):
    def test_a_worktrees_dir_inside_the_repo_is_checked_against_gitignore(self):
        worktrees = self.repo / ".claude" / "work trees"
        ignore = self.repo / ".gitignore"
        # the two forms differ only on Windows, where Git Bash writes forward slashes
        for form in (str(worktrees), worktrees.as_posix()):
            with self.subTest(form=form):
                ignore.unlink(missing_ok=True)
                self.team_env(f"WORKTREES_DIR={form}", advisor="none")
                done = self.run_preflight(probe=False)
                warned = [ln for ln in self.lines(done, "WARN  ") if "not git-ignored" in ln]
                self.assertEqual(len(warned), 1, done.stdout + done.stderr)
                ignore.write_text(".claude/\n")
                done = self.run_preflight(probe=False)
                self.assertIn("worktrees dir is git-ignored", done.stdout, done.stderr)
                self.assertNotIn("not git-ignored", done.stdout)


class TestPreflightGhStack(PreflightCase):
    def test_stack_mode_reads_the_version_from_gh_on_path(self):
        write_fake(self.bin, "gh", "print('gh stack\\tgithub/gh-stack\\tv9.8.7')\n")
        self.team_env("MODE=stack", advisor="none")
        done = self.run_preflight(probe=False)
        self.assertIn("gh-stack 9.8.7", done.stdout, done.stderr)


class TestTeamInitAdmiralVars(WorldCase):
    def setUp(self):
        super().setUp()
        self.teams = self.w.root / "teams"
        self.init_py = self.w.scripts / "team-init.py"
        self.fleet = self.w.root / "fleet dir"
        self.run_crew = self.w.root / "run crew"
        self.w.layer_dirs.update({"fleet": self.fleet, "admiral-run": self.run_crew})  # where write_member puts them

    def init(self, name="ship-run", **extra):
        env = self.w.env(
            AGENT_TEAMS_DIR=str(self.teams), HARNESS="claude", CMUX_BUNDLED_CLI_PATH="/nonexistent", **extra
        )
        done = self.w.sh([sys.executable, self.init_py, name, self.w.repo], env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done, self.teams / name / "team.env"

    def ship_env(self, **extra):
        return {
            "ADMIRAL_SHIP": "ship-1",
            "ADMIRAL_CREW_DIR": str(self.fleet),
            "ADMIRAL_RUN_CREW": str(self.run_crew),
            **extra,
        }

    def test_team_env_holds_the_ship_values(self):
        _, team_env = self.init(**self.ship_env())
        self.assertEqual(
            env_values(team_env, "ADMIRAL_SHIP", "ADMIRAL_CREW_DIR", "ADMIRAL_RUN_CREW", "HARNESS"),
            ["ship-1", str(self.fleet), str(self.run_crew), "claude"],
        )

    def test_outside_a_ship_none_of_them_is_written(self):
        for ship in (None, ""):
            with self.subTest(ship=ship):
                extra = {"ADMIRAL_CREW_DIR": str(self.fleet), "ADMIRAL_RUN_CREW": str(self.run_crew)}
                if ship is not None:
                    extra["ADMIRAL_SHIP"] = ship
                _, team_env = self.init(name=f"plain-{ship!r}".replace("'", ""), **extra)
                self.assertNotIn("ADMIRAL_", team_env.read_text(encoding="utf-8"))

    def test_a_value_with_a_quote_or_newline_is_not_written_and_the_script_names_the_variable(self):
        done, team_env = self.init(**self.ship_env(ADMIRAL_CREW_DIR="/it's/fleet", ADMIRAL_RUN_CREW="/run\ncrew"))
        text = team_env.read_text(encoding="utf-8")
        self.assertNotIn("ADMIRAL_CREW_DIR", text)
        self.assertNotIn("ADMIRAL_RUN_CREW", text)
        self.assertIn("ADMIRAL_CREW_DIR", done.stdout + done.stderr)
        self.assertIn("ADMIRAL_RUN_CREW", done.stdout + done.stderr)
        self.assertIn("ADMIRAL_SHIP='ship-1'", text.splitlines())

    def test_a_rerun_keeps_the_existing_team_env(self):
        _, team_env = self.init(**self.ship_env())
        first = team_env.read_text(encoding="utf-8")
        self.init(**self.ship_env(ADMIRAL_CREW_DIR="/somewhere/else"))
        self.assertEqual(team_env.read_text(encoding="utf-8"), first)

    def test_a_resumed_run_casts_from_the_same_layers_without_the_environment(self):
        _, team_env = self.init(**self.ship_env())
        self.w.write_member("fleet", "fleet-rev", "reviewer")
        self.w.write_member("admiral-run", "pinned-scribe", "scribe")
        done = self.w.cast(run=team_env.parent, env=self.w.env())  # no ADMIRAL_* in the environment now
        self.assertEqual(done.returncode, 0, done.stderr)
        _, _, rows, _ = parse_table(done.stdout)
        self.assertEqual((rows["reviewer"][1], rows["reviewer"][7]), ("fleet-rev", "fleet"))
        self.assertEqual((rows["scribe"][1], rows["scribe"][7]), ("pinned-scribe", "run (pinned)"))


class TestTeamInitRequiredTools(WorldCase):
    TOOL: ClassVar[dict] = {
        "keychain": "security",
        "secret-service": "secret-tool",
        "keyctl": "keyctl",
        "systemd-creds": "systemd-creds",
        "op": "op",
        "pass": "pass",
        "bw": "bw",
    }

    def init(self, backend):
        teams = self.w.root / "teams"
        env = self.w.env(
            AGENT_TEAMS_DIR=str(teams),
            HARNESS="claude",
            CMUX_BUNDLED_CLI_PATH="/nonexistent",
            AGENT_SECRET_BACKEND=backend,
        )
        done = self.w.sh([sys.executable, self.w.scripts / "team-init.py", f"tools-{backend}", self.w.repo], env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return teams / f"tools-{backend}" / "team.env"

    def test_team_env_requires_git_gh_python_and_the_backends_tool_but_not_jq_or_curl(self):
        python = "python" if sys.platform == "win32" else "python3"
        for backend, tool in self.TOOL.items():
            with self.subTest(backend=backend):
                (tools,) = env_values(self.init(backend), "REQUIRED_TOOLS")
                required = set(tools.split())
                self.assertFalse(required & {"jq", "curl"}, tools)
                self.assertLessEqual({"git", "gh", python, tool}, required)
                self.assertEqual(required & set(self.TOOL.values()), {tool}, tools)

    @unittest.skipUnless(sys.platform == "win32", "Windows' own secret store needs no tool")
    def test_windows_requires_only_git_gh_and_python(self):
        done = self.w.sh(
            [sys.executable, self.w.scripts / "team-init.py", "tools-windows", self.w.repo],
            env=self.w.env(AGENT_TEAMS_DIR=str(self.w.root / "teams"), HARNESS="claude"),
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        (tools,) = env_values(self.w.root / "teams" / "tools-windows" / "team.env", "REQUIRED_TOOLS")
        self.assertEqual(sorted(tools.split()), ["gh", "git", "python"])

    def test_team_init_leaves_recording_the_backend_to_preflight(self):
        self.assertEqual(env_values(self.init("keyctl"), "SECRET_BACKEND"), [""])


if __name__ == "__main__":
    unittest.main()
