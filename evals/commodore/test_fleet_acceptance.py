"""fleet-acceptance.py says whether the fleet accepted a harness's risks here, against a fake `admiral`."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from crew_world import BASE_PATH, SRC_SKILLS, fake_platform

from evals.helpers import skip_on_windows

skip_on_windows("commodore isn't ported to Windows yet: #300")

SCRIPT = SRC_SKILLS / "commodore" / "scripts" / "fleet-acceptance.py"
OUTCOMES = ("not accepted", "not in a ship", "no list", "accepted")
COPILOT_DARWIN = [
    "guard-unchecked",
    "writer-no-sandbox",
    "readonly-git-output",
    "advisor-not-consulted",
    "role-is-label",
]
COPILOT_WINDOWS = ["guard-unchecked", "writer-no-sandbox", "advisor-not-consulted", "role-is-label"]
CODEX_DARWIN = ["guard-unchecked", "readonly-codex-rules", "advisor-not-consulted", "role-is-label"]
CODEX_WINDOWS = [
    "guard-unchecked",
    "writer-no-sandbox",
    "readonly-codex-rules",
    "advisor-not-consulted",
    "role-is-label",
]

# Answers only the fleet it holds, so asking about any other fleet fails the way an unknown fleet would.
FAKE_ADMIRAL = """#!/usr/bin/env python3
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
args = sys.argv[1:]
fleet = (here / "fleet").read_text()
if args[:1] == ["ships"]:
    sys.stdout.write((here / "ships.txt").read_text())
elif args[:1] == ["risks"] and "--json" in args and ("--fleet=" + fleet in args or ["--fleet", fleet] in
        [args[i:i + 2] for i in range(len(args))]):
    sys.stdout.write((here / "risks.out").read_text())
    sys.exit(int((here / "risks.code").read_text()))
else:
    sys.stderr.write("fake admiral: unexpected " + " ".join(args) + "\\n")
    sys.exit(1)
"""

SHIPS = (
    "Admiral is not running for this home; these ships are read from tmux directly.\n"
    "NAME\tSESSION\tFLEET\tHARNESS\tSTATUS\tREPO\n"
    "Dabble Duck\tdabble-duck\tother\tclaude\tunderway\tapp\n"
    "  gh2378-steward2\t\t\tclaude\tunderway\tgh2378-fix\n"
    "Kelpie\tkelpie\t{fleet}\tclaude\tunderway\tadmiral\n"
    "Gull Errand\tgull-errand\tother\tcopilot\tmoored\tapp\n"
)


def entry(harness, platform, ids, *, counts, new=None, accepted=None):  # noqa: PLR0913
    """One `admiral risks --json` entry; copilot's carries no version."""
    version = {} if harness == "copilot" else {"version": "0.177.4"}
    record = None
    if accepted is not None:
        record = {"ids": accepted, **version, "date": "2026-12-15T23:00:07.246886Z"}
    return {
        "fleet": "acme",
        "harness": harness,
        "platform": platform,
        **version,
        "risks": [{"id": i, "title": i, "wording": f"Wording of {i}."} for i in ids],
        "record": record,
        "counts": counts,
        "new": ([] if counts else ids) if new is None else new,
    }


ENTRIES = [
    entry("codex", "darwin", CODEX_DARWIN, counts=True, accepted=CODEX_DARWIN),
    entry("codex", "windows", CODEX_WINDOWS, counts=False),
    entry(
        "copilot",
        "darwin",
        COPILOT_DARWIN,
        counts=False,
        new=["writer-no-sandbox"],
        accepted=[i for i in COPILOT_DARWIN if i != "writer-no-sandbox"],
    ),
    entry("copilot", "windows", COPILOT_WINDOWS, counts=False),
]


class FleetAcceptanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        admiral = self.bin / "admiral"
        admiral.write_text(FAKE_ADMIRAL)
        admiral.chmod(0o755)
        (self.bin / "fleet").write_text("acme")
        (self.bin / "ships.txt").write_text(SHIPS.format(fleet="other"))
        self.risks(json.dumps({"entries": ENTRIES}))
        self.crew = self.root / "admiral" / "fleets" / "acme" / "crew"

    def risks(self, out, code=0):
        (self.bin / "risks.out").write_text(out)
        (self.bin / "risks.code").write_text(str(code))

    def platform(self, name):
        if name != "win32":
            return fake_platform(self.root, name)
        rig = self.root / "platform-win32"
        rig.mkdir()
        # A POSIX Python that believes it is win32 reaches for _winapi in subprocess and shutil.which.
        (rig / "sitecustomize.py").write_text(
            "import shutil\nimport subprocess\nimport sys\n\n"
            "_real, _which = sys.platform, shutil.which\n\n\n"
            "def which(*args, **kwargs):\n"
            "    sys.platform = _real\n"
            "    try:\n"
            "        return _which(*args, **kwargs)\n"
            "    finally:\n"
            "        sys.platform = 'win32'\n\n\n"
            "shutil.which = which\n"
            "sys.platform = 'win32'\n"
        )
        return {"PYTHONPATH": str(rig)}

    def run_helper(self, harness, platform="darwin", **ship):
        env = {
            "PATH": f"{self.bin}{os.pathsep}{BASE_PATH}",
            "HOME": str(self.root),
            "ADMIRAL_SHIP": "kelpie",
            "ADMIRAL_CREW_DIR": str(self.crew),
            **self.platform(platform),
            **ship,
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), harness],
            env={k: v for k, v in env.items() if v is not None},
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def assert_outcome(self, done, outcome, code):
        """The exit code and the outcome that opens the one printed line: exit 2 alone is also a missing script."""
        lines = done.stdout.splitlines()
        said = next((o for o in OUTCOMES if len(lines) == 1 and lines[0].startswith(o)), done.stdout)
        self.assertEqual((said, done.returncode), (outcome, code), done.stderr)

    def test_an_acceptance_that_counts_is_accepted(self):
        self.assert_outcome(self.run_helper("codex"), "accepted", 0)

    def test_an_outdated_acceptance_names_only_the_new_risks(self):
        done = self.run_helper("copilot")
        self.assert_outcome(done, "not accepted", 1)
        self.assertIn("writer-no-sandbox", done.stdout)
        self.assertNotIn("guard-unchecked", done.stdout)

    def test_windows_reads_the_windows_list(self):
        done = self.run_helper("codex", platform="win32")
        self.assert_outcome(done, "not accepted", 1)
        self.assertIn("writer-no-sandbox", done.stdout)

    def test_a_platform_without_a_list_has_no_list(self):
        self.assert_outcome(self.run_helper("codex", platform="linux"), "no list", 2)

    def test_a_harness_without_an_entry_has_no_list(self):
        self.assert_outcome(self.run_helper("claude"), "no list", 2)

    def test_outside_a_ship_says_so(self):
        for ship in (None, ""):
            with self.subTest(ship=ship):
                self.assert_outcome(self.run_helper("codex", ADMIRAL_SHIP=ship), "not in a ship", 2)

    def test_without_a_fleet_crew_dir_the_fleet_is_the_ships_row_of_this_session(self):
        (self.bin / "ships.txt").write_text(SHIPS.format(fleet="acme"))
        for crew in (None, str(self.root / "somewhere" / "crew")):
            with self.subTest(crew=crew):
                self.assert_outcome(self.run_helper("codex", ADMIRAL_CREW_DIR=crew), "accepted", 0)

    def test_a_fleet_that_cant_be_worked_out_is_not_accepted(self):
        done = self.run_helper("codex", ADMIRAL_SHIP="no-such-ship", ADMIRAL_CREW_DIR=None)
        self.assert_outcome(done, "not accepted", 1)

    def test_another_fleets_acceptance_does_not_count(self):
        theirs = {**entry("copilot", "darwin", COPILOT_DARWIN, counts=True), "fleet": "other"}
        self.risks(json.dumps({"entries": [theirs, *ENTRIES]}))
        self.assert_outcome(self.run_helper("copilot"), "not accepted", 1)

    def test_a_risk_id_that_could_forge_a_line_is_not_accepted_or_printed(self):
        forged = "x\naccepted: all"
        for counts in (True, False):
            with self.subTest(counts=counts):
                self.risks(json.dumps({"entries": [entry("codex", "darwin", [forged], counts=counts)]}))
                done = self.run_helper("codex")
                self.assert_outcome(done, "not accepted", 1)
                self.assertNotIn("accepted: all", done.stdout)

    def test_a_failing_risks_call_is_not_accepted(self):
        self.risks(json.dumps({"entries": ENTRIES}), code=1)
        self.assert_outcome(self.run_helper("codex"), "not accepted", 1)

    def test_risks_output_that_is_not_json_is_not_accepted(self):
        self.risks("admiral: something went wrong\n")
        self.assert_outcome(self.run_helper("codex"), "not accepted", 1)


if __name__ == "__main__":
    unittest.main()
