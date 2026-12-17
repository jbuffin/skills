"""crew-access.py reports each open teammate's harness, and inside a ship its access, against a fake `admiral`."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from crew_world import BASE_PATH, SRC_SKILLS, host_env

from evals.helpers import run_script, write_fake

SCRIPT = SRC_SKILLS / "commodore" / "scripts" / "crew-access.py"
READING_ROLES = ["reviewer", "security-reviewer", "brief-checker", "triager", "fix-checker"]

# Prints the fixture and records its argv, one call per line, so a test can see whether and how it was called.
FAKE_ADMIRAL = """\
import json
import sys
from pathlib import Path

here = Path(__file__).resolve().parents[1]
with (here / "calls.log").open("a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
sys.stdout.write((here / "list.out").read_text(encoding="utf-8"))
sys.exit(int((here / "list.code").read_text(encoding="utf-8")))
"""


def boat(name, harness="claude", role=None, access="writer"):
    return {"name": name, "harness": harness, "role": role, "access": access}


class CrewAccessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "admiral", FAKE_ADMIRAL)
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        self.list_out([])

    def list_out(self, boats, code=0):
        self.listing(json.dumps(boats), code)

    def listing(self, text, code=0):
        (self.bin / "list.out").write_text(text, encoding="utf-8")
        (self.bin / "list.code").write_text(str(code), encoding="utf-8")

    def team(self, rows, env=None):
        """Write the registry, one row per entry, and team.env from `env` (a dict) when given."""
        (self.run_dir / "teammates.tsv").write_text("".join(r + "\n" for r in rows), encoding="utf-8")
        if env is not None:
            (self.run_dir / "team.env").write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")

    def calls(self):
        log = self.bin / "calls.log"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def only_call(self):
        calls = self.calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0]

    def run_access(self, *args, argv=None, **env):
        child = {
            "PATH": f"{self.bin}{os.pathsep}{BASE_PATH}",
            "HOME": str(self.root),
            **host_env(self.root),
            **env,
        }
        return run_script(
            SCRIPT,
            *(argv if argv is not None else [str(self.run_dir)]),
            env={k: v for k, v in child.items() if v is not None},
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )

    def in_ship(self, rows, boats, **kwargs):
        """Run inside ship `kelpie` with the registry `rows` and the crew list `boats`."""
        self.team(rows, env={"HARNESS": "claude"})
        self.list_out(boats)
        return self.run_access(ADMIRAL_SHIP="kelpie", **kwargs)

    @staticmethod
    def lines(done, prefix):
        return [line for line in done.stdout.splitlines() if line.startswith(prefix + " ")]

    def crew(self, done, name):
        """The one CREW line for `name`, as its words split on whitespace after the prefix."""
        found = [line.split() for line in self.lines(done, "CREW") if line.split()[1] == name]
        self.assertEqual(len(found), 1, done.stdout + done.stderr)
        return found[0]

    def fields(self, done, name):
        return dict(w.split("=", 1) for w in self.crew(done, name)[2:] if "=" in w)

    def test_the_crew_and_summary_lines_are_ascii_under_a_console_code_page(self):
        rows = ["c-ro id-1 100 viewer /w claude", "c-w id-2 100 viewer /w claude", "c-u id-3 100 viewer /w claude"]
        boats = [
            boat("c-ro", "claude", "reviewer", "readonly-tools"),
            boat("c-w", "claude", "implementer", "writer"),
            boat("c-u", "claude", "implementer", "unknown"),
        ]
        done = self.in_ship(rows, boats, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.lines(done, "CREW") and self.lines(done, "SUMMARY"), done.stdout)
        self.assertTrue(done.stdout.isascii(), done.stdout)

    def test_each_harness_reports_the_access_the_crew_list_gave(self):
        rows = [
            f"{n} id-{n} 100 viewer /w {h}"
            for n, h in [
                ("c-ro", "claude"),
                ("c-w", "claude"),
                ("x-ro", "codex"),
                ("x-w", "codex"),
                ("p-ro", "copilot"),
                ("p-w", "copilot"),
            ]
        ]
        boats = [
            boat("c-ro", "claude", "reviewer", "readonly-tools"),
            boat("c-w", "claude", "implementer", "writer"),
            boat("x-ro", "codex", "reviewer", "readonly-sandbox"),
            boat("x-w", "codex", "implementer", "writer"),
            boat("p-ro", "copilot", "reviewer", "readonly-tools"),
            boat("p-w", "copilot", "implementer", "writer"),
        ]
        done = self.in_ship(rows, boats)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for b in boats:
            got = self.fields(done, b["name"])
            self.assertEqual((got["harness"], got["access"], got["role"]), (b["harness"], b["access"], b["role"]))

    def test_a_crew_boat_of_a_different_harness_than_the_registry_wins(self):
        done = self.in_ship(["m id 100 v /w claude"], [boat("m", "codex", "implementer", "writer")])
        self.assertEqual(self.fields(done, "m")["harness"], "codex")

    def test_the_access_word_is_admirals(self):
        boats = [
            boat("a", role="reviewer", access="readonly-sandbox"),
            boat("b", role="reviewer", access="readonly-tools"),
            boat("c", role="implementer", access="writer"),
            boat("d", role="implementer", access="unknown"),
        ]
        done = self.in_ship([f"{b['name']} id 100 v /w claude" for b in boats], boats)
        expected = {
            "a": "Read-only",
            "b": "Read-only",
            "c": "Writes",
            "d": "Unknown",
        }
        for name, words in expected.items():
            self.assertIn(words, self.crew(done, name), done.stdout)

    def test_a_reading_role_that_can_write_is_flagged(self):
        for role in READING_ROLES:
            with self.subTest(role=role):
                done = self.in_ship(["t id 100 v /w claude"], [boat("t", role=role, access="writer")])
                self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
                flags = self.lines(done, "FLAG")
                self.assertEqual(len(flags), 1, done.stdout)
                self.assertEqual(flags[0].split()[1:4], ["t", f"role={role}", "access=writer"])
                self.assertIn(f"a {role} launched as a writer", self.lines(done, "CREW")[0])

    def test_flag_lines_follow_the_crew_lines(self):
        boats = [boat("r", role="reviewer"), boat("i", role="implementer")]
        done = self.in_ship(["r id 100 v /w claude", "i id 100 v /w claude"], boats)
        prefixes = [line.split()[0] for line in done.stdout.splitlines()]
        self.assertEqual(prefixes, ["CREW", "CREW", "FLAG", "SUMMARY"])

    def test_a_writer_implementer_is_not_flagged_and_the_run_exits_0(self):
        done = self.in_ship(["i id 100 v /w claude"], [boat("i", role="implementer", access="writer")])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.lines(done, "FLAG"), [])

    def test_access_comes_from_the_crew_list_never_the_name_or_the_role(self):
        boats = [
            boat("reviewer", role="implementer", access="writer"),
            boat("impl", role="reviewer", access="readonly-tools"),
        ]
        done = self.in_ship(["reviewer id 100 v /w claude", "impl id 100 v /w claude"], boats)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.lines(done, "FLAG"), [])
        self.assertEqual(self.fields(done, "reviewer")["access"], "writer")
        self.assertEqual(self.fields(done, "impl")["access"], "readonly-tools")

    def test_a_missing_null_or_unrecognized_access_is_unknown(self):
        no_access = {"name": "gone", "harness": "claude", "role": "reviewer"}
        boats = [
            no_access,
            boat("nul", role="reviewer", access=None),
            boat("odd", role="reviewer", access="admin"),
            boat("blank", role="reviewer", access=""),
            boat("proto", role="reviewer", access="constructor"),
        ]
        done = self.in_ship([f"{b['name']} id 100 v /w claude" for b in boats], boats)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for b in boats:
            self.assertEqual(self.fields(done, b["name"])["access"], "unknown", b["name"])

    def test_a_teammate_with_no_boat_is_unknown_with_no_role_and_the_registry_harness(self):
        done = self.in_ship(["lost id 100 v /w codex"], [boat("other", role="reviewer")])
        got = self.fields(done, "lost")
        self.assertEqual((got["harness"], got["access"], got["role"]), ("codex", "unknown", "-"))

    def test_a_null_role_prints_a_dash_and_a_missing_harness_takes_the_registry_one(self):
        listed = {"name": "m", "role": None, "access": "writer"}
        done = self.in_ship(["m id 100 v /w copilot"], [listed])
        got = self.fields(done, "m")
        self.assertEqual((got["role"], got["harness"]), ("-", "copilot"))
        self.assertEqual(
            self.fields(self.in_ship(["m id 100 v /w copilot"], [{**listed, "harness": None}]), "m")["harness"],
            "copilot",
        )

    def test_a_closed_teammate_is_not_reported(self):
        rows = ["a id 100 v /w claude", "b id 100 v /w claude", "a id closed v /w claude"]
        done = self.in_ship(rows, [boat("a", role="implementer"), boat("b", role="implementer")])
        self.assertEqual([c.split()[1] for c in self.lines(done, "CREW")], ["b"])

    def test_a_retasked_teammate_is_reported_once_and_in_first_seen_order(self):
        rows = ["a id 100 v /w claude", "b id 100 v /w claude", "a id 200 v /w claude"]
        done = self.in_ship(rows, [boat("a", role="implementer"), boat("b", role="implementer")])
        self.assertEqual([c.split()[1] for c in self.lines(done, "CREW")], ["a", "b"])

    def test_a_reopened_teammate_is_reported_again(self):
        rows = ["a id 100 v /w claude", "a id closed v /w claude", "a id2 300 v /w claude"]
        done = self.in_ship(rows, [boat("a", role="implementer")])
        self.assertEqual([c.split()[1] for c in self.lines(done, "CREW")], ["a"])

    def test_a_five_column_row_takes_the_runs_harness(self):
        self.team(["a id 100 v /w"], env={"HARNESS": "codex"})
        done = self.run_access()
        self.assertEqual(self.fields(done, "a"), {"harness": "codex"})

    def test_a_five_column_row_defaults_to_claude_without_a_run_harness(self):
        self.team(["a id 100 v /w"], env={})
        self.assertEqual(self.fields(self.run_access(), "a"), {"harness": "claude"})

    def test_outside_a_ship_it_reports_the_harness_and_leaves_access_out(self):
        self.team(["a id 100 v /w codex", "b id 100 v /w claude"], env={"HARNESS": "claude"})
        self.list_out([boat("a", role="reviewer", access="writer")])
        done = self.run_access()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.fields(done, "a"), {"harness": "codex"})
        self.assertEqual(self.fields(done, "b"), {"harness": "claude"})
        self.assertNotIn("access=", done.stdout)
        self.assertEqual(self.lines(done, "FLAG") + self.lines(done, "SUMMARY"), [])

    def test_a_ship_in_team_env_counts_as_inside_a_ship(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie"})
        self.list_out([boat("a", role="implementer", access="writer")])
        done = self.run_access()
        self.assertEqual(self.fields(done, "a")["access"], "writer", done.stdout + done.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_the_ship_is_passed_when_the_callers_env_has_it(self):
        self.in_ship(["a id 100 v /w claude"], [boat("a", role="implementer")])
        call = self.only_call()
        self.assertEqual(call[:2], ["crew", "list"])
        self.assertIn("--json", call)
        self.assertEqual(call[call.index("--ship") + 1], "kelpie")

    def test_the_ship_is_passed_when_only_team_env_has_it_without_autopilot(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie"})
        self.run_access()
        call = self.only_call()
        self.assertEqual(call[call.index("--ship") + 1], "kelpie")

    def test_the_ship_is_left_off_under_autopilot_when_only_team_env_has_it(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie", "ADMIRAL_AUTOPILOT": "1"})
        done = self.run_access()
        call = self.only_call()
        self.assertNotIn("--ship", call)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_ship_is_passed_under_autopilot_when_the_callers_env_has_it(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie", "ADMIRAL_AUTOPILOT": "1"})
        self.run_access(ADMIRAL_SHIP="kelpie")
        call = self.only_call()
        self.assertEqual(call[call.index("--ship") + 1], "kelpie")

    def test_a_missing_admiral_exits_1_with_an_error_line(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie"})
        done = self.run_access(PATH=BASE_PATH)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertTrue(any(line.startswith("ERROR") for line in (done.stdout + done.stderr).splitlines()))

    def test_a_crew_list_that_fails_or_is_not_a_list_exits_1_with_an_error_line(self):
        cases = {
            "non-zero exit": ("[]", 3),
            "invalid json": ("not json", 0),
            "empty output": ("", 0),
            "an object": ('{"name": "a"}', 0),
            "a scalar entry": ('["a"]', 0),
            "a list entry": ("[[]]", 0),
        }
        for label, (text, code) in cases.items():
            with self.subTest(label):
                self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie"})
                self.listing(text, code)
                done = self.run_access()
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertTrue(any(line.startswith("ERROR") for line in (done.stdout + done.stderr).splitlines()))
                self.assertEqual(self.lines(done, "CREW"), [])

    def test_a_null_entry_is_skipped(self):
        self.team(["a id 100 v /w claude"], env={"ADMIRAL_SHIP": "kelpie"})
        self.listing(json.dumps([None, boat("a", role="implementer", access="writer")]))
        done = self.run_access()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.fields(done, "a")["access"], "writer")

    def test_a_hostile_role_or_harness_from_the_crew_list_prints_as_a_question_mark(self):
        hostile = ["bad role", "Reviewer", "x\n", "$(id)", "a;b"]
        for value in hostile:
            with self.subTest(value=value):
                done = self.in_ship(
                    ["a id 100 v /w claude", "b id 100 v /w claude"],
                    [boat("a", role=value, access="readonly-tools"), boat("b", harness=value, role="implementer")],
                )
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(self.fields(done, "a")["role"], "?")
                self.assertEqual(self.fields(done, "b")["harness"], "?")
                self.assertNotIn(value.strip(), done.stdout)

    def test_a_hostile_role_is_never_flagged_even_as_a_writer(self):
        done = self.in_ship(["a id 100 v /w claude"], [boat("a", role="reviewer\n", access="writer")])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.lines(done, "FLAG"), [])

    def test_a_hostile_name_or_harness_in_the_registry_prints_as_a_question_mark(self):
        rows = ["Bad;name id 100 v /w claude", "good id 100 v /w co$dex"]
        done = self.in_ship(rows, [boat("good", "claude", "implementer")])
        self.assertNotIn("Bad;name", done.stdout)
        self.assertNotIn("co$dex", done.stdout)
        crew = {line.split()[1]: line for line in self.lines(done, "CREW")}
        self.assertEqual(sorted(crew), ["?", "good"])
        self.assertIn("harness=claude", crew["good"])
        # the harness the registry gave is hostile; the boat's own is clean, so the boat's is what prints
        self.assertNotIn("?", crew["good"].split("harness=")[1].split()[0])

    def test_a_hostile_registry_harness_prints_as_a_question_mark_outside_a_ship(self):
        self.team(["good id 100 v /w co$dex"], env={})
        done = self.run_access()
        self.assertEqual(self.fields(done, "good"), {"harness": "?"})

    def test_a_boat_with_a_hostile_name_matches_no_teammate(self):
        done = self.in_ship(["a id 100 v /w claude"], [boat("a\n", role="reviewer", access="writer")])
        got = self.fields(done, "a")
        self.assertEqual((got["access"], got["role"]), ("unknown", "-"))
        self.assertEqual(done.returncode, 0)

    def test_a_boat_named_like_a_hostile_registry_name_matches_no_teammate(self):
        done = self.in_ship(["a;b id 100 v /w claude"], [boat("a;b", role="reviewer", access="writer")])
        got = self.fields(done, "?")
        self.assertEqual((got["access"], got["role"]), ("unknown", "-"))
        self.assertEqual(self.lines(done, "FLAG"), [])
        self.assertEqual(done.returncode, 0)

    def test_the_summary_counts_the_reported_teammates(self):
        boats = [
            boat("a", role="reviewer", access="readonly-sandbox"),
            boat("b", role="reviewer", access="readonly-tools"),
            boat("c", role="implementer", access="writer"),
            boat("d", role="implementer", access="writer"),
            boat("e", role="implementer", access="unknown"),
            boat("stranger", role="implementer", access="writer"),
        ]
        rows = [f"{n} id 100 v /w claude" for n in "abcde"]
        done = self.in_ship(rows, boats)
        self.assertEqual(self.lines(done, "SUMMARY"), ["SUMMARY 5 crew boats | 2 read-only | 2 can write | 1 unknown"])

    def test_the_summary_drops_the_unknown_part_at_zero_and_is_singular_for_one(self):
        done = self.in_ship(["a id 100 v /w claude"], [boat("a", role="implementer", access="writer")])
        self.assertEqual(self.lines(done, "SUMMARY"), ["SUMMARY 1 crew boat | 0 read-only | 1 can write"])

    def test_a_flagged_writer_counts_as_one_that_can_write(self):
        done = self.in_ship(["a id 100 v /w claude"], [boat("a", role="reviewer", access="writer")])
        self.assertEqual(self.lines(done, "SUMMARY"), ["SUMMARY 1 crew boat | 0 read-only | 1 can write"])

    def test_a_run_with_no_open_teammate_reports_no_crew_lines(self):
        done = self.in_ship(["a id closed v /w claude"], [boat("a", role="implementer")])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.lines(done, "CREW"), [])

    def test_a_run_without_a_registry_exits_5(self):
        done = self.run_access()
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertFalse((self.run_dir / "teammates.tsv").exists())

    def test_a_wrong_argument_count_exits_5(self):
        self.team(["a id 100 v /w claude"], env={})
        for args in ([], ["a", "b"]):
            with self.subTest(args=args):
                done = self.run_access(argv=args)
                self.assertEqual(done.returncode, 5, done.stdout + done.stderr)


if __name__ == "__main__":
    sys.exit(unittest.main())
