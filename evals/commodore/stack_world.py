"""The stack fallback item, and a fake GitHub with PR stacks, shared by the stack tests."""

import json

from test_pr_status import FAKE_GH, pr

from evals.helpers import write_fake

LABEL = "Ship without a stack"
KEEP = "Stop and keep the stack"
REPO_URL = "https://github.com/acme/widgets"

# The interpreter refuses a field its PR node lacks, so the stack fields and `gh pr view` are added around it.
FAKE_STACK_GH = (
    FAKE_GH.rstrip().removesuffix("main()")
    + r"""
plain_node = pr_node


def pr_node(url, number, pr, fail):
    node = plain_node(url, number, pr, fail)
    stack, position = pr.get("stack"), pr.get("position")
    node["stack"] = stack and {"__typename": "PullRequestStack", "number": stack[0], "baseRefName": stack[1]}
    node["stackEntry"] = stack and {"__typename": "PullRequestStackEntry", "position": position}
    return node


if sys.argv[1:3] == ["pr", "view"]:
    record("view")
    scenario_pr = scenario["prs"]["acme/widgets#" + sys.argv[3].rsplit("/", 1)[1]][0]
    answer({
        "isDraft": scenario_pr["draft"],
        "state": scenario_pr["state"],
        "baseRefName": scenario_pr["base"],
        "body": scenario_pr.get("body", ""),
    })
main()
"""
)


def pr_url(number, repo=REPO_URL):
    return f"{repo}/pull/{number}"


def stacked(head, base, position=None, *, number=5, trunk="main", **more):
    """One PR on GitHub; with no position it is in no stack."""
    stack = None if position is None else [number, trunk]
    return pr(head=head, base=base, stack=stack, position=position, **more)


def write_item(inbox, item_id, *, answer=None, note=None, item_change=None, answer_change=None):  # noqa: PLR0913
    """Write the fallback question item, and its answer when `answer` is the stack-fallback answer object."""
    item = {
        "version": 1,
        "id": item_id,
        "kind": "question",
        "created": "2027-01-01T10:00:00Z",
        "title": "gh stack can't run",
        "question": {
            "questions": [
                {
                    "id": "stack-fallback",
                    "text": "Ship these PRs without a stack?",
                    "options": [
                        {"label": LABEL, "description": "Plain branches."},
                        {"label": KEEP, "description": "Wait for gh stack."},
                    ],
                    "recommended": KEEP,
                    "multi": False,
                }
            ]
        },
    }
    if item_change:
        item_change(item)
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / f"{item_id}.json"
    path.write_text(json.dumps(item), encoding="utf-8")
    if answer is not None:
        reply = {
            "version": 1,
            "id": item_id,
            "kind": "question",
            "answered": "2027-01-01T11:00:00Z",
            "answers": {"stack-fallback": answer},
        }
        if note is not None:
            reply["note"] = note
        if answer_change:
            answer_change(reply)
        (inbox / f"{item_id}.answer.json").write_text(json.dumps(reply), encoding="utf-8")
    return path


class FakeGitHub:
    def __init__(self, root):
        self.home = root / "github"
        self.home.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir(exist_ok=True)
        write_fake(self.bin, "gh", FAKE_STACK_GH)
        self.serve({})

    def serve(self, prs, *, reads=()):
        """`prs` maps a PR URL to what GitHub holds; `reads` scripts a failed GraphQL reply."""
        for old in self.home.iterdir():
            old.unlink()
        keys = {url.removeprefix("https://github.com/").replace("/pull/", "#"): [data] for url, data in prs.items()}
        scenario = {"prs": keys, "reads": list(reads), "limit_queries": []}
        (self.home / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")

    def calls(self):
        log = self.home / "calls.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def write_run(run_dir, units, *, stack_txt, env):
    """A run directory: `units` is (unit, branch, PR cell) rows; `stack_txt` is the unit order, or None for no file."""
    run_dir.mkdir(exist_ok=True)
    (run_dir / "team.env").write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    table = "".join(
        f"| {unit} | {branch} | /wt | main |  | {cell} |  | building |  |\n" for unit, branch, cell in units
    )
    (run_dir / "state.md").write_text(
        "# Run state\n\n## Units (head is a snapshot; git is the source of truth)\n\n"
        "| unit | branch | worktree | base | head (as of) | PR | reviewed SHA | status | notes |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        f"{table}\n## Ground rules (from the engineer)\n",
        encoding="utf-8",
    )
    (run_dir / "stack.txt").unlink(missing_ok=True)
    if stack_txt is not None:
        (run_dir / "stack.txt").write_text("".join(f"{unit}\n" for unit in stack_txt), encoding="utf-8")
