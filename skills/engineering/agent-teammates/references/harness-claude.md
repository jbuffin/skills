# Teammates on Claude Code

Read this when the run's `HARNESS` is `claude` (the default when `team.env` has no `HARNESS` line), or a teammate is locked to `claude` (`HARNESS_<ROLE>`). Outside an Admiral ship this harness declares `LIVE_MESSAGING=1` and `SEND=tool` in `scripts/drivers/claude/driver.env`: a live teammate takes new work by message, and sending is a tool call, not a script. Inside one the admiral driver declares `SEND=script`: re-task with `retask.py` ("Inside an Admiral ship"). The operations and exit codes every driver follows are in `scripts/drivers/CONTRACT.md`.

## What a teammate is

A teammate is a full Claude Code session started in the background with `claude --bg`. It runs under Claude Code's background daemon, so it keeps going when a terminal closes or the laptop sleeps, and the engineer can watch it from any terminal.

## Claude defaults and Claude-only settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `MODEL` | sonnet | the model for a launch with none of `--model`, `--role` and `--member` |
| `ADVISOR` | opus | the built-in advisor model; `none` turns it off. A teammate whose model is in the same family (`opus`, `sonnet`, `haiku` or `fable`, matched case-insensitively as a substring) launches without `--advisor`: it has none by design. Otherwise the advisor has to rank at or above the teammate's model, and a Fable model accepts only `fable`, so no setting gives a Fable teammate an advisor: with `ADVISOR=fable` it has none by design, and with any other `ADVISOR` except `none` it gets `ADVISOR OFF`. A refused pairing starts without the advisor and no error. An unrecognized family on either side keeps the flag |
| `PERMISSION_MODE` | auto | the teammates' permission mode |
| `VIEWER` | none | `cmux` or `tmux` opens a pane per teammate running `claude attach <id>`. cmux is macOS-only and needs `CMUX_WORKSPACE` and `CMUX_SURFACE` from `cmux identify`. tmux opens panes only when the lead runs inside tmux (`$TMUX` set). Otherwise teammates run without panes. Windows takes only `none`: preflight fails on `cmux` or `tmux`, and a launch opens no pane. Ignored inside an Admiral ship |

An in-process agent launched without a model runs on whatever model the coordinator uses.

## Send new work

To give a live teammate new work, send it with the SendMessage tool, `to: <name>`, because the session name is the address. Then run `python3 <teammates>/retasked.py <team-dir> <name>` so the watchdog stops counting the old marker.

Teammates have to run in the same permission class as the coordinator (`PERMISSION_MODE` in `team.env`). Otherwise the message sits waiting for the engineer's approval in that session.

For a single teammate, a SendMessage with `notify_when_idle: true` gives you a one-time notice the next time it goes idle, with no polling.

## A retired teammate

Under memory pressure the daemon retires idle `--bg` sessions: `claude agents --json` (active sessions only) stops listing them, and `claude agents --json --all` still lists them with state `done`. A session only `--all` lists in another state (`stopped`, `failed`) is reported as that state, and `retask.py` doesn't resume it. The watchdog then reports `GONE <name> <id> retired`, even after a fresh `.done` marker. Re-task it with `retask.py <team-dir> <name> <message-file>`: it looks up the session's full `sessionId` in the `claude agents --json --all` row whose `id` is the recorded short id, and resumes it with `claude --bg --resume <sessionId> <prompt>` in its workdir, with no other flag: any flag makes claude start a copy instead of continuing the session, and the session keeps its saved options (name, model, advisor, permission mode). `--resume` with the short id starts a new session instead, and still exits 0. So the resume exits 0 and `retask.py` records the re-task only once the plain `claude agents --json` lists the short id again under the teammate's name (waiting up to `RESUME_WAIT` seconds, default 30, polled every `RESUME_POLL`, default 2). A failed resume exits non-zero and records nothing: no or several `--all` rows for the id, no `sessionId`, a session that doesn't come back live, or one that comes back under another name. When the resume started a different session, it stops that stray with `claude stop`; if the stop fails, it says the stray is still running and must be stopped by hand. `RESUME_WAIT` and `RESUME_POLL` must be non-negative numbers, or the resume exits 5 naming the variable. When the resume brings back the original id but the listing doesn't confirm it in time (or lists it under another name), it stops nothing, says the original may still be running, and exits 1 with nothing recorded. Then check `claude agents --json`: if the teammate is live, re-task it the normal way (SendMessage, then `retasked.py`) instead of running `retask.py` again. `status` can't tell a retired session from a killed one: both leave a `done` row in `--all`, and nothing in the row tells them apart. Before re-tasking a `GONE ... retired` teammate you didn't expect to be retired, check that you didn't stop it yourself. A teammate that isn't `retired` still gets exit 4 and the SendMessage instruction, because resuming a running session starts a copy. `claude --help` doesn't say `--resume` keeps the original flags, so the resume passes them all again.

## Run the watchdog

Keep the watchdog running for as long as any teammate is live. Pick how by checking your own tool list and environment:

- **`Monitor` is in your tool list**, whichever shell tool you have: run `python3 <teammates>/watch-teammates.py --stream <team-dir>` under it with a 30-minute deadline (the default is 5). Re-arm it each time it reports expiry while someone is live. `--stream` never exits, so only Monitor can deliver its events. If the command fails to start under Monitor (an error, not an expiry), use the bounded `--until-event` mode below.
- **No `Monitor`:** run `python3 <teammates>/watch-teammates.py --until-event 25 <team-dir>` with the shell tool's `run_in_background`. It exits on the first event, or with `WATCH timeout 25`. Run it again after each exit while someone is live.
- **No `Monitor`, and background tasks are off** (`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS`): make one foreground `--until-event <max-min>` call between jobs, with `<max-min>` 9 or less and a 10-minute tool timeout. Tell the engineer that events reach you only when the call returns.

Git Bash isn't required: without it Windows has no Monitor, and the bounded `--until-event` run covers it.

Every minute it reads `claude agents --json` (inside an Admiral ship, `admiral crew list --json`), the markers and each teammate's transcript mtime (inside an Admiral ship, the boat's `last_activity`).

## What the engineer sees

`claude agents` is the dashboard, and it works in any terminal (Space to peek, Enter to attach). `claude attach <id>` opens one teammate.

`claude logs <id>` prints raw terminal frames that cost thousands of tokens to read. Run `teammate-tail.py` first, and read `claude logs <id>` only when you need to see an open prompt (a BLOCKED teammate).

## Inside an Admiral ship

With `ADMIRAL_SHIP` set (caller's environment or `team.env`), the admiral driver replaces `drivers/claude` for launch, send, status and stop. `SKILL_PREFIX`, `has-skill`, `list-skills` and `advisor-probe` still come from the Claude driver. The crew boats run Claude Code in tmux windows of the ship, not under `claude --bg`, so this reference's `claude agents`, `claude attach`, `claude logs`, `claude stop`, SendMessage and `notify_when_idle` lines don't apply. Admiral must be main at 992f678 or later: `launch` exits 5 and `preflight` prints FAIL on 0.3.0, which has no `--arg`.

- **Launch.** Model, advisor (unless the teammate's model is in the same family as `ADVISOR`), permission mode and the `--read-only` edit denies reach `admiral crew launch` as `--arg` values; `--role` is passed as Admiral's `--role` and `--member` as Admiral's `--member`; with `--member` and no `--model`, no `--model` or `--advisor` is sent. The session id is the crew name. The launch returns after the boat's first hook (`last_activity` set), waiting up to `LAUNCH_WAIT` seconds (default 90, polled every `LAUNCH_POLL`, default 2; both from `team.env` or the environment, and `team.env` wins; `LAUNCH_WAIT` must be whole seconds and `LAUNCH_POLL` a non-negative number, or the launch exits 5 naming the variable before it calls `crew launch`). A boat that exits first is closed and exits 1. Exit 5 means: the name is in use; an invalid name or role (lowercase letters and digits with `-` inside, not first) or crew member (Admiral's slug rule: not last either, 64 characters at most); Admiral without `--member` in its `crew launch` usage; Admiral older than main at 992f678, with no `--arg`; Admiral rejected the call; there is no ship; no hook within `LAUNCH_WAIT`; or `HARNESS=admiral` (admiral is a host driver, so set `HARNESS` to the harness and `ADMIRAL_SHIP` to the ship). Exit 1 is any other refusal, with Admiral's message, such as an unknown member, a lock that differs from `--harness`, or a model set both by the member and by the launch or the dock.
- **No `AGENT_TEAM_SECRET_BACKEND` on a boat.** `admiral crew launch` has no way to set a boat's environment and refuses `--arg --settings` for a claude boat, so it launches without the value even when `team.env` records a secret backend. A teammate that needs it runs outside the ship, where the launch passes `--settings '{"env":{"AGENT_TEAM_SECRET_BACKEND":"<name>"}}'` to `claude --bg`, because a `--bg` teammate takes the daemon's environment, not the launcher's.
- **Send.** `retask.py` types a pointer to the message file into the boat with `admiral crew send`, which ends with Enter. Board a BLOCKED boat with `admiral attach <ship> <crew>` before re-tasking it: the Enter may answer a prompt it is waiting on. An anchored boat can't take the message (exit 1): launch a new teammate.
- **Watch.** `watch-teammates.py` reads `admiral crew list --json`: underway is working, needs you and an idle boat (`idle`) are blocked, anchored is stopped and a boat missing from the list is missing. A boat that needs you waits on a prompt, so read it with `admiral attach <ship> <crew>`.
- **Read output.** `teammate-tail.py` reads the transcript path Admiral records at the boat's first hook. Before that it exits 3 and says no transcript is recorded.
- **Close.** `close-teammate.py` runs `admiral crew close`. Never close a boat this run didn't launch.
- **Autopilot** (`ADMIRAL_AUTOPILOT=1`). The launch leaves out `--permission-mode` so the boat inherits the dock's, because Admiral refuses any looser mode and the default `auto` would block every launch. Admiral refuses `--disallowedTools` when the dock already sets it, so every `--read-only` launch then exits 1 with Admiral's message. Admiral also refuses `--ship` without an `ADMIRAL_SHIP` in the caller's environment, so the driver leaves it out and the ship in `team.env` alone doesn't work under autopilot.
- **Advisor and trust.** The same-family rule and `ADVISOR` pairing apply: the Claude arm leaves out `--arg --advisor --arg $ADVISOR` for a teammate whose model is in the same family as `ADVISOR`. Trust the repository once per dock: run the dock's harness in the repository, settle the folder-trust prompt, then launch. A boat at that prompt never fires a hook, so the launch closes it and exits 5 after `LAUNCH_WAIT`.
- **Where the deferred operations run.** `has-skill`, `list-skills`, `advisor-probe` and `tail`'s rendering run in the coordinator's environment. That matches the crew boats' only when both use the same dock.

## Before the first launch

Run `python3 <teammates>/drivers/claude/preflight.py <team-dir>` and settle every `FAIL` with the fix it prints. It fails when `claude` isn't logged in, when the repository isn't trusted, and, under `PERMISSION_MODE=bypassPermissions`, when the bypass disclaimer isn't accepted. It never changes Claude Code's settings itself.

- **Login.** Teammates use Claude Code's own login when it has one. Otherwise they use a `claude setup-token` token stored as `agent-team/claude/oauth-token` with run-preflight's `secret-store.py`, and `launch` hands it to the daemon. With the stored token, preflight fails while a daemon already runs; the engineer stops it, never you.
- **Config dir.** Inside an Admiral ship, on any harness, every `claude` call the driver makes runs with the `CLAUDE_CONFIG_DIR` of the ship's fleet dock (`fleets.<fleet>.claude.env` in `~/.admiral/config.json`), the one Admiral starts the ship's Claude boats with, so login and trust are checked there. A dock without one leaves `team.env`'s or the caller's. Outside a ship, `team.env`'s `CLAUDE_CONFIG_DIR` replaces one the caller exports.
- **Trust.** Worktrees inside a repository the engineer has opened in Claude Code inherit its trust, and anything else fails to launch with "Workspace not trusted".
- **Environment.** Teammates take the daemon's environment, not the launcher's: a variable set after the daemon started never reaches them.

## Closing

Close teammates with `close-teammate.py`, which runs `claude stop`. Never run `claude rm`: it also deletes any worktree it decides is safe to delete.

## Fallback when background sessions can't start

Outside an Admiral ship, if `launch-teammate.py` exits 2 (`NO_BG`, meaning background sessions aren't available or the folder isn't trusted), run the teammate as an in-process subagent. Give it:

- an explicit `model=`, set to the model the `NO_BG` message names;
- the same prompt file, the same contract and its own working directory.

Verify it with `verify-report.py … --workdir <dir>`, since it isn't in the registry. The watchdog still reports its `DONE` marker, but none of the session events.

Tell the engineer what they lose. There's no dashboard and no attaching, and the teammate ends when the coordinator's session does.

An in-process subagent inherits the coordinator's configured advisor (and applies the pairing check against its own model); it gets no `--advisor` from `ADVISOR`, and the same-family rule doesn't apply to it.
