# Modes and worktrees

Read the section for the mode you picked. Every mode works in git worktrees, one per unit, so the engineer's checkout stays untouched. `python3 <team>/unit-worktree.py` creates them and records each one in `<run>/worktrees.tsv`, and those branches are the run's own, the only ones `python3 <team>/push-branch.py` will push. The agent-teammates launch script starts each teammate in its unit's worktree and refuses anywhere inside the repository's own checkout (`REPO` in `team.env`).

Worktrees stay until the engineer says otherwise, and the final report lists them.

## Single unit

One unit, with one worktree, one branch and one PR, which ends ready.

```bash
python3 <team>/unit-worktree.py <run> new <unit> <branch> [base]
```

Phase 1 still runs, just smaller. The manifest might be five lines and the team four teammates, and the probe still runs whenever anything is gated. If the unit grows past what one reviewer can hold, split it into a stack and tell the engineer.

## Stack

Several phases, passes or layers, or several related issues worked in order where each builds on the last. Inside Admiral, a slice (a launch that names two or more issues) is always a stack, even when the issues don't build on each other; the units are yours to cut. Each phase or issue is one unit with its own worktree, and the whole thing ships as a gh stack of PRs that end ready. Read the gh-stack skill first if it's installed, or `gh stack --help`.

```bash
python3 <team>/unit-worktree.py <run> stack <base> u1=<branch> u2=<branch> u3=<branch>   # all planned units
python3 <team>/unit-worktree.py <run> stack-add <unit> <branch>                           # a unit added mid-run
```

`stack` creates each branch from the one below it, each in its own worktree, and then `gh stack init` adopts them all without moving any checkout. A branch that already exists is used as it is, fast-forwarded to its pushed copy, and refused if it's checked out in the engineer's own checkout. It records the order in `<run>/stack.txt`. `stack-add` does the same for a new unit on top.

A fix belongs to the unit that owns the change. That unit's implementer makes the fix in that unit's worktree. Running `gh stack rebase --upstack` from there updates every clean worktree above it, and `gh stack push` publishes. In a feedback round, publish only as [A clean rebase pushes without asking](../missions/pr-feedback.md#a-feedback-round) says.

Needs gh-stack 0.2.0 or later, for stack tracking shared across worktrees. Pre-flight checks it.

### How to merge

A PR whose base is another unit's branch merges into that branch, not the trunk, when someone merges it before the PR below it. So every such PR's body starts with a `## How to merge` section, and `pr-ready.py` won't mark the PR ready without one. Write it for the way the stack shipped:

- **gh stack:** merge the whole stack from its top PR with `gh stack merge <top PR> --yes --squash`. Merging this PR alone on GitHub merges it into `<branch below>`.
- **Plain branches:** 1. Merge #`<PR below>` first. 2. Wait until this PR's base shows `<trunk>` and it shows no conflict. If it conflicts, rebase it: `git fetch origin && git rebase --onto origin/<trunk> <branch below's tip> <branch> && git push --force-with-lease origin <branch>`, with the tip's full SHA written in. 3. Then merge this PR. Merged before step 1, it lands in `<branch below>`.

The final report lists the PRs in merge order and points at these sections. Never write only "merge #A, then #B".

### When gh stack can't run

When `gh stack` is missing or refused (Admiral's guard refuses every gh extension in an autopilot ship), or when you split one PR into several mid-run, ship the stack as plain branches. Push each with `python3 <team>/push-branch.py <run> <branch>` and open each PR with `--base <branch below>`. Record the fallback under decisions in `state.md` and say it in the final report. While the run is live and a lower PR squash-merges, rebase the PR above as the How to merge section says, push it with `push-branch.py`, and comment that it's ready to merge. GitHub moves its base to the trunk only when the repo deletes merged branches (`gh repo view --json deleteBranchOnMerge`). When it doesn't, step 2 tells the engineer to change the base to `<trunk>` themselves, since Admiral's guard refuses a base change.

## Independent units

Several issues that don't build on each other. Each gets one worktree and one PR from the base and goes through the same loop.

```bash
python3 <team>/unit-worktree.py <run> new <unit> <branch> [base]    # once per unit
```

## Existing PR

A PR to finish or get green. The [PR-feedback mission](../missions/pr-feedback.md) always delivers this way. There's no new PR, just one worktree on the PR's branch.

```bash
python3 <team>/unit-worktree.py <run> pr <unit> <pr-number>
```

If the branch is checked out in the engineer's own checkout, the script stops and asks them to switch off it, which they do before leaving. If it's checked out in another worktree, the script uses that worktree instead of taking the branch away from it; confirm nobody else is working there. Either way it fast-forwards the branch to the PR's head, and stops if the local branch has diverged, so nobody builds on a stale head. All units work in that one worktree, one implementer at a time.

Push to the PR's branch only through `python3 <team>/push-branch.py`, which isn't asked about. Phase 1 still drafts the allow rule it needs. In a feedback round, a rebase onto a moved base follows [A feedback round](../missions/pr-feedback.md#a-feedback-round).

To get CI green, make each unit a group of failing jobs with the same cause. The test writer reproduces each failure locally first.
