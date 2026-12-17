# Teammates on Copilot CLI

Read this when the run's `HARNESS` is `copilot`, or a teammate is locked to `copilot` (`HARNESS_<ROLE>`). This harness declares `LIVE_MESSAGING=0` and `SEND=script` in `scripts/drivers/copilot/driver.env`: a teammate works one turn at a time, and you give it new work by running `retask.py`, not by sending a message to a live session. Inside an Admiral ship every teammate is a live crew boat instead ("Inside an Admiral ship").

Read [Security caveats](#security-caveats) before you launch anyone. commodore's `references/harness-copilot.md` covers the default models, the capability rule and fix rounds.

## What a teammate is

A teammate is a background `copilot -p` run in its own process group, with a fixed `--session-id`. `launch-teammate.py` starts the run and returns right away. When the turn ends, copilot exits and `status` reports the session `done`. The session stays in `~/.copilot/session-state/<session-id>/`, and `retask.py` continues it by running `copilot -p` again with the same `--session-id`.

- There is no live messaging. A turn takes no input mid-turn.
- The coordinator is the only thing that wakes a finished teammate, with `retask.py`.
- There is no advisor. `team-preflight.py` prints `ADVISOR n/a (copilot)`, and Copilot teammates aren't told to use a custom agent through `task` as a stand-in. They write `none` under `## Advisor consults`.
- There are no viewer panes. `VIEWER` is ignored.

## Setting up a run

1. Create the run from inside Copilot CLI: `python3 <team>/team-init.py <run-name> <repo>`. Detection sees `COPILOT_CLI=1` and writes the settings in [Settings in `team.env`](#settings-in-teamenv). A shell that also sets `CLAUDECODE=1` (Copilot passes its parent's environment through) makes detection print both harnesses, and `team-init.py` stops with "more than one harness detected". Start Copilot from a shell with `CLAUDECODE` unset.
2. Change a model only when the engineer names one `copilot --model` accepts.
3. Run `python3 <teammates>/drivers/copilot/preflight.py <team-dir>`. It runs two headless turns and fails when `copilot` isn't on `PATH` or either turn fails:
   - a read-only turn on `MODEL_REVIEWER` (else `MODEL_IMPLEMENTER`, else `MODEL`), which fails when it exits non-zero or prints nothing;
   - a writer turn on `MODEL_IMPLEMENTER` (else the read-only turn's model), with the writer permission flags and the run's script directories, which fails when it can't run `evidence.py` in a throwaway git dir. The `FAIL` line shows the proof log's last lines, or with no log Copilot's reply and the path guard (a dir missing from `--add-dir`) as one possible cause. This turn runs only when the read-only one passed. It uses no `EFFORT_<ROLE>`, so a bad effort still passes here.

   A bad model name fails with copilot's own message. Allow up to 240 s for the two turns.
4. Copilot uses the engineer's existing sign-in. Have them sign in before the run. A Windows session over key-auth SSH can't reach that sign-in (it has no Credential Manager): there, have the engineer store a fine-grained PAT with only the **Copilot Requests** permission as `agent-team/copilot/github-token` with secret-store, or set `COPILOT_GITHUB_TOKEN`; the driver passes the stored token to every turn.

## Settings in `team.env`

`team-init.py` writes a Copilot `team.env` with these lines.

| Setting | Value | Meaning |
| --- | --- | --- |
| `HARNESS` | `copilot` | selects `scripts/drivers/copilot` and this reference |
| `MODEL` | `claude-sonnet-5.5` | the model for a launch with none of `--model`, `--role` and `--member` |
| `REQUIRE_ROLE` | `1` | every launch passes `--role`, `--member` or `--model` |
| `MODEL_<ROLE>` | per role | the model for `--role <role>` (commodore's reference has the table) |
| `EFFORT_<ROLE>` | empty | the reasoning effort for `--role <role>`, passed as `--reasoning-effort <effort>` on launch and resume only when set, because some models reject the flag. `send` reuses the effort recorded at launch, so a later `EFFORT_<ROLE>` edit doesn't affect a session that's already launched. The value is any value `copilot --help` lists for `--reasoning-effort`. An unknown value reaches copilot, and launch then exits 1 within a second. The driver refuses only a malformed value, with exit 5 |
| `VIEWER` | `none` | Copilot teammates have no viewer panes |

Keep `MODEL` set: without it `team_env.py` falls back to the Claude alias `sonnet`, which Copilot rejects.

## Permissions per role

The flag set is chosen from `--read-only`, not from `--role`. Every run, launch and resume alike, gets `--no-ask-user`, `-s`, `--session-id <id>` and `--add-dir <team-dir>`, plus `--model <model>` and `--reasoning-effort <effort>` when set. The shell tool in `--available-tools` is `bash`, or `powershell` on Windows, where Copilot has no `bash` tool; the `shell(...)` patterns are the same on both.

| Teammate | Flags | What it can do |
| --- | --- | --- |
| launched with `--read-only` (reviewer, security reviewer, brief checker, triager, fix checker) | `--available-tools bash view glob grep`, `--deny-tool=write`, and `--allow-tool` for `shell(git log)`, `shell(git show)`, `shell(git diff)`, `shell(git status)`, `shell(gh pr view)`, `shell(gh pr diff)`, `shell(gh issue view)` | reads files and runs the allowed commands. Copilot's write tool is gone and other shell commands are refused, but see [Security caveats](#security-caveats) |
| any other (implementer, test writer, target steward, scribe) | `--add-dir` for each skill script directory (see the list below), `--available-tools bash view edit create glob grep`, `--allow-all-tools`, and `--deny-tool` for `shell(git push:*)`, `shell(gh pr merge:*)`, `shell(gh pr create:*)`, `shell(gh api:*)`, `shell(gh issue:*)` | runs any command as the engineer, except the five denied prefixes. Also writes the added script directories |

What these flags need in order to work, checked on Copilot CLI 1.0.95 (the script directories on 1.0.96):

- `--add-dir <team-dir>` on every run. Under `--no-ask-user`, Copilot refuses reads and writes outside the working directory unless the directory is added, even with `--allow-all-tools`. Without it, no teammate can read its brief or write its report.
- `--add-dir` for each skill script directory, on every writer run (launch and resume). The scripts a writer calls (`evidence.py`, `secret-run.py`, `push-branch.py`) live outside its working directory and the team directory. The path guard refuses them even with `--allow-all-tools`, and an `--allow-tool 'shell(<script>:*)'` doesn't help either. Without the directories, every `evidence.py` call is denied and `verify-report.py` reports `verdict: unverified`. Read-only runs get none of them. The directories are:
  - the agent-teammates `scripts` directory, resolved from the driver's own location;
  - `PREFLIGHT_SCRIPTS` and `TEAM_SCRIPTS` from the run's `team.env`, each only when its value is an absolute path to an existing directory. The driver reads the literal `KEY=value` line as data, so a quoted value, a `~` or a `$VAR` is skipped without a warning, and `secret-run.py` or `push-branch.py` is then denied later. `team-init.py` writes plain absolute paths.

  Copilot takes several `--add-dir` flags in one run. The driver skips a directory whose path string it has already added.
- The `:*` suffix on the writer denies. Without it, three-token denies such as `shell(gh pr merge)` never match, and `gh pr merge` and `gh pr create` reach GitHub. The read-only allows match with arguments as written.
- `-s`, so stdout is the final message only.

Put every prompt and message file in the team directory. A file anywhere else is outside the teammate's added directories, so the teammate can't read it. A read-only teammate then says so in its final message, the driver saves that as its report, and the watchdog prints `DONE` for a job that never ran.

## How a read-only teammate reports

A read-only teammate can't write its report, so the contract's "write the report, then the marker" doesn't apply to it. Its launch and re-task prompts tell it that its final message is its report. When its run exits 0 with a non-empty final message, the driver writes `<team-dir>/reports/<name>.md`, then `<team-dir>/reports/<name>.done`. A run that fails or ends with no message gets neither, so the watchdog reports it `BLOCKED`.

Give a read-only Copilot role no `.proof` file. It can't run `evidence.py`, so `verify-report.py` would never pass it. Still run `verify-report.py` on its `DONE`: with no proof it checks that the report and marker are from this tasking. Writers write their own report, marker and evidence.

## Security caveats

The Copilot permission flags are guardrails against mistakes, not a sandbox. Copilot's OS sandbox is [#49](https://github.com/jbuffin/skills/issues/49). Say these plainly to the engineer before an unattended run:

- **Writers run as the engineer.** `--allow-all-tools` lets a writer run any command. The five denies stop only those exact command prefixes: other spellings (`git -C . push`, `git -c k=v push`, `env git push`, a script that calls git), `curl` with `gh auth token`, and `gh` commands nobody listed (`gh pr review`, `gh pr comment`, `gh release create`) all get through. Keep any credential a writer must not use out of its environment.
- **A writer can write the skill script directories.** It needs them added to run `evidence.py`, and the same `--add-dir` lets it edit `evidence.py`, `verify-report.py`, `secret-run.py` and `push-branch.py`. Those are the installed skill's scripts, shared by every run on the machine and by the coordinator's own `verify-report.py`, so an edited `evidence.py` forges proof for later runs too. A writer can also point `PREFLIGHT_SCRIPTS` or `TEAM_SCRIPTS` in `team.env` at any directory, `/` included, and its next resume adds it. It can edit the driver itself. All of this was already possible under `--allow-all-tools`. Keeping the scripts read-only to a writer waits on #49; [#81](https://github.com/jbuffin/skills/issues/81) lists the options.
- **A read-only teammate can write any path.** `git log`, `git show` and `git diff` accept `--output=<file>`, and the read-only allowlist allows them with any arguments. Copilot's path guard doesn't constrain an allowed shell command's arguments, so it can write any path the engineer can write. In effect it can run code as the engineer, for example through `team.env`, `<workdir>/.git/config` (which `verify-report.py` runs git against) or shell startup files. `--deny-tool=write` removes only Copilot's own write tool. Verified on Copilot CLI 1.0.95 (#78).
- **Run read-only Copilot teammates only on trusted input**, not on another person's PR or outside issue text, until Copilot's OS sandbox lands (#49). Hostile text in the teammate's context can make it write anywhere.
- **Every teammate can write the team directory**, a writer through `--add-dir <team-dir>` and a read-only teammate through `--output`. A forged state file (`<team-dir>/copilot-<session-id>`, which `send` re-reads on every re-task) with `ro=0` resumes a read-only teammate with the writer flags, and a forged `pid` or `pgid` redirects `close-teammate.py`. Code written to `team.env` runs in every coordinator script.
- **Windows is less checked.** Nobody has checked whether the writer denies (`shell(git push:*)`, `shell(gh pr merge:*)` and the rest) match commands run through the `powershell` tool. Treat them as unproven there. Copilot's own parser refuses `git log --output=<file>` there; that is observed parser behavior (Copilot CLI 1.0.120), not a guard to rely on.

A report that's surprising stays unverified until `teammate-tail.py` shows the turn that produced it.

## Launch, re-task, close

Launch and close as in `SKILL.md`. `launch` and `send` wait up to 1 s and exit 1 if copilot has already exited non-zero. A launch the CLI rejects later still returns 0, and only the watchdog's `BLOCKED` shows it.

To give a teammate its next job:

1. Write the job to a file in the team directory, with the file-writing tool.
2. Run `python3 <teammates>/retask.py <team-dir> <name> <message-file>`.

`retask.py` resumes the session with the same `--session-id` and the flags its state file records, and resets the watchdog clock. Don't run `retasked.py` after it. `send` waits up to `COPILOT_SEND_WAIT` seconds (default 60) for the previous turn to exit, then refuses with exit 1 and records nothing. Wait and run it again.

A teammate that is stuck mid-turn can't be nudged; see the `STALL` row in [`SKILL.md`](../SKILL.md#watch). When you paste the teammate contract into a brief, follow [the contract's note](../SKILL.md#the-teammate-contract) for `LIVE_MESSAGING=0`.

## Run the watchdog

Run the watchdog in its bounded mode only, as one bare call between jobs, and again whenever it returns while anyone is live:

```bash
python3 <teammates>/watch-teammates.py --until-event <max-min> <team-dir>
```

It polls once a minute and exits 0 right after the poll that printed an event, or prints `WATCH timeout <max-min>` after `<max-min>` polls with none. Pass an explicit long timeout on the call itself, and pick `<max-min>` (in minutes) comfortably under it, so the call isn't cut off. The Copilot shell tool's default timeout is unverified. Rerun it after each exit. Seen markers persist in `<team-dir>/.watch-seen` and the `BLOCKED` counts in `<team-dir>/.watch-state`, so a rerun repeats no `DONE` and doesn't reset the two-in-a-row rule. The events are the ones in `SKILL.md`. `DONE` can arrive before `status` reads `done`, so check `status` before you re-task.

Each poll reads `python3 <teammates>/drivers/copilot/status.py <team-dir>`, which prints one line per session: `<session-id> - <state> <last-activity>`.

| State | Meaning |
| --- | --- |
| `working` | its run's process is alive |
| `done` | its run exited, however it ended |
| `stopped` | `close-teammate.py` stopped it |

Liveness comes from the pid and process group in the state file, not from Copilot's `inuse.*.lock` files, which a stop leaves behind. Last activity is the mtime of the session's `events.jsonl`, or the re-task time if that's later. `STALL` fires when a `working` session's last activity is `STALL_MIN` minutes old.

## What the engineer sees

There's no dashboard and no attaching. To see who is live, run `python3 <teammates>/drivers/copilot/status.py <team-dir>`. To see what a teammate is doing, run `python3 <teammates>/teammate-tail.py <team-dir> <name> [n]`, which prints its transcript path and its last `TOOL` and `SAID` lines from `events.jsonl`. The text is the teammate's own, unescaped.

## Where sessions live

Each session is `~/.copilot/session-state/<session-id>/`, with its `events.jsonl`. The driver's own files are in the team directory: `copilot-<session-id>` (name, workdir, model, effort, ro, pid, pgid, started, resumed, stopped as `key=value` lines) and `copilot-<session-id>.out`, `.err` and `.rc` from the last run. Closing keeps all of them, and so does stopping: `stop` ends the run's process group and never touches the session directory. Copilot CLI 1.0.95 has no command that deletes a session: `copilot sessions --help` lists only `import`.

## Inside an Admiral ship

With `ADMIRAL_SHIP` set (caller's environment or `team.env`), the admiral driver replaces `drivers/copilot` for every teammate, under `ADMIRAL_AUTOPILOT=1` too. This section replaces what the rest of this page says about `copilot -p` runs.

- **Teammates are crew boats.** A teammate is a live interactive Copilot in a tmux window of the ship (`admiral crew launch --harness copilot`), and `retask.py` re-tasks it by typing into it (`admiral crew send`). The `LIVE_MESSAGING=1` lines of the teammate contract apply to it. Admiral appends the prompt as `--interactive=<prompt>`. The launch passes the flags that `copilot --help` lists for the interactive command, as `--arg` values: `--no-ask-user`; for a writer `--allow-all-tools`, `--available-tools bash view edit create glob grep` and the five `--deny-tool` values from "Permissions per role", or for a `--read-only` teammate `--available-tools bash view glob grep`, `--deny-tool=write` and an `--allow-tool` for each read command; `--reasoning-effort` when the role has an effort; one `--add-dir` each for the team directory, the scripts directory and `PREFLIGHT_SCRIPTS`/`TEAM_SCRIPTS` when set; and `--model <model>` last. There is no `-p`, `-s`, `--session-id`, `--resume` or `--trust-folder`. On Windows, `bash` in these lists is `powershell`.
- **Windows under autopilot.** Under `ADMIRAL_AUTOPILOT=1` Admiral refuses `powershell` as an `--available-tools` value, so every Copilot boat launch, writers included, fails with Admiral's message. Report it, and keep the tool list as it is.
- **No `AGENT_TEAM_SECRET_BACKEND` on a boat.** Admiral has no way to set a crew boat's environment and `copilot` has no flag for one, so a copilot boat launches as before even when `team.env` records a secret backend. Outside a ship, copilot teammates get it in the supervisor's environment as `AGENT_TEAM_SECRET_BACKEND` on every launch and re-task.
- **Read-only boats** can't write their report: each `status` poll (`watch-teammates.py`) saves the closing message of a boat's finished turn to `<team-dir>/reports/<name>.md` and creates the marker. Under `ADMIRAL_AUTOPILOT=1` Admiral refuses `--allow-tool`, so a read-only Copilot launch fails with Admiral's message: report it.
- **Settle folder trust once per dock, before the run.** Copilot's interactive folder trust comes from `trustedFolders` in `$COPILOT_HOME/config.json` (default `~/.copilot/config.json`; see `copilot help config`). Run the dock's `copilot` in the repository and trust the folder. A boat at the trust prompt never fires a hook, so the launch closes it and exits 5 after `LAUNCH_WAIT` seconds (default 90). Run `python3 <teammates>/drivers/admiral/preflight.py <team-dir>` once before launching: it WARNs when no `trustedFolders` entry is the repository root or an ancestor. Commodore's `team-preflight.py` runs `drivers/copilot/preflight.py` and not this one.
- **Hooks are unconfirmed.** Admiral loads Copilot's hooks from `--plugin-dir`, and its own source says that is unconfirmed against a real Copilot (`bundle.go:106-107`). If they don't load, no boat ever fires a hook and every Copilot boat launch exits 5 after `LAUNCH_WAIT`. Report that rather than retrying.
- **Unallowed URLs.** `-p` denied a URL that wasn't allowed. A crew boat prompts instead and shows as `needs_you`, which the watchdog reports as BLOCKED. This driver adds no URL allows; board the boat with `admiral attach <ship> <crew>` and answer, or re-task it around the URL.
- **Unallowed tools, read-only boats.** `-p` refused a tool outside the `--allow-tool` list. A read-only boat prompts for it instead and shows as `needs_you`. Refuse the prompt (`admiral attach <ship> <crew>`), or re-task the boat around the command. Never approve it: an approval lets a read-only boat do more than its launch allowed.
- **A missing dock** fails the launch with Admiral's exit 1 and its message (`fleet <f> has no copilot dock`). Report it.
- **Watching.** An idle boat after its job shows `idle`, which `watch-teammates.py` reports as BLOCKED, and it may report STALL as well; DONE comes from the marker, never from the state.
- **Reading output.** `teammate-tail.py` can't render a crew boat's transcript (Copilot's tail hard-codes `~/.copilot`). It prints the transcript path Admiral recorded and its last `<n>` lines raw, each cut to 300 characters. Admiral records the path only after the first turn ends, so before that it exits 3.
- **Boarding.** `admiral attach <ship> <crew>` opens the boat's window. Board a BLOCKED boat before re-tasking it: the typed pointer ends with Enter, which could answer a prompt it is waiting on.

## Closing

Close teammates with `close-teammate.py`. It sends `TERM`, then `KILL`, to the run's process group, and keeps the session directory. Never do these instead:

- delete a session by hand, by removing `~/.copilot/session-state/<session-id>` or anything in it: the driver reads the session's `events.jsonl` for status and `teammate-tail.py`, and `retask.py` resumes it;
- kill copilot by hand: no `closed` row is written, so `retask.py` still resumes the session;
- relaunch a teammate with `--allow-all`, `--yolo`, `--allow-all-paths`, `--allow-all-tools` on a read-only role, or a wider allowlist to get past a denial: stop and ask instead;
- open the session interactively with `copilot --resume=<session-id>`: the teammate's next turn would pick up your input.

## Fallback when a launch fails

- Exit `2` (`NO_BG`, Windows only: your shell's sandbox won't let the teammate outlive it) comes from `launch-teammate.py`, or from `retask.py` when it sends new work. Run the same command again outside the sandbox, through your harness's own approval. Don't run the teammate as an in-process subagent.
- Exit `5` means the launch was refused. When the message says a session is already running under that name, close it or pick another name. Otherwise fix what the message names and launch again.
- Exit `1` means copilot isn't on `PATH`, or it exited non-zero within 1 s. Retry once. If it fails again, stop and ask the engineer, attaching `<team-dir>/copilot-<session-id>.err`.
