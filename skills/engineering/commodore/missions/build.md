---
name: build
pick-me-when: The engineer points at a spec, an issue, a design doc or a free-text request.
source-of-truth: The spec, issue, design doc or free-text request the work is built from.
task-force: [brief-checker, test-writer, implementer, reviewer, fix-checker, security-reviewer, target-steward, scribe]
builder: implementer
checker: reviewer
stop-rule: The stop rule the run's profile records, observed on the target it names.
delivery: By mode, one PR, a gh stack, or fixes to an existing PR.
---

# The build mission

The build mission turns a spec, an issue, a design doc or a free-text request into delivered work: planned into units, each built, reviewed and evaluated on the real target. Its task force is the roles in the Phase 2 table below.

Read this file before phase 1 in [`SKILL.md`](../SKILL.md). Phase 1 runs all six steps and picks the mode below. Then run Phase 2 and Phase 3 from this file.

## Autopilot mode

In autopilot mode ([Autopilot mode](../SKILL.md#autopilot-mode)), plan (phase 1 steps 1–4), draft the allow rules, among them one for `python3 <team>/pr-ready.py` (and in stack mode `python3 <team>/stack-check.py`), and list the secrets (step 5.1). Add none for `gh pr ready`: in autopilot, Admiral's guard decides it. No merge is ever run. Phase 1 doesn't stop for the decision batch: take the recommended default of every low-stakes call, record it, and run to the end. The advise call decides what is low-stakes: when it rates every call high-stakes (outside Admiral, or a judge that can't answer), the build still stops after phase 1. The defaults cover the allow rules this skill itself lists; a rule the run invents is a call. A missing Keychain secret, a security stop, a product or scope call or a stack fallback (always high-stakes, [SKILL.md](../SKILL.md#autopilot-mode)) and "no security role skill" still stop the run with a question item, and the run resumes as [Autopilot mode](../SKILL.md#autopilot-mode) says (Resume). Pushes and marking ready are never asked about.

## Mode, sized to the work

In every build run, with autopilot off, phase 1 also drafts allow rules for `python3 <team>/pr-ready.py <run>`, in stack mode `python3 <team>/stack-check.py <run>`, and a prefix rule for `gh pr ready`, approved in the decision batch, so an unattended run doesn't stall on a prompt at Phase 3 step 4. The PR's URL isn't known until step 6 records it, after the engineer has left, so a literal `gh pr ready <url>` rule can't be installed in time.

| The work | Mode | Delivery |
| --- | --- | --- |
| One unit | single unit | one worktree, one PR (draft while the run works on it, ready at the end) |
| The engineer asked for stacked PRs. Several phases or passes, or related issues worked in order where each builds on the last. Inside Admiral, a slice: a launch that names two or more issues is always built as one gh stack, even when the issues don't build on each other | stack | one worktree per unit, a gh stack of PRs (draft while the run works on them, ready at the end) |
| Several issues that don't build on each other, outside Admiral (inside it they are a slice: stack), and the engineer didn't ask for a stack | independent units | one worktree and one PR each |
| Fixes to an existing PR: the [PR-feedback mission](pr-feedback.md)'s delivery, or a PR the engineer explicitly asked to build on | existing PR | one worktree on its branch, no new PR |

Pick the mode in phase 1 and say which one and why in the decision batch. A saved memory, a copied profile or a past run never overrides the engineer's request for a stack. If the work turns out bigger or smaller than it looked, change it and tell the engineer. Leaving a stack the engineer asked for, or a slice's, takes the [stack fallback](../references/modes.md#the-stack-fallback). The chosen mode's section of [`modes.md`](../references/modes.md) has its worktree commands and procedure.

## Phase 2: work, unit by unit

The workflow is fixed, but the task force changes with the work. Pick each unit's team from this table, and give each role its section of [`roles.md`](../references/roles.md).

| Role | Does | Use when |
| --- | --- | --- |
| Brief checker | verifies every claim in a brief against the source of truth | always |
| Test writer | writes the unit's failing tests (or checks, for non-code work) from the source of truth | the behavior can be pinned by tests or scripted checks |
| Implementer | builds the unit, then stays alive to fix its own findings | always |
| Reviewer | reviews the diff against the source of truth in round 1 | always |
| Fix checker | in round 2, confirms the fix-job items landed and reports what the fixes broke, over the fix range only | a fix round ran |
| Security reviewer | reviews the same diff for security vulnerabilities only, in round 1 | the run has a security role skill (without one, the engineer approved skipping it in the decision batch) |
| Target steward | owns the target for the whole run, does a light check each unit and full evaluations on target-evaluation's cadence | the work runs somewhere a user would touch it |
| Scribe | PR bodies, round-cap PR comments, notes | unless the run is tiny |

Every re-task of a live teammate follows the re-tasking paragraph under "Launch, re-task, close" in agent-teammates' `SKILL.md`: a fix round, a steward request, a CI fix, a late finding sent back to the implementer. A fix check's result is never one of these: it never goes back to the implementer. That paragraph picks between `python3 <teammates>/retask.py` and `python3 <teammates>/retasked.py` for the teammate's harness (the registry's column 6; the run's unless its member is locked). Write the new job to its [job file](../SKILL.md#re-task-job-files) first.

For each unit, record its progress with `python3 <team>/state-set.py` (see [The run directory and the state file](../SKILL.md#the-run-directory-and-the-state-file)): when it starts, `state-set.py <run> mode --set "current unit=<unit>"` and `state-set.py <run> units --set <unit> status=building`, then its row's `status` as it moves through `review`, `shipping` and `closed`. Steps 4, 6 and 7 pair that move with the other fields set at the same time, in one `--set` call per section.

1. Write the brief, following [Briefs](../SKILL.md#briefs) in SKILL.md. Done when the brief checker reports no contradicted or unsourced claims.
2. The test writer goes red. Its tests all fail, and for the right reason.
3. The implementer goes green. Its suites and lint pass, the work is committed in the unit's worktree, and its proof verifies. Once it commits, start the next unit's test writer, as long as the next unit's source doesn't depend on this unit's review.
4. Review round 1 and evaluation run in parallel. First run `python3 <team>/review-round.py <run> <unit>`; it starts round 1 and names the reviewers to launch.
   - Run each reading role's access check after its launch, as [Launching teammates](../SKILL.md#launching-teammates) says.
   - A fresh reviewer, launched `--read-only --role reviewer`, reviews the diff with its role skills, or its fallback when it has none.
   - A fresh security reviewer, launched `--read-only --role security-reviewer`, runs its role skills. Its brief gives the profile's security settings and the exact range to review: `<unit base>...HEAD`, where the unit base is the previous unit's branch, or the base branch for the first unit and in other modes. It's the unit's only security review.
   - The steward does the light check, and a full evaluation when target-evaluation's cadence calls for one (each unit counts as one change).
   - Record the reviewed SHA with the move to review, `state-set.py <run> units --set <unit> "reviewed SHA=<sha>" status=review`, and add each non-blocking finding to the findings table, one row per call, `state-set.py <run> findings --add <id> unit=<unit> severity=<severity> 'finding=<one line>'`. When the fix round resolves some, set their `status` to `fixed` in one call, `state-set.py <run> findings --set <id> status=fixed --set <id> status=fixed …`.

   Done when every report is in: the reviewer's, the security reviewer's when the run has one, and the light check's. If neither reviewer reported a blocking finding and the light check passed, go to step 6.
5. Run one fix round, then the fix check, which is review round 2, the last. Merge both reviewers' blocking findings into one numbered list, label each with its source (reviewer / security), and write it to the [job file](../SKILL.md#re-task-job-files) the Phase 2 rule points to. Re-task the unit's implementer with that file, the way the re-tasking paragraph in agent-teammates' `SKILL.md` says (`retask.py` or `retasked.py`).
   - When fixes conflict, the security fix wins, and you record the decision in `state.md`.
   - The implementer may also fix trivial non-blocking findings in the same job. Trivial means a few lines inside the unit's own files with no other change in behavior. Its report lists which non-blocking findings it fixed.
   - Then run `python3 <team>/review-round.py <run> <unit>`, which starts round 2, a fix check, and launch one fresh fix checker, `--read-only --role fix-checker`, named `<unit>-fix-checker`, on the fix range only: `<reviewed SHA>..HEAD`. Its brief is its contract in [`roles.md`](../references/roles.md#fix-checker), the fix job file and the range: add no questions, lists or things to investigate. On a Codex run its shell can't run `gh`, so put the fix job and anything else it needs in the run directory. If `team.env` has no `MODEL_FIX_CHECKER`, add it before launching, the way [`roles.md`](../references/roles.md#models) says. No security reviewer runs in round 2; the fix checker checks that the security items were fixed. The steward re-checks anything user-visible.
   - If launching the fix checker exits 2 (`NO_BG`), retry the launch once. If it exits 2 again, don't run the fix checker as an in-process subagent: it would have no separate read-only session. Tell the engineer, skip the fix check, set every fix-job item to `status=human`, and note in `state.md` that round 2 didn't run.
   - Never start a round 3. When `review-round.py` exits 1, launch no more reviewers or fix checkers for the unit, however the last round went.
   - Never re-task the implementer for a fix-check result, and never carry one into a later unit as a carry-forward check.
   - Done when round 2's report (the fix check's), or the skip above, and the light check are in. Anything left goes to a human: a fix-job item not fixed or fixed only partly, anything the fixes introduced (a HIGH blocks; a MEDIUM or LOW doesn't, but still goes to a human), and a failing light check. Add each to the findings table with `status=human` (or set existing rows' `status` to `human`, all in one call, `state-set.py <run> findings --set <id> status=human --set <id> status=human …`) and list them in the round-cap PR comment, HIGH findings first. The fix checker's "seen in passing" notes are the exception: add each as a row with `status=open`, `state-set.py <run> findings --add <id> unit=<unit> 'finding=<one line>'` with no severity, which starts there, never `human`, because a `human` row goes to a human in the round-cap comment and a note never blocks. Don't post a round-cap comment for notes alone; the final report lists the `open` rows.
6. Ship the way the mode says. The scribe writes the PR body first, and when the review left anything for a human, the round-cap PR comment listing it, posted once the PR exists. When the source of truth is an issue, the brief tells the scribe how the PR body names it, because only a closing keyword closes the issue on merge: the PR that completes the issue says `Closes #<n>` (`Closes <owner>/<repo>#<n>` for another repo). In single-unit mode that's the PR, and in stack mode the top PR, since it merges last. Every other PR says `Part of #<n>`. In a slice, this replaces the stack rule above: every child issue is closed by exactly one PR in the stack: the PR whose unit completes it says `Closes <ref>`, and every other PR touching it says `Part of <ref>`. A PR may close several children. No child is closed by two PRs. In independent-units mode every PR says `Part of #<n>`, and the final report tells the engineer to close the issue once all of them merge. When the run covers only part of the issue, every PR says `Part of #<n>`. Then push: in single-unit and independent-units modes run `python3 <team>/push-branch.py <run> <branch>` and open a draft PR; in stack mode run `gh stack submit --auto` (with an approved [stack fallback](../references/modes.md#the-stack-fallback), push plain branches as it says), and start every PR based on another unit's branch with its [How to merge](../references/modes.md#how-to-merge) section; in existing-PR mode run `python3 <team>/push-branch.py <run> <branch>` for the PR's branch. Record the PR with the move to shipping, `state-set.py <run> units --set <unit> PR=<url> status=shipping`. In stack mode, from the second PR on, run `python3 <team>/stack-check.py <run>` after every submit; a failure stops the next unit until it's [repaired](../references/modes.md#keeping-it-a-real-stack). Run `python3 <team>/watch-ci.py <run> <branch>` in the background; it exits non-zero on red. Red CI gets fixed before anything builds on the unit.
7. Close the unit once CI is green. Set the unit's trace rows in one call, `state-set.py <run> trace --set <criterion> status=<done|partial|blocked> 'evidence=<…>' --set <criterion> status=<done|partial|blocked> 'evidence=<…>' …`, and the unit's `head` to the shipped SHA and its `status` to `closed` in another, `state-set.py <run> units --set <unit> "head=<sha>" status=closed`; then run `python3 <team>/crew-access.py <run>` before closing anyone (a closed teammate is no longer reported) and take the summary's `Crew:` line from its output, then close the unit's teammates and send the engineer the unit summary. Close the implementer last, because until then a finding from the reviewer, the security reviewer, the target or CI goes back to it. A fix check's results don't: they go to a human.

## Unit summary to the engineer

```text
Unit N: <unit> (<PR or branch>, <state>)
Built: <one line>   Tests: <counts>   Target (<option used>): <light check passed/failed; full eval yes/no>
Crew: <each of the unit's teammates: harness, and inside a ship its access in Admiral's words (Read-only, Writes, Unknown), a flagged one marked | harness only outside a ship>
Advisor: <on | on, none by design for <roles> | none by design | off for <roles>: <reason> | n/a (<harness>)>
Review: round k of 2, <fixed / left for human, HIGH first>
Security: <fixed / left for human / none / not reviewed: no security role skill>   Non-blocking: <n recorded>
Proof: <verify-report verdict>   Criteria closed: <ids from the trace>
CI: <green / red / running>
Not checked: <what nobody ran or looked at, and why | nothing>
Assumptions taken: <list | none>
Questions for you: <batched, with recommendation | none>
Next: <unit, role>
```

## Phase 3: finish

The run ends when the stop rule is observed on the target it names. Opening the last PR doesn't end it.

1. The steward's full evaluation confirms the stop rule. Record when it happened and which target option it ran on.
2. Pass the completion gate. Every check has to hold before you call the run done.
   - The stop rule was observed on the target it names. On a fallback, it holds only if the engineer accepted that fallback.
   - Every row in the acceptance trace has a result and evidence: a test, a scenario, or a report path.
   - Every PR or other deliverable exists, and its branch matches what `worktrees.tsv` and `state.md` say.
   - Every claim in a PR body traces to a verified report.
   - In a stack run, `python3 <team>/stack-check.py <run>` exits 0. A `stack fallback:` line from it is said plainly in the report's `why` and the final report.
   - Every unit's last verify-report verdict is `verified`, and CI is green, or each exception is named.
   - Every PR's state is read together, once, with `python3 <team>/pr-status.py <url>...` in the background, never one PR at a time. Judge by the lines: exit 0 only means every PR was read. It is not a second CI wait: the `ship:` line's command stays that.
   - Every gap, carry-forward check and thing not checked is listed.
   - Every gated action that wasn't approved is still pending, not done. Nothing is merged; merging is the engineer's.
   - In a slice, every child issue is named with `Closes` by exactly one PR body in the stack: a child that no PR body closes, or that two do, fails this check, and the child is named in the report's `why` and in the final report.

   If any check fails, the run is partial. Say exactly which checks failed.
3. Close every teammate, stop the watchdog and the CI watchers, and leave the target in the agreed state. List every worktree from `worktrees.tsv` with its branch and whether it's clean. Remove them only when the engineer says so.
4. Leave the delivery the way the ground rules say. Every PR whose review left anything for a human has its round-cap comment. Then mark ready every PR the run opened whose unit and lower stack units are closed, autopilot or not, a PR with `human` findings included (its round-cap comment is where the human review starts), as [Marking ready](../SKILL.md#marking-ready) says. The other PRs stay draft, and an existing PR the run didn't open is left as found.
5. Write the final report, after handling the crew note proposals ([Crew note proposals](../SKILL.md#crew-note-proposals)): units and PRs, the kept and dropped proposals, the ad hoc members the run made (the `## Ad hoc members` section of `state.md`, each with its path; the engineer can keep one by moving it up out of `ad-hoc/` and dropping `ad-hoc` and `ad-hoc-run`, edit it, or drop it; inside Admiral, keep it in Admiral or by hand), "no security review: no security role skill" when the run had no security reviewer, the findings table's `open` and `human` rows, when and where the stop rule was observed, the acceptance trace with evidence, what wasn't checked, misses (where one of your briefs or decisions was wrong), open questions, carry-forward checks, approvals pending, and the next safe action. End it with a `result:` line: `done` only when the gate passed, otherwise `partial` and why. [Ending a run](../SKILL.md#ending-a-run) writes it into `state.md` and publishes the Admiral report; the run can also end `failed`.
6. Lessons go to the repo's own docs, as a proposed edit for the engineer to accept, whenever the run tripped over a missing or wrong instruction there.
