"""Tests for stack-check.py: whether a stack run's PRs are one real GitHub stack."""

import os
import tempfile
import unittest
from pathlib import Path

from stack_world import LABEL, FakeGitHub, pr_url, stacked, write_item, write_run

from evals.helpers import run_script

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "engineering" / "commodore" / "scripts" / "stack-check.py"
OTHER_REPO = "https://github.com/acme/gadgets"
UNITS = ("u1", "u2", "u3", "u4")


def chain():
    """A correct three-PR stack on main."""
    return [stacked("b1", "main", 1), stacked("b2", "b1", 2), stacked("b3", "b2", 3)]


class StackCheckCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.run_dir = self.root / "run"
        self.github = FakeGitHub(self.root)

    def check(  # noqa: PLR0913
        self,
        prs,
        *,
        stack_txt=UNITS,
        cells=None,
        env=None,
        fallback=None,
        reads=(),
        urls=None,
        extra_env=None,
    ):
        """Run the script over one unit per entry of `prs`, each on its own branch; None is a unit with no PR."""
        urls = urls or [pr_url(n) for n in range(1, len(prs) + 1)]
        units = [(f"u{n}", f"b{n}", urls[n - 1] if data else "") for n, data in enumerate(prs, 1)]
        if cells:
            units = [(unit, branch, cell) for (unit, branch, _), cell in zip(units, cells)]
        values = {"MODE": "stack", "BASE_BRANCH": "main", **(env or {})}
        if fallback:
            values["STACK_FALLBACK"] = fallback
        write_run(
            self.run_dir,
            units,
            stack_txt=None if stack_txt is None else stack_txt[: len(prs)],
            env={k: v for k, v in values.items() if v is not None},
        )
        self.github.serve({url: data for url, data in zip(urls, prs) if data}, reads=reads)
        done = self.script(str(self.run_dir), extra_env=extra_env)
        calls = self.github.calls()
        self.assertEqual([c for c in calls if c["kind"] in ("other", "rejected", "view")], [], done.stderr)
        self.assertLessEqual(len([c for c in calls if c["kind"] == "read"]), 1)
        return done

    def script(self, *args, extra_env=None):
        env = {
            k: v for k, v in os.environ.items() if not k.startswith("ADMIRAL_") and k not in ("MODE", "STACK_FALLBACK")
        }
        env["PATH"] = f"{self.github.bin}{os.pathsep}{env['PATH']}"
        env["FAKE_GH_HOME"] = str(self.github.home)
        env.update(extra_env or {})
        return run_script(SCRIPT, *args, env=env, capture_output=True, encoding="utf-8", timeout=60)

    def approved(self, **more):
        return str(write_item(self.root / "inbox", "run-q1", answer={"choice": LABEL}, **more))

    def assertOk(self, done):
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("ok:"), lines)

    def assertProblems(self, done, *parts):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines)
        self.assertEqual([line for line in lines if not line.startswith("not a stack: ")], [])
        for part in parts:
            self.assertIn(part, done.stdout)


class RealStack(StackCheckCase):
    def test_a_correct_stack_passes(self):
        self.assertOk(self.check(chain()))

    def test_one_pr_on_the_trunk_passes_without_a_stack(self):
        self.assertOk(self.check([stacked("b1", "main")]))

    def test_a_unit_above_the_last_pr_need_not_have_one(self):
        self.assertOk(self.check([*chain()[:2], None]))

    def test_no_prs_yet_passes(self):
        done = self.check([None, None])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("not a stack", done.stdout)

    def test_after_lower_prs_merged(self):
        merged = {"state": "MERGED"}
        cases = {
            "the next PR moved to the trunk": [
                stacked("b1", "main", 1, **merged),
                stacked("b2", "main", 2),
                stacked("b3", "b2", 3),
            ],
            "two merged, the upper one kept the branch below": [
                stacked("b1", "main", 1, **merged),
                stacked("b2", "b1", 2, **merged),
                stacked("b3", "main", 3),
            ],
            "two merged, the upper one moved to the trunk": [
                stacked("b1", "main", 1, **merged),
                stacked("b2", "main", 2, **merged),
                stacked("b3", "main", 3),
            ],
            "a middle PR merged, the one above moved past it": [
                stacked("b1", "main", 1),
                stacked("b2", "b1", 2, **merged),
                stacked("b3", "b1", 3),
            ],
            "a merged PR that left the stack": [
                stacked("b1", "main", **merged),
                stacked("b2", "main", 2),
                stacked("b3", "b2", 3),
            ],
        }
        for name, prs in cases.items():
            with self.subTest(name):
                self.assertOk(self.check(prs))

    def test_the_only_open_pr_above_a_merged_one_needs_no_stack(self):
        self.assertOk(self.check([stacked("b1", "main", 1, state="MERGED"), stacked("b2", "main")]))

    def test_open_prs_may_be_in_a_new_stack_above_a_merged_one(self):
        merged = {"state": "MERGED"}
        prs = [
            stacked("b1", "main", 1, **merged),
            stacked("b2", "b1", 2, **merged),
            stacked("b3", "main", 1, number=6),
            stacked("b4", "b3", 2, number=6),
        ]
        self.assertOk(self.check(prs))


class NotAStack(StackCheckCase):
    def test_the_link_line_leaves_out_merged_prs_in_no_open_prs_stack(self):
        merged = {"state": "MERGED"}
        prs = [
            stacked("b1", "main", 1, **merged),
            stacked("b2", "b1", 2, **merged),
            stacked("b3", "main"),
            stacked("b4", "b3"),
        ]
        done = self.check(prs)
        self.assertProblems(done, "gh stack link --base main 3 4")
        self.assertNotIn(pr_url(1), done.stdout)

    def test_the_link_line_keeps_a_merged_pr_the_open_stack_already_holds(self):
        prs = [stacked("b1", "main", 1, state="MERGED"), stacked("b2", "main", 2), stacked("b3", "b2")]
        self.assertProblems(self.check(prs), "gh stack link --base main 1 2 3")

    def test_one_shared_base(self):
        for trunk, shared in (("main", "main"), ("main", "integration"), ("integration", "integration")):
            with self.subTest(trunk=trunk, shared=shared):
                prs = [stacked(f"b{n}", shared) for n in (1, 2, 3)]
                done = self.check(prs, env={"BASE_BRANCH": trunk})
                self.assertProblems(done, pr_url(2), pr_url(3), "gh stack submit --auto")

    def test_a_wrong_base(self):
        cases = {
            "the bottom PR off the trunk": (1, [stacked("b1", "develop", 1), *chain()[1:]]),
            "a wrong base above a right one": (3, [*chain()[:2], stacked("b3", "main", 3)]),
            "an open PR left on a merged branch": (
                2,
                [stacked("b1", "main", 1, state="MERGED"), *chain()[1:]],
            ),
        }
        for name, (number, prs) in cases.items():
            with self.subTest(name):
                self.assertProblems(self.check(prs), pr_url(number), "gh stack submit --auto")

    def test_right_bases_that_are_not_one_stack_on_the_trunk(self):
        link = "gh stack link --base main 1 2 3"
        cases = {
            "no stack": [stacked("b1", "main"), stacked("b2", "b1"), stacked("b3", "b2")],
            "the top PR left out": [*chain()[:2], stacked("b3", "b2")],
            "two stacks": [*chain()[:2], stacked("b3", "b2", 3, number=6)],
        }
        for name, prs in cases.items():
            with self.subTest(name):
                self.assertProblems(self.check(prs), link)

    def test_a_stack_on_another_trunk(self):
        prs = [
            stacked("b1", "main", 1, trunk="develop"),
            stacked("b2", "b1", 2, trunk="develop"),
            stacked("b3", "b2", 3, trunk="develop"),
        ]
        self.assertProblems(self.check(prs))

    def test_positions_that_do_not_rise_from_the_bottom(self):
        self.assertProblems(self.check([stacked("b1", "main", 2), stacked("b2", "b1", 1)]))

    def test_a_pr_that_does_not_fit_its_unit(self):
        cases = {
            "closed": [*chain()[:2], stacked("b3", "b2", 3, state="CLOSED")],
            "head is not the unit's branch": [*chain()[:2], stacked("elsewhere", "b2", 3)],
        }
        for name, prs in cases.items():
            with self.subTest(name):
                self.assertProblems(self.check(prs), pr_url(3))

    def test_a_lower_unit_without_a_pr(self):
        for base in ("b1", "b2"):
            with self.subTest(base=base):
                self.assertProblems(self.check([chain()[0], None, stacked("b3", base, 2)]))

    def test_a_pr_outside_stack_txt(self):
        self.assertProblems(self.check(chain(), stack_txt=("u1", "u2")), pr_url(3), "stack-add u3 b3")

    def test_prs_in_different_repositories(self):
        urls = [pr_url(1), pr_url(2, OTHER_REPO)]
        self.assertProblems(self.check(chain()[:2], urls=urls))

    def test_a_missing_stack_txt(self):
        self.assertProblems(self.check(chain(), stack_txt=None), "stack main u1=b1 u2=b2 u3=b3")


class Fallback(StackCheckCase):
    def assertFallback(self, done, item):
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines and lines[0].startswith("stack fallback:"), lines)
        self.assertIn(item, lines[0])
        self.assertEqual([line for line in lines if line.startswith("ok:")], [])
        return lines[1:]

    def test_an_approved_fallback_passes_and_still_lists_what_is_not_a_stack(self):
        item = self.approved()
        shared = [stacked("b1", "main"), stacked("b2", "main")]
        cases = {"a shared base": (shared, UNITS), "no stack.txt": (shared, None)}
        for name, (prs, stack_txt) in cases.items():
            with self.subTest(name):
                rest = self.assertFallback(self.check(prs, stack_txt=stack_txt, fallback=item), item)
                self.assertTrue(any(pr_url(2) in line for line in rest), rest)

    def test_a_correct_stack_with_an_approved_fallback_never_says_ok(self):
        item = self.approved()
        self.assertFallback(self.check(chain(), fallback=item), item)

    def test_an_unapproved_fallback_adds_a_line_to_the_problems(self):
        item = str(write_item(self.root / "inbox", "run-q1"))
        prs = [stacked("b1", "main"), stacked("b2", "main")]
        plain = self.check(prs)
        done = self.check(prs, fallback=item)
        self.assertEqual((plain.returncode, done.returncode), (1, 1), done.stdout + done.stderr)
        self.assertGreater(len(done.stdout.splitlines()), len(plain.stdout.splitlines()))
        self.assertEqual([x for x in done.stdout.splitlines() if x.startswith("stack fallback:")], [])


class Unreadable(StackCheckCase):
    def test_an_unreadable_reply_fails_even_with_an_approved_fallback(self):
        item = self.approved()
        cases = {"no JSON": ("garbage",), "refused": ("forbidden",), "a PR not found": ()}
        for name, reads in cases.items():
            for fallback in (None, item):
                with self.subTest(name, fallback=bool(fallback)):
                    cells = [pr_url(1), pr_url(404)] if not reads else None
                    done = self.check(chain()[:2], reads=reads, cells=cells, fallback=fallback)
                    self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                    lines = done.stdout.splitlines()
                    self.assertEqual([x for x in lines if x.startswith(("ok:", "stack fallback:"))], [])
                    self.assertTrue(lines)


class Refused(StackCheckCase):
    def assertRefused(self, done):
        self.assertEqual((done.returncode, done.stdout), (5, ""), done.stderr)
        self.assertNotEqual(done.stderr, "")

    def test_bad_usage(self):
        for args in ((), (str(self.root / "nowhere"),)):
            with self.subTest(args=args):
                self.assertRefused(self.script(*args))

    def test_outside_a_stack_run(self):
        cases = {
            "another mode": ({"MODE": "single"}, None),
            "no MODE line": ({"MODE": None}, None),
            "MODE only exported": ({"MODE": None}, {"MODE": "stack"}),
            "no BASE_BRANCH": ({"BASE_BRANCH": None}, None),
        }
        for name, (env, extra_env) in cases.items():
            with self.subTest(name):
                self.assertRefused(self.check(chain(), env=env, extra_env=extra_env))

    def test_a_pr_cell_that_is_not_a_full_url(self):
        self.assertRefused(self.check(chain()[:2], cells=[pr_url(1), "2"]))

    def test_no_units_table(self):
        write_run(self.run_dir, [], stack_txt=("u1",), env={"MODE": "stack", "BASE_BRANCH": "main"})
        (self.run_dir / "state.md").write_text("# Run state\n", encoding="utf-8")
        self.assertRefused(self.script(str(self.run_dir)))


if __name__ == "__main__":
    unittest.main()
