# Teammates on Codex

Read this when the run's `HARNESS` is `codex`, or a teammate is locked to `codex` (`HARNESS_<ROLE>`). This harness declares `LIVE_MESSAGING=0` and `SEND=script` in `scripts/drivers/codex/driver.env`: a teammate works one turn at a time, and you give it new work by running `retask.py`, not by sending a message to a live session. Inside an Admiral ship every teammate is a live crew boat instead ("Inside an Admiral ship").

## What a teammate is

A teammate is a background `codex exec` turn in its own process group. `launch-teammate.py` starts the turn and returns once codex has printed `thread.started`, not when the turn ends. When the turn ends, the teammate's process exits and `status` reports it `done`. The session (a Codex thread) stays on disk, and a later `codex exec resume <thread>` continues it with its context.

Everything else follows from that:

- There is no live messaging, and no `codex queue` or app-server. Never use either to reach a teammate.
- A turn takes no input mid-turn.
- The coordinator is the only thing that wakes a finished teammate, with `retask.py`.

## Known limits

Tell the engineer these before a Codex run, and record their answer in the run's state. Each is explained in the section it links to.

- **Writers run with the engineer's permissions.** The two `git` rules writers need run outside the sandbox, and a writer can use them to run any command ([The `~/.codex/rules` lines](#the-codexrules-lines); follow-up [#66](https://github.com/jbuffin/skills/issues/66)).
- **Read-only doesn't cover MCP servers.** A read-only teammate's files and shell are sandboxed, but the MCP servers in the engineer's Codex config still start, and their tools are offered to it ([Sandbox per role](#sandbox-per-role)).
- **A writer can replace a read-only teammate's report.** Check every read-only report against its events log before you act on it ([How a read-only teammate reports](#how-a-read-only-teammate-reports)).
- **The sandbox follows `--read-only`, not `--role`.** A reviewer launched without the flag gets a writer's sandbox, network and the `git` rules.
- **A slow start fails the launch.** The launch waits 20 seconds for `thread.started`. An MCP server that is slow to start can push past that, and the launch exits 1.
- **A re-task isn't confirmed.** `retask.py` reports success once the resumed turn is started in the background. A resume that dies at once shows up later as `BLOCKED`; read its `.err` file.
- **The preflight splits paths on whitespace.** A `REPO` or `worktrees.tsv` path with a space in it gets past the `core.hooksPath` check (it prints a `WARN`). Keep those paths free of spaces.
- **Sessions stay on disk.** Closing never deletes a rollout under `~/.codex/sessions`.

## Settings in `team.env`

`team-init.py` writes a Codex `team.env` with these lines.

| Setting | Value | Meaning |
| --- | --- | --- |
| `HARNESS` | `codex` | selects `scripts/drivers/codex` and this reference |
| `MODEL` | `gpt-6.1-sol` | the model for a launch with none of `--model`, `--role` and `--member` |
| `MODEL_<ROLE>` | per role | the model for `--role <role>` |
| `EFFORT_<ROLE>` | per role | the reasoning effort for `--role <role>`, passed as `-c model_reasoning_effort=<effort>`. Empty passes nothing |
| `VIEWER` | `none` | Codex teammates have no viewer panes |

`ADVISOR` and `PERMISSION_MODE` aren't in a Codex `team.env`. `team_env.py` still defaults `MODEL=sonnet`, `ADVISOR=opus` and `PERMISSION_MODE=auto` on every harness, so they exist in the scripts' environment, but Codex ignores all three. Never write `ADVISOR`, `PERMISSION_MODE`, `CMUX*` or `CLAUDE_CONFIG_DIR` for a Codex run. Write `MODEL` as `gpt-6.1-sol`, because a missing `MODEL` falls back to the Claude name `sonnet`, which would then reach codex.

## Sandbox per role

The sandbox is chosen from `--read-only`, not from `--role`. Commodore always passes both for a read-only role. Nothing checks that pairing: a reviewer, security reviewer, brief checker, triager or fix checker launched without `--read-only` runs as a writer, with network and the `git` rules.

| Teammate | How it runs | What it can do |
| --- | --- | --- |
| launched with `--read-only` (reviewer, security reviewer, brief checker, triager, fix checker) | read-only sandbox and `--ignore-rules`: `-s read-only` on launch, `-c sandbox_mode="read-only"` on every resume | reads files. Its shell writes no file and has no network, so no `gh`. Only `--ignore-rules` makes that true: without it, a user-level `allow` rule would run a matching command outside the sandbox. MCP servers aren't covered (below) |
| any other (implementer, test writer, target steward, scribe) | `workspace-write`, network on | writes its working directory and `<team-dir>/reports`, and reaches the network |

Because a read-only teammate's shell has no network, put any GitHub data it needs (a PR diff, issue text, comments) in files under the run directory before you launch it, and name those files in its brief. Never expect it to run `gh`.

The sandbox doesn't cover MCP servers. On codex-cli 0.162.0 the servers in `~/.codex/config.toml` (`[mcp_servers.*]`) start for every teammate, read-only ones included, and their tools are offered to it, along with a web tool (`web__run`). An MCP server runs outside the sandbox, so a tool call could reach whatever that server can: post to Slack, write to GitHub, send mail. Whether such a call goes through from a read-only turn hasn't been tested. Before a run that feeds a read-only teammate untrusted text (someone else's PR in the review mission), list the engineer's MCP servers by name and have them disable, for the run, any that can write or post, or accept the risk.

`codex exec resume` takes no `-s` and no `-C`. On launch the driver passes `-s`. On every resume it passes the same choice as `-c sandbox_mode=…`, plus `-c sandbox_workspace_write.writable_roots=[<team-dir>/reports]` for a writer, and sets the working directory itself. A re-tasked read-only teammate keeps the read-only sandbox (checked on codex-cli 0.162.0: a write in a resumed turn was refused). A re-tasked writer's `writable_roots` replaces any `writable_roots` in `config.toml`, where the launch's `--add-dir` adds to them. So a writer that needed an extra root from the config on its first turn may lose it on a re-task. That's read from codex's `-c` override rules, not tested.

`--read-only` also matters for how a teammate reports (next section), so launch every read-only role with it.

On Windows, outside an Admiral ship, the driver detects the Windows sandbox level (`windows.sandbox`) inside `codex sandbox` read-only, in the teammate's working directory, before it launches or re-tasks a read-only teammate. The sandbox flags are the same at every level. Writers aren't checked.

| Windows sandbox level | Preflight | Read-only launch or re-task |
| --- | --- | --- |
| `none` (no isolation) | `FAIL` | refused: exit 1, one line naming the fix, no turn started |
| can't be read (the detector run failed) | `FAIL`, no `windows.sandbox` fix | refused: exit 1, one line quoting the failure, no turn started |
| `unelevated` (restricted token, no job or AppContainer) | `WARN` | goes on, with a `WARN` on stderr |
| `mxc`, `elevated` | `OK` | goes on |

Over key-auth SSH, Codex's Windows sandbox may not start (seen on Codex CLI 0.175.0): the detector run fails and the level reads as unknown at each sandbox setting (`mxc`, `unelevated`, `elevated`). Run Codex leads and teammates from a console session.

To fix a refusal for level `none`, set `windows.sandbox` in Codex's `config.toml` to `mxc`, `unelevated`, or `elevated` after its one-time setup, then run the same command again. A refusal that says the detector run failed has no such fix: don't retry, and tell the engineer to run the lead from a console session.

Before you launch or re-task a read-only teammate, record the worktree's `git -C <worktree> rev-parse HEAD` and `git -C <worktree> status --short`. Run read-only turns only while no writer in that worktree is `working`. After the turn, both must match what you recorded. A change means the isolation failed: stop and ask the engineer.

## How a read-only teammate reports

A read-only teammate can't write files, so the contract's "write the report, then the marker" doesn't apply to it. Its launch prompt tells it so. Its final message is its report:

1. The driver runs the turn under a wrapper and has codex save the final message to a private file in the team directory.
2. After a completed turn that left a non-empty message, the wrapper renames that file to `<team-dir>/reports/<name>.md` and then creates `<team-dir>/reports/<name>.done`.
3. A turn that fails or ends with no message leaves no marker, so the watchdog reports it `BLOCKED` rather than `DONE`.

Never write a `.proof` for a read-only Codex role. It can't run `evidence.py`, so it could never verify. Still run `verify-report.py` on its `DONE`: with no proof it checks that the report and marker are from this tasking.

Writers write their own report, marker and evidence under `<team-dir>/reports`. That directory is writable for them, so a writer, or code a writer runs, can overwrite a read-only teammate's report and marker, and the watchdog then reports `DONE` again. A forged report reads as clean, not as surprising. So whenever a writer is live or has run since the read-only turn, check every read-only report against that teammate's own events log before you act on it: the report must match the `text` of the last `item.completed` event whose `item.type` is `agent_message` in `<team-dir>/codex-<name>.<n>.events`. That log holds every turn's `--json` events, in a place no writer's sandbox covers. In the review mission this matters most: the target steward is a writer and runs the PR's own code.

## The team directory must be private

Choose a team directory outside every path a writer can write: not `/tmp`, not `$TMPDIR` (`workspace-write` makes both writable by default), and not inside any worktree. Otherwise a writer can tamper with the driver's private files (the session state and the saved final message), and the protection above stops working. Commodore's `team-init.py` puts the run directory under `${AGENT_TEAMS_DIR:-${CLAUDE_CONFIG_DIR:-~/.claude}/teams}`, outside the source tree. Never set `AGENT_TEAMS_DIR` or `CLAUDE_CONFIG_DIR` to a path under `/tmp`, `$TMPDIR` or a worktree on Codex.

## Launch, re-task, close

Launch and close as in `SKILL.md`. On success a launch prints `launched <name> as background session <thread-id> in <workdir>`, with `(read-only)` after it for a read-only role. It exits:

- `1` when a read-only launch on Windows was refused for Windows sandbox level `none` or a failed level detector run ("Sandbox per role") or a missing working directory, or when codex printed no `thread.started` within 20 seconds. The driver stopped the process and printed the start of codex's stderr. An MCP server that is slow to start can cause this.
- `5` when the launch was refused. The message says why. Only when it reads "a live Codex session is already named …" do you close that session or pick another name. For anything else (a missing prompt file, an empty `MODEL_<ROLE>`, an invalid name), fix what the message names and launch again.

`status` and the watchdog name sessions by thread id. To find a teammate's thread id, read column 2 of its row in `<team-dir>/teammates.tsv` (the last row for that name).

To give a teammate its next job:

1. Write the job to a file, with the file-writing tool.
2. Run `python3 <teammates>/drivers/codex/status.py <team-dir>` and check that the teammate's session reads `done`. A writer touches its marker before codex exits, so `DONE` can arrive while `status` still says `working`. `send` refuses a running turn, and `retask.py` then fails with "send to … failed with exit 1; nothing recorded". When you see that, wait and run it again, unless the line above it names Windows sandbox level `none` or a failed level detector run: then don't retry ("Fallback when a launch fails").
3. Run `python3 <teammates>/retask.py <team-dir> <name> <message-file>`.

`retask.py` resumes the session with the file as its prompt, in the same sandbox, and resets the watchdog clock. It returns once the resumed turn is started in the background, without checking that the turn got going. On Windows, a read-only re-task at Windows sandbox level `none`, or when the level detector run fails, is refused the same way as a launch ("Sandbox per role"). A resume into a removed worktree fails at once: `retask.py` exits 1 and records nothing. A resume that starts and then dies (a flag a newer codex rejects) shows up as `BLOCKED` a couple of polls later; read the teammate's `.err` file then. Don't run `retasked.py` after it. It refuses a closed teammate. A read-only teammate re-tasked this way gets a fresh report and marker from its new turn.

A teammate that is stuck mid-turn can't be nudged; see the `STALL` row in [`SKILL.md`](../SKILL.md#watch). When you paste the teammate contract into a brief, follow [the contract's note](../SKILL.md#the-teammate-contract) for `LIVE_MESSAGING=0`.

## The `~/.codex/rules` lines

Codex runs a command that a user-level `allow` rule matches outside the sandbox, without asking. Writers need exactly two such rules, because a writer can't commit in a linked worktree without them: the index lock is in the main repo's `.git/worktrees/`, outside the sandbox. Put these two lines in a `.rules` file under `~/.codex/rules/` (for example `default.rules`), or under `$CODEX_HOME/rules` when `CODEX_HOME` is set. Rules are user-level; put them there, not in a project.

```text
prefix_rule(pattern=["git", "add"], decision="allow")
prefix_rule(pattern=["git", "commit"], decision="allow")
```

Say these plainly to the engineer:

- With these two rules, a Codex writer can run arbitrary commands outside the sandbox, so writers effectively run with the engineer's permissions. `git add` and `git commit` run unsandboxed, and git runs the hooks, filters and fsmonitor of whichever repository it finds from the command's working directory. A writer can create such a repository inside its own writable root (a nested repo with its own hooks, or a rewritten gitfile) and commit in it. The preflight's `core.hooksPath` check is defense in depth for tracked hooks only; it doesn't close that route. The follow-up is [#66](https://github.com/jbuffin/skills/issues/66).
- The rules apply to every Codex session on the machine, not just this run's teammates.
- Any broader `allow` rule the engineer already has (for example `["gh"]` or `["git"]`) applies to writers too, outside the sandbox. The preflight looks only at rules that cover `git add` and `git commit`, so it stays silent about a `["gh"]` rule. Before an unattended run, list every `allow` rule in `~/.codex/rules/*.rules` (and `$CODEX_HOME/rules`), have the engineer keep or remove each, and remove the `gh` rules an earlier version of this reference asked for.
- Read-only roles run with `--ignore-rules`, which also drops the engineer's `forbidden` rules for them. That's accepted.

There are no `gh` rules and none for `git push`. Pushes go through `push-branch.py`.

**Never turn the coordinator's own calls into user-level rules.** `gh`, `push-branch.py`, `retask.py`, `launch-teammate.py`, `close-teammate.py` and file writes must not become `prefix_rule` lines: every writer teammate inherits user-level rules, and would run those commands outside its sandbox. The coordinator gets them approved for its own session by the engineer, through Codex's own approval. That's unverified from inside a real Codex session. No `<teammates>` script is safe as a user-level prefix rule: each takes a `<team-dir>` argument and reads `<team-dir>/team.env`, and `watch-teammates.py` also writes into it, so a writer could run its own code through such a rule.

`python3 <teammates>/drivers/codex/preflight.py <team-dir>` (run for you by commodore's `team-preflight.py`) reads the `*.rules` files as text. It checks the two git rules, `core.hooksPath`, Codex's sandbox and the Codex login, and prints:

- A `FAIL` for a missing rule that names the command and ends with the exact `prefix_rule(…)` line to add. Add that line.
- A `FAIL` for a `decision="prompt"` rule that covers a needed command (it stops an unattended run): narrow or remove that rule, then add the two lines above. Don't change a broad `prompt` rule to `allow`: every command it covers would then run outside the sandbox. Make a rule `allow` only when it's no broader than the needed one.
- A `FAIL` for a `decision="forbidden"` rule that covers a needed command: narrow or remove that rule, then add the two lines above.
- A `WARN` when a broader `allow` rule covers `git add` or `git commit`. The needed rule counts as present. Mention it to the engineer.
- A `FAIL` when the resolved `core.hooksPath` is relative, or inside a writer-writable root: `WORKTREES_DIR`, a path in the run's `worktrees.tsv` (not `git worktree list`), or `<run>/reports` (`~/…` counts as absolute). It doesn't cover the repo's own main checkout, and it doesn't check `/tmp` or `$TMPDIR`. It gives a `WARN` when it can't check. Set `core.hooksPath` to an absolute path outside every writer-writable root, or unset it, before launching a writer. A path inside any other writer's working directory is unsafe too, including one the preflight can't see (a writer in another repo, `/tmp`, `$TMPDIR`).
- An `OK` line about writers when the rules are in place.
- On Windows, the sandbox lines report the Windows sandbox level ("Sandbox per role") and a real workspace-write run: `FAIL` for `none`, for a failed detector run (no `windows.sandbox` fix: run preflight from a console session) or for a failed writer run, `WARN` for `unelevated` (preflight still passes), else `OK` naming the level. An `unelevated` level with a failed run prints both `WARN` and `FAIL`. The next two lines are for other systems.
- An `OK` line for the sandbox when two real `codex sandbox` runs behave: a read-only run is refused its write, and a workspace-write run exits 0.
- One `FAIL` for the sandbox when either run doesn't. It names the failed run and ends with one fix: install bubblewrap (no `bwrap` on PATH and user namespaces off), add the AppArmor profile for bwrap (AppArmor restricts user namespaces; with no `bwrap` on PATH, install bubblewrap first), or else the first line of Codex's error and the [sandboxing docs](https://developers.openai.com/codex/sandboxing). Apply that fix and rerun the preflight. Leave the AppArmor restriction on.
- An `OK` line when `codex login status` succeeds, else a `FAIL` with both headless logins. Have the engineer run one of them; the preflight never logs in.

The sandbox and login checks are skipped when `codex` isn't on PATH.

The preflight reads only keyword-form `prefix_rule(pattern=…, decision=…)` lines. A rule written another way (positional arguments, or built by other code in the file) isn't seen, and the preflight fails the command it covers even though codex would allow it. Write the lines in the form above.

Don't write prefix rules for `evidence.py` or `gh api graphql`. A prefix rule matches every command that starts with it, and `evidence.py … <label> -- <command>` runs whatever follows. Writers run `evidence.py` inside their sandbox, and the coordinator does GitHub mutations itself.

## Run the watchdog

A Codex coordinator can't keep a watcher running in the background. Run the bounded mode as one bare call between jobs, and again whenever it returns while anyone is live:

```bash
python3 <teammates>/watch-teammates.py --until-event <max-min> <team-dir>
```

It polls once a minute and exits 0 right after the poll that printed an event, or prints `WATCH timeout <max-min>` after `<max-min>` polls with none. Pass an explicit long timeout on the call itself, and pick `<max-min>` (in minutes) comfortably under it, so the call isn't cut off. The Codex shell's own default limit is short and unverified; the end-to-end run used `<max-min>` 5, and each call returned within a minute or two. Rerun it after each exit. Seen markers persist in `<team-dir>/.watch-seen`, so a rerun doesn't repeat a `DONE`, and the `BLOCKED` counts, alert times and tasked-at times persist in `<team-dir>/.watch-state`, so a rerun doesn't reset the two-in-a-row rule. A re-task starts the `BLOCKED` and `STALL` repeat limit and the `BLOCKED` count over. The events are the ones in `SKILL.md`.

Each poll reads `python3 <teammates>/drivers/codex/status.py <team-dir>`, which prints one line per session: `<thread-id> - <state> <mtime>`.

| State | Meaning |
| --- | --- |
| `working` | its turn is running |
| `done` | its turn ended, however it ended: codex exits when the turn does |
| `stopped` | `close-teammate.py` stopped it mid-turn |

A teammate closed after its turn ended still reads `done`: there was nothing to stop. The registry's `closed` row is what marks it closed.

The mtime is the session's rollout file (or the events log before the rollout exists). `STALL` fires when a `working` session's mtime is `STALL_MIN` minutes old. A `done` turn with no new marker twice in a row is `BLOCKED`. With no marker the usual cause is a turn that failed or ended without a report.

For `BLOCKED`, read the raw log only after `teammate-tail.py`: `<team-dir>/codex-<name>.<n>.events` (the `--json` event log of every turn) and `<team-dir>/codex-<name>.<n>.err` (codex's stderr). Lines `ERROR rmcp` in stderr are about unauthenticated MCP servers. They don't affect the turn, but they show that the engineer's MCP servers start for every teammate (see "Sandbox per role").

## What the engineer sees

There's no dashboard and no attaching. To see who is live, run `python3 <teammates>/drivers/codex/status.py <team-dir>`. To see what a teammate is doing, run `python3 <teammates>/teammate-tail.py <team-dir> <name> [n]`, which prints its last tool calls and latest message from the events log. The watchdog's events tell the engineer the rest.

## Where sessions live

Each session's rollout is `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<timestamp>-<thread-id>.jsonl`, with `CODEX_HOME` defaulting to `~/.codex`. The driver's own files are in the team directory: `codex-<thread-id>.state` (a JSON file: name, process group, model, effort, working directory), `codex-<thread-id>.msg` (the last message `send` was given), `codex-<name>.<n>.events`, `.err` and, for a read-only role, a private `.out` that `turn.py` renames into `reports/`. `close-teammate.py` stops the turn and keeps all of them, so a closed session's rollout stays readable.

## Inside an Admiral ship

With `ADMIRAL_SHIP` set (caller's environment or `team.env`), the admiral driver replaces `drivers/codex` for every teammate, under `ADMIRAL_AUTOPILOT=1` too, except on Windows under autopilot, where a launch is refused (SKILL.md "Inside an Admiral ship"). This section replaces what the rest of this page says about `codex exec` turns.

- **Teammates are crew boats.** A teammate is a live interactive Codex in a tmux window of the ship (`admiral crew launch --harness codex`), and `retask.py` re-tasks it by typing into it (`admiral crew send`). `LIVE_MESSAGING=1` lines of the teammate contract apply to it. The launch passes these as `--arg` values: for a writer `-s workspace-write`, `-c sandbox_workspace_write.network_access=true` and `--add-dir <team-dir>/reports`, or for a `--read-only` teammate `-s read-only`; then `-m <model>`, `-c model_reasoning_effort=…` when the role has an effort, and `-a never`. There is no `exec`, `--json`, `--skip-git-repo-check`, `-C` or `--ignore-rules`.
- **`AGENT_TEAM_SECRET_BACKEND`.** When `team.env` records a secret backend (`SECRET_BACKEND=<name>`), the launch adds `-c shell_environment_policy.set.AGENT_TEAM_SECRET_BACKEND="<name>"` before `-a never`. Outside a ship, turns pass the same `-c` on `exec` and on `exec resume`, read from `team.env` again each time, because codex's default filter drops variables named like `*SECRET*`.
- **`-a never` is allowed here.** The crew boat has no one to answer an approval prompt, so it runs with approvals off inside its sandbox; a write the sandbox doesn't allow is denied without asking. This is the only approval override this driver makes. Don't add `-a`, `approval_policy` or a looser sandbox yourself to get past a denial.
- **Read-only boats.** Interactive Codex has no `--ignore-rules`, so a read-only boat still obeys the user's git allow rules, which run commands outside the sandbox. It can't write its report: each `status` poll (`watch-teammates.py`) saves the closing message of its finished turn to `<team-dir>/reports/<name>.md` and creates the marker.
- **Settle the startup prompts once per dock, before the run.** A new Codex boat stops at the folder-trust screen for the repository and at "Hooks need review" for Admiral's hooks, and neither fires a hook. The launch then closes the boat and exits 5 after `LAUNCH_WAIT` seconds (default 90). Run the dock's `codex` (the dock's `CODEX_HOME`, from `fleets.<fleet>.codex.env` in `~/.admiral/config.json`) in the repository, trust the folder, and approve the hooks. Don't pass `-c projects…trust_level` or another trust override. Run `python3 <teammates>/drivers/admiral/preflight.py <team-dir>` once before launching: it WARNs when the dock's `config.toml` lacks the repository's `trust_level = "trusted"` or any `[hooks.state]` table (the hook check looks for any hook trust, not Admiral's hooks in particular, so a dock that trusted its own hooks only passes it). Commodore's `team-preflight.py` runs `drivers/codex/preflight.py` and not this one.
- **A missing dock** fails the launch with Admiral's exit 1 and its message (`fleet <f> has no codex dock`). Report it.
- **Watching.** An idle boat after its job shows `idle`, which `watch-teammates.py` reports as BLOCKED, and it may report STALL as well; DONE comes from the marker, never from the state. An idle Codex boat may flip from `idle` back to `underway` with `last_activity` unchanged: it can read as working, so trust the marker and the `last_activity` epoch.
- **Reading output.** `teammate-tail.py` can't render a crew boat's transcript (Codex's tail needs the state file and `exec --json` events). It prints the rollout path Admiral recorded (`$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<ts>-<id>.jsonl`) and its last `<n>` lines raw, each cut to 300 characters. A finished turn is an `event_msg` whose payload type is `task_complete`. Before the boat's first hook there is no transcript and it exits 3.
- **Boarding.** `admiral attach <ship> <crew>` opens the boat's window. Board a BLOCKED boat before re-tasking it: the typed pointer ends with Enter, which could answer a prompt it is waiting on.

## Closing

Close teammates with `close-teammate.py`. It stops the turn's process group and every process below it. Limits:

- A tool process that was re-parented to pid 1 after codex exited isn't found. After closing, look for strays: run `ps -A -o pid=,ppid=,lstart=,command=` and pick processes with parent `1` that started during the teammate's turns, then run `lsof -a -p <pid> -d cwd` on each to see whether its working directory is the teammate's. Stop only the ones that no live teammate could own (check `status` first), or report them to the engineer instead.
- Never run these in place of `close-teammate.py`:
  - `codex delete`, or anything else that removes a session or its rollout;
  - killing the codex process or its group by hand: it writes no `closed` row, so `retask.py` still resumes the thread. The tool processes it started can survive, and the watchdog reports a `BLOCKED` teammate, not a closed one;
  - `codex` with `danger-full-access`, `--dangerously-bypass-approvals-and-sandbox`, `--full-auto` or an approval-policy override (`-a`, `approval_policy`) made to get past a denial or a launch failure: stop and ask instead. The one exception is the `-a never` the admiral driver gives a crew boat ("Inside an Admiral ship");
  - an interactive `codex resume <thread>`: it appends to the thread the driver resumes, and the teammate's next turn would pick up your input.

## Fallback when a launch fails

- Exit `2` (`NO_BG`, Windows only: your shell's sandbox won't let the teammate outlive it) comes from `launch-teammate.py`, or from `retask.py` when it sends new work. Codex's PowerShell tool runs each command as `pwsh -Command`, which turns any nonzero exit into `1`, so a Codex lead on Windows sees exit `1`: go by the `NO_BG:` line, not the exit code. Run the same command again outside the sandbox, through your harness's own approval. Don't run the teammate as an in-process subagent.
- Exit `5` means the launch was refused. Handle it as "Launch, re-task, close" says.
- Exit `1` naming Windows sandbox level `none` means a read-only launch or re-task was refused: don't retry or drop `--read-only`; ask the engineer to set `windows.sandbox`, then run it again. Exit `1` saying the level detector run failed means the same refusal with no setting to change: don't retry or drop `--read-only`; tell the engineer to run the lead from a console session.
- Exit `1` with "codex is not on PATH" means the CLI is missing: stop and ask the engineer to install it. Any other exit `1` means codex printed no `thread.started`. Retry the launch once. If it fails again, stop that unit and ask the engineer, attaching `<team-dir>/codex-<name>.<n>.err` (the launch output names it). Don't do the teammate's role yourself: that breaks the independence the roles exist for.
