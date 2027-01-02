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

Several phases, passes or layers, or several related issues worked in order where each builds on the last. Inside Admiral, a slice (a launch that names two or more issues) is always a stack, even when the issues don't build on each other; the units are yours to cut. Each phase or issue is one unit with its own worktree, and the whole thing ships as one gh stack of PRs that end ready. In a real stack the first PR targets `BASE_BRANCH`, each later PR targets the branch below, and all the unmerged ones are in one GitHub stack on that trunk. Several PRs on one shared base are not a stack. Read the gh-stack skill first if it's installed, or `gh stack --help`.

Before either command, set `MODE=stack` and `BASE_BRANCH` in `team.env`: every stack check reads them.

```bash
python3 <team>/unit-worktree.py <run> stack <base> u1=<branch> u2=<branch> u3=<branch>   # all planned units
python3 <team>/unit-worktree.py <run> stack-add <unit> <branch>                           # a unit added mid-run
```

`stack`'s `<base>` is `BASE_BRANCH`. `stack` creates each branch from the one below it, each in its own worktree, and then `gh stack init` adopts them all without moving any checkout. A branch that already exists is used as it is, fast-forwarded to its pushed copy, and refused if it's checked out in the engineer's own checkout. It records the order in `<run>/stack.txt`. `stack-add` does the same for a new unit on top; when its `gh stack add` fails, run it again with the same unit and branch. To split one PR into several mid-run, set `MODE=stack` and `BASE_BRANCH`, then run `stack <trunk> u1=<existing branch> u2=<new branch>`. With `MODE=stack`, `new` refuses unless the [stack fallback](#the-stack-fallback) is approved.

A fix belongs to the unit that owns the change. That unit's implementer makes the fix in that unit's worktree. Running `gh stack rebase --upstack` from there updates every clean worktree above it, and `gh stack push` publishes. In a feedback round, publish only as [A clean rebase pushes without asking](../missions/pr-feedback.md#a-feedback-round) says.

Needs gh-stack 0.2.0 or later, for stack tracking shared across worktrees. Pre-flight checks it.

### Keeping it a real stack

After every `gh stack submit` from the second PR on, record the PR in `state.md`, then run `python3 <team>/stack-check.py <run>`. A failure stops the next unit until it's repaired. `pr-ready.py` runs the same check.

- A PR has the wrong base: run `gh stack submit --auto` from a stack worktree. It updates existing PRs' bases and the stack.
- The bases are right but the open PRs aren't in one stack: run the `gh stack link --base <trunk> <PR number>...` line `stack-check.py` prints. It leaves out merged PRs that `link` would refuse to add. Pass PR numbers: a branch name makes `link` push it.
- A unit with a PR isn't in `stack.txt`: if it belongs on top, run `stack-add <unit> <branch>`. Anywhere else, run `stack <trunk>` with every unit.
- `stack.txt` is missing or empty: run `stack <trunk>` with every unit.

`stack` empties `stack.txt` first, so always pass it every unit, bottom first. It adopts branches that already exist. If `gh stack init` then fails because they're already in a local stack, `stack.txt` is rebuilt all the same: run `stack-check.py` again.

`gh stack init` and `gh stack link` default to the repository's default branch, so pass `--base <trunk>` when the trunk is another branch. `unit-worktree.py stack` already does.

Admiral's guard allows `gh stack` with one of these verbs right after `stack`: `init`, `add`, `view`, `checkout`, `switch`, `up`, `down`, `top`, `bottom`, `push`, `submit`, `sync`, `rebase`, `modify`, `link`, `trunk`, `help`. It refuses `merge`, `unstack`, an unknown verb, a flag before the verb, `gh extension`, and `gh pr edit --base`.

### How to merge

A PR whose base is another unit's branch merges into that branch, not the trunk, when someone merges it before the PR below it. So every such PR's body starts with a `## How to merge` section, and `pr-ready.py` won't mark the PR ready without one. Write it for the way the stack shipped:

- **gh stack:** merge the whole stack from its top PR with `gh stack merge <top PR> --yes --squash`. Merging this PR alone on GitHub merges it into `<branch below>`.
- **Plain branches:** 1. Merge #`<PR below>` first. 2. Wait until this PR's base shows `<trunk>` and it shows no conflict. If it conflicts, rebase it: `git fetch origin && git rebase --onto origin/<trunk> <branch below's tip> <branch> && git push --force-with-lease origin <branch>`, with the tip's full SHA written in. 3. Then merge this PR. Merged before step 1, it lands in `<branch below>`.

The final report lists the PRs in merge order and points at these sections. Never write only "merge #A, then #B".

### The stack fallback

The stack fallback ships a stack run as plain branches. Take it only when `gh stack` really can't run, and only after the engineer's answer. Autopilot included, it is always a high-stakes call, never an easily undone decision the ship settles alone. A saved memory, a copied profile or a past run never overrides the engineer's request for a stack.

Record under decisions in `state.md` who asked for the stack. When the engineer asked for it (in the launch, the issue or the mission confirmation) or the run is a slice, leaving stack mode needs this same answer. When you picked stack mode yourself, you may change the mode and tell the engineer.

1. Draft a question item in the format of [A high-stakes stop](../SKILL.md#autopilot-mode) step 1: `kind` `question`, id `<run-name>-q<n>`, and a question with `id` `stack-fallback`, `multi` `false`, a `text` saying why `gh stack` can't run, and two options, `Stop and keep the stack` (`recommended`) and `Ship without a stack`.
2. Get the answer.
   - Inside Admiral (`ADMIRAL_INBOX` set): publish it as any question item ([Question items in a ship](../SKILL.md#question-items-in-a-ship), or in autopilot [A high-stakes stop](../SKILL.md#autopilot-mode)).
   - Outside Admiral: `admiral-io.py item` writes nothing there. Ask in the session with the same two options, then record both files, the drafts written with the file tool and the answer drafted as [Answered in the session](../SKILL.md#autopilot-mode) says:

     ```bash
     python3 <team>/schema-check.py <team>/../references/admiral-inbox-item.schema.json <run>/stack-fallback-item.json --into <run>/inbox
     python3 <team>/admiral-io.py answer-write <run>/inbox <run-name>-q<n> <run>/stack-fallback-answer.json
     ```

   - Autopilot outside Admiral: stop `partial`, as for any high-stakes call.
3. Only on `Ship without a stack`, add `STACK_FALLBACK=<inbox dir>/<run-name>-q<n>.json`, as an absolute path, to `team.env`. Any other answer keeps the stack.
4. Make the branches. Use the branches and worktrees `stack` or `stack-add` already made: when only `gh stack init` or `gh stack add` failed, they are there. For a unit with none, run `python3 <team>/unit-worktree.py <run> new <unit> <branch> <branch below>`. For the bottom unit that is the trunk. Above it, push the branch below with `push-branch.py` first, because `new` fetches `origin/<branch below>`.

   `stack` makes every branch at the same commit. Before work starts on a unit above the bottom, once the branch below has its commits, run `git -C <unit's worktree> rebase <branch below>`. If the branch below is rewritten after that, run `git -C <unit's worktree> rebase --onto <branch below> <its old tip>`.
5. Push each with `python3 <team>/push-branch.py <run> <branch>` and open each PR with `--base <branch below>` and its [How to merge](#how-to-merge) section. Say the departure plainly in the final report and in the report's `why`.

While the run is live and a lower PR squash-merges, rebase the PR above as the How to merge section says, push it with `push-branch.py`, and comment that it's ready to merge. GitHub moves its base to the trunk only when the repo deletes merged branches (`gh repo view --json deleteBranchOnMerge`). When it doesn't, step 2 of that section tells the engineer to change the base to `<trunk>` themselves.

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
