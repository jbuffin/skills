"""team-preflight.py's gh-stack check in a stack run, with and without an approved stack fallback."""

import unittest

from crew_world import PreflightCase
from stack_world import LABEL, write_item

from evals.helpers import write_fake

OLD_STACK = "print('gh stack\\tgithub/gh-stack\\tv0.1.0')\n"


class GhStackInAStackRun(PreflightCase):
    def gh_stack_lines(self, gh, *lines):
        write_fake(self.bin, "gh", gh)
        self.team_env("MODE=stack", "ADVISOR=none", *lines)
        done = self.run_preflight()
        return [line for line in done.stdout.splitlines() if "gh stack" in line or "gh-stack" in line]

    def test_a_missing_or_old_gh_stack_fails_unless_the_fallback_is_approved(self):
        item = write_item(self.root / "inbox", "team-q1", answer={"choice": LABEL})
        for name, gh in {"missing": "", "old": OLD_STACK}.items():
            with self.subTest(name):
                found = self.gh_stack_lines(gh)
                self.assertEqual([line[:5] for line in found], ["FAIL "], found)
                found = self.gh_stack_lines(gh, f"STACK_FALLBACK={item}")
                self.assertEqual([line[:5] for line in found], ["WARN "], found)
                self.assertIn(str(item), found[0])


if __name__ == "__main__":
    unittest.main()
