#!/usr/bin/env python3
"""usage: stack-check.py <run-dir>
Reads every unit's PR with one GraphQL query (no gh write) and checks that a stack run's PRs, in <run-dir>/stack.txt's
order, are each based on the branch below, and that the unmerged ones are one GitHub stack on BASE_BRANCH.
Exit 0: prints `ok: ...`, or, with an approved STACK_FALLBACK, a `stack fallback:` line and what isn't a stack.
Exit 1: one `not a stack: <problem>` line each, or `can't check the stack: <reason>`.
Exit 5: bad usage, not a stack run or a failed precondition, one line on stderr.
"""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

import stack_fallback
from host_os import utf8_stdio
from state_table import PR_URL, Refusal, rows
from team_env import read_env_file

SPEC = importlib.util.spec_from_file_location("pr_status", Path(__file__).with_name("pr-status.py"))
pr_status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pr_status)

USAGE = 5
FIELDS = """fragment F on PullRequest {
  number state baseRefName headRefName stack { number baseRefName } stackEntry { position }
}"""
SUBMIT = "run `gh stack submit --auto` from a stack worktree"


class Unreadable(Exception):
    pass


@dataclass
class Result:
    approved: str = ""
    unapproved: str = ""
    unreadable: str = ""
    checked: int = 0
    problems: list = field(default_factory=list)

    def lines(self):
        """The problems as printed, with why the fallback doesn't excuse them."""
        extra = [self.unapproved] if self.problems and self.unapproved else []
        return [f"not a stack: {problem}" for problem in [*self.problems, *extra]]


@dataclass
class Unit:
    name: str
    branch: str
    url: str
    pr: dict = None

    @property
    def merged(self):
        return bool(self.pr) and self.pr["state"] == "MERGED"


def read_units(run_dir):
    try:
        text = (run_dir / "state.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    found = rows(text, "## Units", ["unit", "branch", "pr"], None)
    if found is None:
        raise Refusal("state.md's units table is missing, lacks a needed column (unit, branch, PR) or can't be read")
    for name, _, url in found:
        if url and not PR_URL.fullmatch(url):
            raise Refusal(f"unit '{name}' has no full PR URL in its PR cell ('{url}')")
    return {name: Unit(name, branch, url) for name, branch, url in found}


def read_order(run_dir):
    try:
        text = (run_dir / "stack.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def read_prs(units):
    """Fill in each unit's PR, all from one aliased query."""
    declared, selected, variables = [], [], {}
    for i, unit in enumerate(units):
        owner, name, number = pr_status.PR_URL.fullmatch(unit.url).groups()
        declared.append(f"$o{i}: String!, $n{i}: String!, $p{i}: Int!")
        selected.append(f"pr{i}: repository(owner: $o{i}, name: $n{i}) {{ pullRequest(number: $p{i}) {{ ...F }} }}")
        variables.update({f"o{i}": owner, f"n{i}": name, f"p{i}": int(number)})
    query = f"query({', '.join(declared)}) {{ {' '.join(selected)} }}\n{FIELDS}"
    try:
        data, errors = pr_status.graphql(query, variables)
    except pr_status.Failed as error:
        raise Unreadable(str(error)) from error
    except pr_status.Limited as error:
        raise Unreadable("GitHub's hourly GraphQL limit is used up") from error
    # a field GitHub failed to read comes back null, which would pass for "in no stack"
    if errors:
        raise Unreadable(errors[0].get("message") or "GitHub refused the query")
    for i, unit in enumerate(units):
        unit.pr = ((data.get(f"pr{i}") or {}).get("pullRequest")) or None
        if not unit.pr:
            raise Unreadable(f"{unit.url} was not read")


def base_problems(chain, trunk):
    """Each PR's head and state, and the base it should have given what is merged below it."""
    problems, wrong_base = [], False
    below, unmerged = trunk, trunk
    for unit in chain:
        pr = unit.pr
        if pr:
            if pr["headRefName"] != unit.branch:
                problems.append(f"{unit.url}: its head is '{pr['headRefName']}', not {unit.name}'s '{unit.branch}'")
            if pr["state"] == "CLOSED":
                problems.append(f"{unit.url}: closed without merging")
            base = pr["baseRefName"]
            if base not in ((below, trunk) if unit.merged else (unmerged,)):
                wrong_base = True
                why = f"based on '{base}', not '{below if unit.merged else unmerged}'"
                if not unit.merged and base == below != unmerged:
                    why = f"left on merged branch '{base}', so it would merge into that dead branch, not '{unmerged}'"
                problems.append(f"{unit.url}: {why}; {SUBMIT}")
        below = unit.branch
        if not unit.merged:
            unmerged = unit.branch
    return problems, wrong_base


def link_command(unmerged, opened, trunk):
    # `link` refuses to add a merged PR, but its list must include what the stack already holds
    held = {u.pr["stack"]["number"] for u in unmerged if u.pr["stack"]}
    listed = [u for u in opened if not u.merged or (u.pr["stack"] or {}).get("number") in held]
    # PR numbers, because a branch name would make `link` push it
    return f"run `gh stack link --base {trunk} {' '.join(str(u.pr['number']) for u in listed)}`"


def stack_problems(unmerged, trunk, link):
    """Why open PRs with the right bases still can't be merged as one stack."""
    problems = [f"{u.url}: in no stack; {link}" for u in unmerged if not u.pr["stack"]]
    stacked = [u for u in unmerged if u.pr["stack"]]
    numbers = sorted({u.pr["stack"]["number"] for u in stacked})
    if len(numbers) > 1:
        problems.append(f"the PRs are in different stacks ({', '.join(f'#{n}' for n in numbers)}); {link}")
    elif stacked and stacked[0].pr["stack"]["baseRefName"] != trunk:
        problems.append(
            f"stack #{numbers[0]} is on '{stacked[0].pr['stack']['baseRefName']}', not '{trunk}'; ask the engineer "
            f"to unstack it, then {link}"
        )
    positions = [(u.pr["stackEntry"] or {}).get("position") or 0 for u in stacked]
    if len(numbers) == 1 and any(low >= high for low, high in zip(positions, positions[1:])):
        problems.append(f"the stack's order isn't stack.txt's, bottom first; {link}")
    return problems


def examine(units, order, trunk):
    """(problems, number of PRs read) for the units in stack order."""
    problems = []
    stack_all = f"`unit-worktree.py <run> stack {trunk}"
    if not order:
        every = " ".join(f"{u.name}={u.branch}" for u in units.values())
        problems.append(
            f"stack.txt is missing or empty, so this stack was never made; run {stack_all} {every}` with every unit, "
            "bottom first (this is state.md's order, so check it); it adopts branches that already exist"
        )
        order = list(units)
    else:
        # no ready-made list here: state.md's order would put a unit added mid-run on top, wherever it belongs
        problems += [
            f"{u.url}: unit {u.name} isn't in stack.txt; if it belongs on top, run `unit-worktree.py <run> stack-add "
            f"{u.name} {u.branch}`, else {stack_all} <unit>=<branch>...` with every unit, bottom first"
            for u in units.values()
            if u.url and u.name not in order
        ]
    chain = [units.get(name) or Unit(name, name, "") for name in order]
    while chain and not chain[-1].url:
        chain.pop()
    opened = [u for u in chain if u.url]
    if not opened:
        return (problems if any(u.url for u in units.values()) else []), 0
    problems += [f"unit {u.name} has no PR, but a unit above it does" for u in chain if not u.url]
    read_prs(opened)
    repos = {u.url.rsplit("/", 2)[0].lower() for u in opened}
    if len(repos) > 1:
        problems.append(f"the PRs are in different repositories: {', '.join(u.url for u in opened)}")
    found, wrong_base = base_problems(chain, trunk)
    problems += found
    # merged PRs need no stack: gh-stack starts a new one once every PR in the old one has merged
    unmerged = [u for u in opened if not u.merged]
    if len(unmerged) > 1 and not wrong_base and len(repos) == 1:
        problems += stack_problems(unmerged, trunk, link_command(unmerged, opened, trunk))
    return problems, len(opened)


def check(run_dir):
    run_dir = Path(os.path.realpath(run_dir))
    values = read_env_file(run_dir / "team.env")
    if values.get("MODE") != "stack":
        raise Refusal(f"{run_dir.name} isn't a stack run (no MODE=stack in team.env)")
    trunk = values.get("BASE_BRANCH", "")
    if not trunk:
        raise Refusal("team.env has no BASE_BRANCH")
    result = Result()
    result.approved, result.unapproved = stack_fallback.resolve(run_dir, values)
    try:
        result.problems, result.checked = examine(read_units(run_dir), read_order(run_dir), trunk)
    except Unreadable as error:
        result.unreadable = pr_status.clean(f"can't check the stack: {error}")
    return result


def main(argv):
    if len(argv) != 1 or not argv[0] or not Path(argv[0], "state.md").is_file():
        print(__doc__.strip(), file=sys.stderr)
        return USAGE
    try:
        result = check(argv[0])
    except Refusal as refusal:
        print(f"stack-check.py: {refusal}", file=sys.stderr)
        return USAGE
    if result.unreadable:
        print(result.unreadable)
        return 1
    if result.approved:
        for line in [result.approved, *result.lines()]:
            print(pr_status.clean(line))
        return 0
    if result.problems:
        for line in result.lines():
            print(pr_status.clean(line))
        return 1
    print(f"ok: {result.checked} PR(s) form a real stack" if result.checked else "ok: no PR yet, nothing to check")
    return 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main(sys.argv[1:]))
