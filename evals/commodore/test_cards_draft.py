"""Tests for cards-draft.py: which triager cards it turns into a findings draft."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "cards-draft.py"

PR_URL = "https://github.com/example/fixture/pull/7"
JOB_URL = "https://github.com/example/fixture/actions/runs/123/job/456"


def card(kind, content, verdict="unclear"):
    return {
        "id": "ci1",
        "source": "tests",
        "quote": "AssertionError: expected 3, got 4",
        "verdict": verdict,
        "reason": "the order of two writes isn't fixed",
        "proposal": {"kind": kind, "content": content},
        "evidence": [JOB_URL],
    }


class Rerun(unittest.TestCase):
    def draft(self, one):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run = Path(tmp.name)
        (run / "report.md").write_text(f"Triage.\n\n```json\n{json.dumps([one])}\n```\n")
        (run / "items.md").write_text(f"- ci1 tests {JOB_URL}\n")
        out = run / "draft.json"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(run / "report.md"), str(out), PR_URL, "f1", "Findings", run / "items.md"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc, out.exists()

    def test_a_rerun_proposal_is_sent_back(self):
        proc, written = self.draft(card("diff", "--- a/x\n+++ b/x\n"))
        self.assertEqual((proc.returncode, written), (0, True), proc.stderr)

        proc, written = self.draft(card("rerun", JOB_URL))
        self.assertEqual((proc.returncode, written), (1, False), proc.stderr)

    def test_a_check_card_that_names_the_failure_away_is_sent_back(self):
        proc, written = self.draft(card("diff", "--- a/x\n+++ b/x\n", "agree"))
        self.assertEqual((proc.returncode, written), (0, True), proc.stderr)

        for kind, verdict in (("reply", "unclear"), ("reply", "agree"), ("diff", "disagree")):
            with self.subTest(kind=kind, verdict=verdict):
                proc, written = self.draft(card(kind, "runner flake", verdict))
                self.assertEqual((proc.returncode, written), (1, False), proc.stderr)


if __name__ == "__main__":
    unittest.main()
