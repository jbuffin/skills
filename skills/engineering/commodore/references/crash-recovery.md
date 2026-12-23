# Recovering after a crash

A crash takes your session's background tasks and Monitors, and may take teammates. It doesn't change what the run was doing, and every rule in SKILL.md still holds: autopilot mode decides how you ask a question, and a denied action stays denied. Before you repeat a push, a PR, a comment or a posted review, check with `git` or `gh` whether it already happened.

## Which case

Read the run's `state.md`, when there is one, and take the first case that fits:

1. **No run directory, or `state.md` holds only the empty template.** The mission isn't settled. Go on settling it in the conversation, and ask again any question that was open.
2. **`result: partial`, with inbox items or open questions under `## Autopilot calls` or `## Inbox questions` that aren't marked applied.** With `feedback status` `open`, only that round's own items and questions count. The run is stopped: see [Stopped partial](#stopped-partial).
3. **Finished**, as [the mission section](../SKILL.md#the-mission-before-phase-1) defines it. It stays finished: launch nothing, arm nothing, say so and stop.
4. **Otherwise**, [recover](#recover).

## Stopped partial

When the engineer typed `/commodore resume <run-name>`, the [Resume steps](../SKILL.md#autopilot-mode) apply in full. The rest of this section is for a conversation resumed by Admiral's note or by the harness.

For each recorded item that isn't marked applied, follow the [Resume steps](../SKILL.md#autopilot-mode), with one change: a question whose item has no answer yet (`admiral-io.py answer` exits 3, and `<inbox dir>/<id>.json` exists) stays as it is, and isn't asked again. A call marked `open: re-run fleet-acceptance.py` has no item: see [Resuming an autopilot stop](fleet-acceptance.md#resuming-an-autopilot-stop).

A question recorded with no item (`ADMIRAL_INBOX` unset) is still open: say so. When the run can go on (an answer applied, or a risk acceptance now `accepted`), replace the `result: partial` line as Resume step 5 says, and [recover](#recover). Otherwise end the turn.

## Recover

Do the six steps in order.

### 1. Read

Read `state.md`, the current phase of the mission's file, and the harness references SKILL.md has you read on every resume. You're done when you can name the phase and each unit's next step.

### 2. Compare with live state

Check each unit's branch and worktree (`git -C <worktree> status --porcelain` shows uncommitted work), its open PR and CI (`gh pr view`), and who is live: `admiral crew list --json` inside an Admiral ship, otherwise what "Who is live" in `references/harness-<HARNESS>.md` says, with agent-teammates' reference of the same name for how to read a status. The live value wins: fix `state.md`. Inside an Admiral ship, also run `python3 <teammates>/drivers/admiral/status.py <run>` once before step 3: it saves the report of a finished read-only Codex or Copilot boat.

A listing that fails says nothing about who is gone. Get one that succeeds before you close or relaunch a teammate: `close-teammate.py` records `closed` even when it couldn't list.

### 3. Settle every open teammate

Open teammates are the names whose last row in `teammates.tsv` isn't `closed`, those under `## Live teammates` in `state.md`, and the crew boats Admiral's note names, all together. An in-process subagent died with the session. A name whose last row is `closed` is only removed from `state.md`, unless its work is missing: then it's unfinished and gone.

A report and marker for a teammate's latest tasking (`reports/<name>.md` and `reports/<name>.done`, newer than its last row in `teammates.tsv`) is a `DONE`, live or not. Check the files yourself, because the watchdog doesn't repeat a `DONE` it has printed. Unless `state.md` shows you acted on the report, run `verify-report.py`, make any check the harness reference asks for, and act on it. [Uncommitted files of another writer](#uncommitted-files-of-another-writer) may excuse a `FAIL`; on any other `unverified`, it's unfinished. Inside an Admiral ship, when you accept a reading role's report and can't tell that its `crew-access.py` check ran, tell the engineer in the final report that the step had no access check.

Give every other teammate, and each unfinished one, the first line that fits:

- **Not needed:** run `python3 <teammates>/close-teammate.py <run> <name>`.
- **Working, with no report yet:** keep it, and never launch a second for the same job.
- **Waiting on a prompt or a question** (inside Admiral, `needs_you` in `admiral crew list --json`): keep it, and handle it as agent-teammates' `BLOCKED` event says.
- **Able to take a job** (live with an unverified report, or its turn ended with none, which inside Admiral is `idle`; outside Admiral also `retired`, or a `done` Codex or Copilot one): [re-task it](#re-task-or-relaunch).
- **Gone** (`stopped`, `failed`, missing, or an anchored boat): [relaunch it](#relaunch).

Once you've acted on a finished teammate's report and it isn't live, close it too, unless a fix round may still come for it. In that case, leave it open outside Admiral when it's `retired` or `done`, so `retask.py` can resume it. Inside Admiral, close it and [relaunch](#relaunch) it only when the fix round comes.

#### Uncommitted files of another writer

In a shared worktree, accept a finished teammate's report when the only `FAIL` is `worktree … has N uncommitted files` and every one of those files belongs to the interrupted writer. Record that in `state.md`. A proof that ran on another HEAD, or with uncommitted files, or a file you can't attribute, means the teammate is unfinished.

#### Re-task or relaunch

Write a [job file](../SKILL.md#re-task-job-files) with the `FAIL` lines, or saying it stopped without a report; for a writer, add that it reviews the uncommitted diff first. Send it the way the re-tasking paragraph under "Launch, re-task, close" in agent-teammates' `SKILL.md` and the teammate's harness reference say (`retask.py` for a `retired` Claude one). A live teammate is never replaced. Relaunch a `retired` or `done` one only when the re-task fails and it still isn't live.

#### Relaunch

1. Close the old teammate with `close-teammate.py`, so the watchdog doesn't report it `GONE`.
2. Name the replacement `<old name>-cr2`, then `-cr3`. It never reuses the old name.
3. Write `<run>/prompts/<new name>.md`: a copy of the original brief, with the name and its report, marker and evidence paths changed. Write `<new name>.proof` from the profile's commands, as for any launch. Don't copy the old one.
4. Launch with `launch-teammate.py`, with the same role, crew member (`--member`), harness and model as before. A reading role always gets `--read-only`. Inside an Admiral ship it becomes a crew boat. Then run `crew-access.py` for a reading role, as [Launching teammates](../SKILL.md#launching-teammates) says.

**A writer** continues in the same worktree. Its brief also gives the latest job file (`<run>/prompts/<old name>.job-<n>.md`), when there is one, and says: your predecessor was cut off mid-job, so review the uncommitted diff before you build on it. You never stash, reset or discard that work. The usual proofs still gate it.

**A reviewer, security reviewer or fix checker** stays in the running review round. A brief checker or triager is relaunched plainly; `cards-draft.py` gets the replacement triager's report.

At most two writers work at once, plus the steward; the rest wait. A crew boat launch that fails is reported, with no subagent fallback. Outside a ship, the harness reference decides.

### 4. Restart the waits

Every background task and Monitor from before is gone, unless a live check shows otherwise. When any teammate is live, arm the watchdog the way "Run the watchdog" in agent-teammates' `references/harness-<HARNESS>.md` says. Restart the CI wait, with the command on the `ship:` line, for each unit still waiting on CI.

### 5. Ask open questions again

Ask again any engineer question that was open in the session when it died. A question item already in the inbox stays open: check it as on any wake, and don't publish it again.

### 6. Record and carry on

Add to `## Decisions and assumptions` in `state.md` when the session was lost and which teammates you kept, accepted, re-tasked, relaunched or dropped. Update `## Live teammates`. Then carry on with the phase from step 1. A review round that `rounds.tsv` already counts is never counted again: launch any reviewer or fix checker of that round with no row in `teammates.tsv`, without `review-round.py`.
