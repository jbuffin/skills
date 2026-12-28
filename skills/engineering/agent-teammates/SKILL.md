---
name: agent-teammates
description: Run teammates as background agent sessions. Launch, re-task, watch with a watchdog, verify their proof, and close them. Use when work is handed to parallel agent sessions that run unattended, including from an orchestrating skill.
---

# Agent teammates

A teammate is a full agent session started in the background on the run's **harness**, the agent CLI the run starts in. It has its own name, model, permission mode and working directory, and it gets one prompt file. It keeps going when a terminal closes or the laptop sleeps, and the harness reference says how the engineer sees it.

The scripts in this skill are harness-neutral. Each calls the harness's **driver** (`scripts/drivers/<HARNESS>/`) for launch, status, tail, send and stop. Everything that depends on the harness is in a reference file. Read `references/harness-<HARNESS>.md`, with `HARNESS` from the run's `team.env`. With no `team.env`, or no `HARNESS` line in it, the harness is `claude`: read [`references/harness-claude.md`](references/harness-claude.md). It covers how a teammate starts, how you send it new work, how you watch it, the model and advisor settings, and the fallback when sessions can't start. A teammate can run on a different harness than the run: read `references/harness-<h>.md` for the teammate's harness `<h>` for its own contract lines (`LIVE_MESSAGING`), its model and effort settings, and how to message it (`SEND`).

Teammates run unattended, so almost everything here guards against one failure. A teammate stops and nobody notices. It ends its turn "to wait" and nothing wakes it up. Or it sits on a prompt. Or it stalls mid-turn, still "working" but doing nothing. Or it drifts off and never reports. The contract and the watchdog below cover all four.

## The team directory

This can be any directory you choose, or one an orchestrating skill gives you. It holds `prompts/<name>.md` (one per teammate), `prompts/<name>.proof` (its proof commands, when it has any), `reports/` (their output), and `teammates.tsv`, a registry the scripts keep with each teammate's name, session id, tasked-at time, viewer, working directory and harness. Every script routes a teammate to its driver by the registry's harness, so `retask.py`, `close-teammate.py`, `teammate-tail.py` and `watch-teammates.py` need no `--harness`. It can also hold two optional files.

- `team.env` holds the settings below. `HARNESS` and the script directories are written by commodore's `team-init.py`.

  | Setting | Default | Meaning |
  | --- | --- | --- |
  | `HARNESS` | claude | the run's harness; selects `scripts/drivers/<HARNESS>` and `references/harness-<HARNESS>.md` for every teammate not locked to another harness (`HARNESS_<ROLE>`) |
  | `MODEL` | the harness reference | the model for a launch with none of `--model`, `--role` and `--member` |
  | `HARNESS_<ROLE>` | unset | the harness `--role <role>` runs on, when it isn't the run's `HARNESS`; written by `crew.py cast --save` for a crew member locked to a harness. `launch-teammate.py --harness <h>` overrides it. Launch a custom-role teammate with `--harness <run harness>` when unlocked and `--harness <h>` when its member is locked |
  | `MODEL_<ROLE>` | none | the model for `--role <role>`; see "Set the model explicitly" |
  | `EFFORT_<ROLE>` | empty | the reasoning effort for `--role <role>`, on a harness that takes one; empty passes none. The reference says how the harness passes it |
  | `REQUIRE_ROLE` | unset | `1` makes every launch pass `--role`, `--member` or `--model` |
  | `ADVISOR` | the harness reference | the advisor model, where the harness has an advisor; `none` turns it off. A teammate whose model is in the same family as `ADVISOR` launches without it, by design. The reference gives the pairing rules |
  | `PERMISSION_MODE` | the harness reference | the teammates' permission mode |
  | `STALL_MIN` | 10 | the quiet minutes before STALL |
  | `VIEWER` | none | opens a viewer pane per teammate, on a harness that supports it; the reference lists the values. Ignored inside an Admiral ship |
  | `ADMIRAL_SHIP` | unset | the Admiral ship the run lives in; non-empty selects the admiral driver for every harness (see "Inside an Admiral ship"). Pin it here to keep a run on its ship across resumes; the caller's `ADMIRAL_SHIP` wins over this line |
  | `SECRET_BACKEND` | unset | the run's secret backend, as run-preflight records it in `team.env`: `keychain`, `secret-service`, `keyctl`, `systemd-creds`, `op`, `pass`, `bw`, `wincred` or `dpapi`. A launch or re-task with another value exits 5. When set, a teammate's shell sees it as `AGENT_TEAM_SECRET_BACKEND`: plain claude, codex and copilot teammates, and Admiral codex boats. The value is read from `team.env`, and no flag forwards a caller's value; a copilot teammate inherits the rest of the caller's environment as it always has. The launcher never passes on a bare `SECRET_BACKEND`; run-preflight's `references/secret-backends.md` says why, and in which order its helpers read these variables. Admiral claude and copilot boats don't get it, because `admiral crew launch` has no way to set a boat's environment; run a teammate that needs it outside the ship |
  | `REPO` | unset | the engineer's checkout, inside which no teammate starts |

- `worktrees.tsv` lists `unit branch path`, so a unit name can stand in for a directory.

`<teammates>` below is this skill's `scripts/` directory, as a resolved absolute path, with forward slashes. Run every script as `python3 <teammates>/<name>.py <args>`. On Windows, run `python` in place of `python3`. If `python` or `python3` is not found, or is the Microsoft Store stub (exit 9009, or 49 in Git Bash, with "Python was not found"), stop and tell the user to install Python 3.9+ (on Windows: `winget install Python.Python.3.13`); don't try `py -3` or another spelling.

Make every call **bare**: one command, `python3` and the script's literal absolute path, with no `;`, `&&`, pipes, `source` or shell variables. Allow rules match the literal command, and a worktree guard refuses compound lines, so `python3 $TEAM/helper.py` misses a rule written for `python3 /abs/path/helper.py`. The contract's wait loop is the one exception, and the probe checks that it runs unprompted. Write every prompt file with literal absolute paths for the same reason, because teammates copy paths from it.

## The teammate contract

Put this in every prompt file, or in a shared brief that every prompt points to. The harness's `driver.env` sets `LIVE_MESSAGING` (the driver contract is `scripts/drivers/CONTRACT.md`). When you paste the contract, keep only the variant lines for the run's `LIVE_MESSAGING` value. Inside an Admiral ship every teammate is a crew boat, so every teammate gets the `LIVE_MESSAGING=1` lines, whatever the run's value. When the preflight prints `ADVISOR n/a`, or `ADVISOR=none`, drop the advisor line and the "with an advisor" variant of the unresolved-problem line. For a teammate whose model is in the same family as `ADVISOR` (its `no advisor for <model>` line), drop them in a per-prompt contract; a shared brief keeps them, because the lines are conditional. For a read-only role, keep the read-only exception.

- Wait inside a Bash command whenever you're waiting on a build, a deploy, a token expiry or a device: `until <condition>; do sleep 30; done` with a long timeout, then carry on. Ending your turn to wait means nothing wakes you.
- Write the report, then the marker. When you're finished, write `<team-dir>/reports/<name>.md`, then create `<team-dir>/reports/<name>.done`, in that order. Every role writes both, except a read-only teammate on Codex or Copilot (`--read-only` on a teammate whose harness is `codex` or `copilot`): it can't write files, so its final message is its report, and the driver writes the report and marker after a completed turn. Then:
  - `LIVE_MESSAGING=1`: wait for messages.
  - `LIVE_MESSAGING=0`: exit. The coordinator resumes your session for the next job.
- Questions go in the report under `## Questions for the engineer`, each with options and a recommendation. Keep going on whatever doesn't depend on the answer.
- If your session has an advisor, ask it technical questions: how to do something, which approach, why something fails. It's a stronger model paired with your session, and you decide when to call it.
- Scope, product behavior, departures from the source of truth and ground-rule questions go under `## Questions for the engineer`, and so does a problem you can't move forward:
  - with an advisor: one that two advisor consults haven't moved forward; stop consulting and ask;
  - without one: a problem you can't move forward on your own; stop and ask.
- Every report has an `## Advisor consults` section with one line per advisor call: the question in brief, the advice in brief, and whether you followed it and why. Write `none` if you made no calls or have no advisor.
- New instructions:
  - `LIVE_MESSAGING=1`: they arrive as messages from the coordinator. Do them, overwrite the report, and touch the marker again.
  - `LIVE_MESSAGING=0`: they arrive when the coordinator resumes your session with the next job. Do it, overwrite the report, touch the marker again, and exit.
- Clean up only what you started, whether that's processes or files outside your directory.
- Make every call bare: one command, by its literal absolute path, with no `;`, `&&`, pipes, `source` or shell variables, so the allow rules match it. The wait loop above is the one exception.
- No proof, no done. A read-only teammate on Codex or Copilot has no proof and nothing to run. Otherwise, if `<team-dir>/prompts/<name>.proof` exists, run each proof in it as `python3 <teammates>/evidence.py <team-dir> <name> <label>`, after your last commit and again in every round. It runs the declared command and logs its output, head SHA and exit code, and the coordinator checks those logs against your HEAD. Your own summary of a run isn't evidence. Run `evidence.py` from the worktree root unless the command needs another folder: it runs the command in the shell's current directory, so a `cd` left over from an earlier call makes it fail or check the wrong folder.
- Run full test suites, type checks and builds only through `python3 <teammates>/evidence.py`: a declared proof, or an extra command as `python3 <teammates>/evidence.py <team-dir> <name> <label> -- <command>`. It runs one command at a time across the whole team, so two suites never share the machine's memory. Outside it, run only the test files you're changing.
- Keep the report short. Say what you did, the files you touched, one `commit: <sha>` line if you committed, each proof label with its result, what you didn't check and why, where you departed from the brief and why, and your start and end times (`date -u`).

## Inside an Admiral ship

When `ADMIRAL_SHIP` is non-empty, in the caller's environment or in `team.env`, the scripts use the admiral **host driver** (`scripts/drivers/admiral/`) instead of `drivers/<HARNESS>`. A teammate is then an Admiral crew boat, launched with `admiral crew launch --harness <h>` (the teammate's harness: `HARNESS`, or its lock), and Admiral decides how it is launched, messaged, watched and stopped. Every script and its arguments stay the same, and every teammate is a crew boat: writer or `--read-only`, on every harness, with or without `ADMIRAL_AUTOPILOT=1`. The one exception: on Windows under `ADMIRAL_AUTOPILOT=1`, a Codex or Copilot launch exits 1, because Admiral doesn't accept those boats under autopilot yet (jbuffin/admiral#1152); use a Claude teammate. Each harness reference has an "Inside an Admiral ship" section with its settings and limits. What changes for you:

- Re-task with `retask.py`, never SendMessage. The driver declares `SEND=script`, and `notify_when_idle` isn't available.
- Find who is live with `admiral crew list --json`, not `claude agents`. Read output with `teammate-tail.py`, not `claude logs`.
- `close-teammate.py` closes the crew boat. Board a boat with `admiral attach <ship> <crew>`.
- A read-only Codex or Copilot boat can't write its report. Each `watch-teammates.py` poll saves the newest closing message that answers its latest job as `reports/<name>.md` and creates the marker, so keep the watchdog armed.
- A launch under a name a crew boat already holds exits 5, and the launcher prints what to do next.
- `VIEWER` is ignored: Admiral is the viewer, and no pane opens.
- A crew boat's launch never exits 2 and prints no `NO_BG`, so there is no subagent fallback. A failed launch is an error to report. A headless Codex or Copilot teammate can still print `NO_BG:` on Windows (a read-only one exits 5 with it): handle that as "Fallback" says.
- Names and roles must be lowercase letters, digits and `-`; a launch with anything else exits 5.
- A crew boat's `last_activity` is null until its first hook, so a boat stuck before any hook never shows STALL, only STALE. An idle boat shows BLOCKED and may show STALL as well; DONE comes only from the marker.
- On Codex and Copilot, `teammate-tail.py` prints the transcript path and its last lines raw, each cut to 300 characters, instead of `TOOL` and `SAID` lines.
- Set `ADMIRAL_SHIP` in `team.env` to pin a run to its ship. Without it, a coordinator resumed outside the ship picks `drivers/claude`, and its crew boats read as GONE. Clear or refresh the pin once the original ship is gone: Admiral reuses a free ship name, so a stale pin can launch into, send to or close boats in another ship. The caller's `ADMIRAL_SHIP` wins over the pin, so a coordinator resumed inside a different ship ignores it.
- Board a BLOCKED boat with `admiral attach` before re-tasking it: Admiral's send ends with Enter, which may answer a pending prompt.
- A launch returns after the boat's first hook and waits up to `LAUNCH_WAIT` seconds (default 90). A boat stuck at a startup prompt (folder trust, or Codex's hook review) is closed and exits 5. Settle those prompts once per dock first; run `python3 scripts/drivers/admiral/preflight.py <team-dir>` once before launching, which FAILs on Claude's folder trust and WARNs about the Codex and Copilot prompts it can see (Commodore's `team-preflight.py` doesn't run it).
- `has-skill`, `list-skills`, `advisor-probe` and `tail`'s rendering run in the coordinator's environment, which matches the crew's only when both use the same dock.

## Launch, re-task, close

```bash
python3 <teammates>/launch-teammate.py [--read-only] [--model <model>] [--role <role>] [--member <member>] <team-dir> <name> <workdir|unit> [prompt-file]
python3 <teammates>/retasked.py <team-dir> <name>                     # after sending new work
python3 <teammates>/retask.py <team-dir> <name> <message-file>        # send new work by the driver's send (SEND=script)
python3 <teammates>/close-teammate.py <team-dir> <name>...
```

Names use letters, digits, `.`, `_` and `-`; the scripts refuse anything else.

Give each teammate only what its job needs. Launch a teammate that only reads the source (a reviewer, a brief checker, a probe that only reads) with `--read-only`. On Claude that denies the file-editing tools inside its working directory and still lets it write its report in the team directory. Bash isn't covered, so the brief still says read-only. The flag catches slips. It isn't a sandbox. On Codex the flag selects a read-only sandbox, and on Copilot it removes the write tools and limits the shell to an allowlist. On both it changes how the teammate reports, and on Codex what you check around its turn; the harness reference covers it.

Write a teammate's `prompts/<name>.proof` before launching or re-tasking it, one `<label> <command>` per line. `evidence.py` runs a declared command with the first of `zsh`, `bash` and `sh` on `PATH`; on Windows it takes the `bash` of the Git for Windows install first. So write it for `bash` when the run may be on Linux or Windows. A proof file that changes after the tasking fails verification, so a teammate can't rewrite its own proof. An exact allow rule per proof (`Bash(python3 <teammates>/evidence.py <team-dir> <name> <label>)`) approves it without approving anything else. A prefix rule on `evidence.py` would approve any command, because the `--` form runs whatever follows.

To give a live teammate new work (`LIVE_MESSAGING=1`), send it a message the way the harness reference says, addressed by the teammate's name. Then run `retasked.py` so the watchdog stops counting the old marker and restarts the BLOCKED and STALL repeat limit from the new tasked-at time. With `LIVE_MESSAGING=0`, and on any harness whose driver declares `SEND=script`, write the next job to a file and run `retask.py` instead of resuming the session yourself: it sends the job through the driver and records the re-task, so don't run `retasked.py` after it. It sends nothing on a `SEND=tool` harness and exits 4; send with the harness's tool, then run `retasked.py`. The reference also covers the permission class a teammate needs so your message isn't held for approval.

Set the model explicitly. The launcher picks it in this order: `--model <model>`; else, with `--role <role>`, `MODEL_<ROLE>` from `team.env` (the role uppercased, `-` and `.` as `_`, so `brief-checker` reads `MODEL_BRIEF_CHECKER`); else `MODEL`, whose default the harness reference gives. If `MODEL_<ROLE>` is unset or empty, the launch exits 5 and names the variable, and it never falls back to `MODEL`. With `REQUIRE_ROLE=1`, a launch with none of `--role`, `--model` and `--member` exits 5, so a forgotten flag fails loudly. `--member <member>` launches the teammate as that Admiral crew member (`admiral crew launch --member`): it satisfies `REQUIRE_ROLE=1` on its own, and with no `--model` the launch names no model and reads no `MODEL_<ROLE>` or `MODEL`, so Admiral applies the member's model or the dock's default. The launcher still picks the harness as above and Admiral refuses one that differs from the member's lock, so pass `--harness <the lock>`. It needs the admiral driver: outside an Admiral ship it exits 5 before any launch; put the member's instructions in the prompt and launch with `--role` there. Flags go in any order before the positional arguments. The launcher passes the model name through unchecked.

Give each teammate its own working directory, which is usually a git worktree. The reference says which folders are trusted.

Re-task instead of relaunching when the teammate's context is worth keeping, like an implementer fixing review findings on its own work. Relaunch fresh when independence matters (a reviewer) or the context has gone bad.

Close teammates only with `close-teammate.py`; some harness commands also delete worktrees. The reference lists what never to run in its place. A closed teammate stays closed. `retasked.py` refuses it, so launch a new one.

## What the engineer sees

The harness reference names the dashboard and the command that opens one teammate.

To read what a teammate is doing, run `python3 <teammates>/teammate-tail.py <team-dir> <name> [n]`. It prints its last tool calls and latest message as plain text from the session transcript, plus how long ago the transcript was last written. Use it before the harness's raw log, which costs thousands of tokens to read.

With `VIEWER` set, launching also opens a pane attached to the session where the harness reference says one can open. That pane is a window onto the session and nothing more. Closing it never stops the teammate, and the run doesn't depend on it.

## Watch

Keep the watchdog running for as long as any teammate is live, with the tool and mode the harness reference's "Run the watchdog" names, so its events reach you. A flag goes before `<team-dir>`.

```bash
python3 <teammates>/watch-teammates.py <team-dir>                          # exits after the first event, or 30 polls
python3 <teammates>/watch-teammates.py --until-event <max-min> <team-dir>  # the same, with your own poll cap
python3 <teammates>/watch-teammates.py --stream <team-dir>                 # never exits; only under the Monitor tool
```

The default mode exits after the first event, so run it again after each exit while someone is live. Re-arm `--stream` whenever its monitor expires. Every minute it reads the harness's session status, the markers and each teammate's session activity time, and it emits these events.

| Event | Meaning | Do |
| --- | --- | --- |
| `DONE <name>` | the marker appeared or was touched | run `python3 <teammates>/verify-report.py <team-dir> <name>`, then read the report. `verdict: unverified` means not done: re-task it with the FAIL lines as its next job, the way the re-tasking paragraph under "Launch, re-task, close" says |
| `BLOCKED <name> <id>` | its turn ended (or it's waiting on a prompt) twice in a row with no new marker | run `teammate-tail.py`, then read the harness's raw log (see the reference) only if you need to see an open prompt. A permission prompt you can't approve under the run's ground rules, or a question for the engineer, goes up. Pick only options that keep data in and permissions as they are. Otherwise, re-task it with one concrete next instruction as its next job, the way the re-tasking paragraph under "Launch, re-task, close" says |
| `STALL <name> <id> <min>` | still "working", but its transcript hasn't changed for `<min>` minutes, usually a long deliberation mid-turn | run `teammate-tail.py`. With `LIVE_MESSAGING=1`, message it one concrete next command (the exact command to run, not "what's your status?"). If it stalls again on the same step, close it and relaunch with that step spelled out. With `LIVE_MESSAGING=0` a turn takes no input, so close it with `close-teammate.py` and relaunch it fresh, with the stuck step spelled out in the new prompt |
| `STALE <name> <id> <min>` | 45, 90, … minutes since it was tasked, still working, no marker | run `teammate-tail.py`. If it's looping or off task, or you've already nudged it twice, close it and relaunch fresh with a sharper prompt |
| `GONE <name> <id> <state>` | its session stopped, failed, was retired by the daemon (`retired`) or vanished without being closed; it fires even after a fresh marker | check the report. A `retired` teammate keeps its context: re-task it with `retask.py`, which resumes the session. Relaunch the others if needed |

When a report looks untrustworthy, the brief or its proof was weak. Sharpen it and relaunch once, or take the question up. Extra reviewers and repeated relaunches only hide the doubt.

## Fallback

Inside an Admiral ship a crew boat has no fallback: report the failed launch.

If `launch-teammate.py` exits 2 or prints a `NO_BG:` line (`NO_BG`: the harness can't run a background session here; a Codex lead on Windows sees exit 1), follow the harness reference's fallback. Tell the engineer what they lose. On Codex and Copilot, `NO_BG` happens only on Windows, from `launch-teammate.py` or `retask.py`: run the same command again outside the sandbox, through your harness's own approval.

## Parallelism

Keep at most two teammates that write (edit files or commit) working at once, plus one long-lived owner of a shared target such as a device or a stage environment. Read-only teammates do not count toward the limit. The limit protects your context from too many reports and keeps writers from contending, and read-only reviewers produce the same reports whether they run in parallel or one after another. Give each exclusive resource (a device, a worktree, a test account) one long-lived owner that takes requests from you as new jobs, rather than sharing it between teammates.

The machine's memory is a shared resource too. A full test suite or type check can take several GB, so `evidence.py` holds a team-wide lock (`<team-dir>/reports/run.lock`) while its command runs, and the contract sends every full suite, type check and build through it. A teammate waiting on the lock is still working; its log's `waited:` line says for how long. Write proof commands that cap their own workers (Jest's `--maxWorkers`, for example) so one run leaves room for the engineer's other apps.
