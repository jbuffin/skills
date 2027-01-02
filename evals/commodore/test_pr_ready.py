"""Tests for pr-ready.py: it prints the command that marks a unit's PR ready and never writes."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stack_world import LABEL, FakeGitHub, pr_url, stacked, write_item, write_run

from evals.helpers import run_script, write_fake

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "pr-ready.py"

URL = "https://github.com/example/fixture/pull/7"
UNIT = "u1"
BRANCH = "u1-branch"
BASE = "main"
LOWER = "u0-branch"
READY = f"run: gh pr ready {URL}"

STUB_GH = """\
import os
import sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(args) + "\\n")
if args[:2] == ["pr", "view"]:
    if os.environ.get("GH_FAIL"):
        sys.exit("gh: boom")
    sys.stdout.write(Path(os.environ["GH_JSON"]).read_text(encoding="utf-8"))
"""
# A PATH directory that holds the shell a fake needs and no jq.
BARE_DIR = os.path.join(os.environ["SYSTEMROOT"], "System32") if sys.platform == "win32" else "/bin"


class Result:
    def __init__(self, proc, calls):
        self.code = proc.returncode
        self.out = proc.stdout.splitlines()
        self.err = proc.stderr
        self.calls = calls


class PrReadyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "gh", STUB_GH)
        self.log = self.tmp / "gh.log"
        self.log.write_text("")

    def go(  # noqa: PLR0913
        self,
        *,
        on=False,
        auto_merge=None,
        unit=UNIT,
        draft=True,
        state="OPEN",
        view_fails=False,
        pr_cell=URL,
        pr_base=BASE,
        body="",
        path=None,
        cwd=None,
    ):
        """Run the script on the fixture run; `on` sets ADMIRAL_AUTOPILOT=1 and state.md's `autopilot: on`."""
        self.log.write_text("")
        run = self.tmp / "run"
        run.mkdir(exist_ok=True)
        mode = "mission: build\nmode: single\n" + ("autopilot: on\n" if on else "")
        (run / "state.md").write_text(
            "# Run state (read this first on every start)\n\n"
            f"## Mode, phase, current unit\n\n{mode}current unit: {UNIT}\n\n"
            "## Units (head is a snapshot; git is the source of truth)\n\n"
            "| unit | branch | worktree | base | head (as of) | PR | reviewed SHA | status | notes |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
            f"| u0 | {LOWER} | /wt0 | {BASE} |  |  |  | closed |  |\n"
            f"| {UNIT} | {BRANCH} | /wt | {BASE} |  | {pr_cell} |  | building |  |\n\n"
            "## Acceptance trace (criterion from the source of truth)\n\n"
            "| criterion | unit | test or scenario | status | evidence |\n| --- | --- | --- | --- | --- |\n\n"
            "## Ground rules (from the engineer)\n"
        )
        pr = self.tmp / "pr.json"
        pr.write_text(json.dumps({"isDraft": draft, "state": state, "baseRefName": pr_base, "body": body}))
        env = {k: v for k, v in os.environ.items() if not k.startswith("ADMIRAL_")}
        env["PATH"] = path or f"{self.bin}{os.pathsep}{env['PATH']}"
        env["GH_LOG"] = str(self.log)
        env["GH_JSON"] = str(pr)
        env["GH_FAIL"] = "1" if view_fails else ""
        if on:
            env["ADMIRAL_AUTOPILOT"] = "1"
        if auto_merge is not None:
            env["ADMIRAL_AUTO_MERGE"] = auto_merge
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(run), unit],
            env=env,
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        calls = self.log.read_text(encoding="utf-8").splitlines()
        # The script reads the PR and writes nothing, whatever the outcome.
        self.assertEqual([c for c in calls if not c.startswith("pr view ")], [])
        self.assertLessEqual(len(calls), 1)
        return Result(proc, calls)


class MarkReady(PrReadyCase):
    def test_draft_prints_ready_command_only(self):
        r = self.go()
        self.assertEqual((r.code, r.out), (0, [READY]))
        self.assertEqual(len(r.calls), 1)
        self.assertTrue(r.calls[0].startswith(f"pr view {URL} --json "))

    def test_already_ready_prints_ready_url(self):
        r = self.go(draft=False)
        self.assertEqual((r.code, r.out), (0, [f"ready: {URL}"]))

    def test_autopilot_and_auto_merge_print_no_merge_command(self):
        r = self.go(on=True, auto_merge="squash")
        self.assertEqual((r.code, r.out), (0, [READY]))

    def test_needs_no_jq(self):
        called = str(self.tmp / "jq.log")
        write_fake(self.bin, "jq", f"import sys\nopen({called!r}, 'a').close()\nsys.exit(127)\n")
        r = self.go(path=f"{self.bin}{os.pathsep}{BARE_DIR}")
        self.assertEqual((r.code, r.out), (0, [READY]))
        self.assertFalse((self.tmp / "jq.log").exists())


class StackedMergeSteps(PrReadyCase):
    def test_pr_on_another_units_branch_needs_merge_steps(self):
        r = self.go(pr_base=LOWER, body="Adds the thing.\n\nPart of #4")
        reason = f"based on '{LOWER}', another unit's branch, and its body has no '## How to merge'"
        self.assertEqual((r.code, r.out), (1, [f"not ready: {URL}: {reason}"]))

    def test_pr_on_another_units_branch_with_merge_steps_is_ready(self):
        r = self.go(pr_base=LOWER, body="## How to merge\n\n1. Merge #6 first.\n")
        self.assertEqual((r.code, r.out), (0, [READY]))

    def test_a_mention_inside_a_line_is_not_the_section(self):
        r = self.go(pr_base=LOWER, body="See ## How to merge below")
        self.assertEqual(r.code, 1)

    def test_pr_on_the_trunk_needs_no_merge_steps(self):
        r = self.go(pr_base=BASE, body="Adds the thing.")
        self.assertEqual((r.code, r.out), (0, [READY]))


class NotReady(PrReadyCase):
    def test_pr_not_open_exits_1(self):
        r = self.go(state="CLOSED")
        self.assertEqual((r.code, r.out), (1, [f"not ready: {URL}: PR is CLOSED, not OPEN"]))

    def test_gh_pr_view_failure_exits_1(self):
        r = self.go(view_fails=True)
        self.assertEqual((r.code, r.out), (1, [f"not ready: {URL}: gh pr view failed"]))


class NoGhOnPath(PrReadyCase):
    def test_a_gh_in_the_current_folder_does_not_stand_in(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        done = self.go(path=f".{os.pathsep}{empty}", cwd=self.bin)
        self.assertEqual(done.calls, [])
        self.assertEqual((done.code, done.out), (1, [f"not ready: {URL}: gh pr view failed"]))


class StackRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.github = FakeGitHub(self.root)

    def ready(self, lower, upper, **env):
        """Run the script for the upper unit of a two-unit stack run."""
        run = self.root / "run"
        units = [("u1", "b1", pr_url(1)), ("u2", "b2", pr_url(2))]
        values = {"MODE": "stack", "BASE_BRANCH": "main", **env}
        write_run(run, units, stack_txt=("u1", "u2"), env={k: v for k, v in values.items() if v is not None})
        self.github.serve({pr_url(1): lower, pr_url(2): upper})
        environ = {
            k: v for k, v in os.environ.items() if not k.startswith("ADMIRAL_") and k not in ("MODE", "STACK_FALLBACK")
        }
        environ["PATH"] = f"{self.github.bin}{os.pathsep}{environ['PATH']}"
        environ["FAKE_GH_HOME"] = str(self.github.home)
        done = run_script(SCRIPT, str(run), "u2", env=environ, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual([c for c in self.github.calls() if c["kind"] in ("other", "rejected")], [], done.stderr)
        return done

    def test_a_shared_base_is_not_ready(self):
        done = self.ready(stacked("b1", "main"), stacked("b2", "main", draft=True))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"not ready: {pr_url(2)}: "), lines)

    def test_the_refusal_says_why_the_fallback_is_not_approved(self):
        item = write_item(self.root / "inbox", "run-q1")
        done = self.ready(stacked("b1", "main"), stacked("b2", "main", draft=True), STACK_FALLBACK=str(item))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(item.stem, lines[0])

    def test_githubs_branch_names_cannot_write_to_the_terminal(self):
        done = self.ready(stacked("b1\x1b[31m\x07", "main", 1), stacked("b2", "b1", 2, draft=True))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        # split on the newline alone, so a stray control character stays in the line
        self.assertEqual([c for c in done.stdout.replace("\n", "") if not c.isprintable()], [])

    def test_a_correct_stack_is_ready(self):
        upper = stacked("b2", "b1", 2, draft=True, body="## How to merge\n\n1. Merge the stack.\n")
        done = self.ready(stacked("b1", "main", 1), upper)
        self.assertEqual((done.returncode, done.stdout.splitlines()), (0, [f"run: gh pr ready {pr_url(2)}"]))

    def test_an_approved_fallback_is_ready_and_says_it_is_one(self):
        item = write_item(self.root / "inbox", "run-q1", answer={"choice": LABEL})
        done = self.ready(stacked("b1", "main"), stacked("b2", "main", draft=True), STACK_FALLBACK=str(item))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 2, lines)
        said, command = lines
        self.assertTrue(said.startswith("stack fallback:"), said)
        self.assertEqual(command, f"run: gh pr ready {pr_url(2)}")

    def test_what_the_stack_check_refuses_is_refused(self):
        done = self.ready(stacked("b1", "main", 1), stacked("b2", "b1", 2), BASE_BRANCH=None)
        self.assertEqual((done.returncode, done.stdout), (5, ""), done.stderr)
        self.assertNotEqual(done.stderr, "")


class Preconditions(PrReadyCase):
    def assertRefused(self, r, reason):
        self.assertEqual((r.code, r.out), (5, []))
        self.assertIn(reason, r.err)
        self.assertEqual(r.calls, [])

    def test_bad_unit_name(self):
        self.assertRefused(self.go(unit="u 1;x"), "invalid unit name")

    def test_no_units_row(self):
        self.assertRefused(self.go(unit="u9"), "no row for unit 'u9'")

    def test_bare_pr_number(self):
        self.assertRefused(self.go(pr_cell="7"), "no full PR URL")

    def test_missing_state_md_exits_5_with_stderr(self):
        run = self.tmp / "empty"
        run.mkdir()
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(run), UNIT],
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual((proc.returncode, proc.stdout), (5, ""))
        self.assertNotEqual(proc.stderr, "")


if __name__ == "__main__":
    unittest.main()
