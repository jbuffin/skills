# jasonbuffin-skills

## 3.13.0

### Minor Changes

- [#396](https://github.com/jbuffin/skills/pull/396) [`41a3154`](https://github.com/jbuffin/skills/commit/41a31541d6dfdcb9997513b8e7e005a2eebd2c4b) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore now enforces a real stack in stack mode: `unit-worktree.py new` refuses, the new `stack-check.py` verifies that each PR is based on the branch below and that the unmerged ones are one GitHub stack on the run's base branch, and `pr-ready.py` runs that check. Shipping without a stack takes the engineer's answer to a `stack-fallback` question, recorded in `STACK_FALLBACK`. With that approval, pre-flight only warns about a missing or old gh-stack.

### Patch Changes

- [#395](https://github.com/jbuffin/skills/pull/395) [`9be42b7`](https://github.com/jbuffin/skills/commit/9be42b7bbdd28f43c2c00eca2bdf6b196ea4530e) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's `mission-files.md` now describes the `<name>.shared.json` sidecar of a saved mission imported from a share repo, which `mission.py` ignores. Shared cases in `fixtures/mission-files/` pin the mission file rules for `mission.py` and Admiral's validator.

## 3.12.1

### Patch Changes

- [#393](https://github.com/jbuffin/skills/pull/393) [`cf11dcd`](https://github.com/jbuffin/skills/commit/cf11dcd6867b084461356d67d1484d9af61457e2) Thanks [@jbuffin](https://github.com/jbuffin)! - The `agent-teammates` contract now says where to run `evidence.py`: from the worktree root, unless the command needs another folder. `evidence.py` runs its command in the shell's current directory, so a teammate that had left its shell in another folder could fail a proof or check the wrong one.

## 3.12.0

### Minor Changes

- [#388](https://github.com/jbuffin/skills/pull/388) [`d1ff306`](https://github.com/jbuffin/skills/commit/d1ff306a8c968127b856e604162e9098be2755db) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore recovers a run after a lost session: it compares `state.md` with live state, accepts finished teammates' reports, re-tasks or relaunches unfinished ones over their uncommitted work, re-arms its waits and asks open questions again.

- [#390](https://github.com/jbuffin/skills/pull/390) [`aff6766`](https://github.com/jbuffin/skills/commit/aff6766919e530c7618f38b4b0d3dfd6d5ef5847) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore reads and watches a batch of PRs with `pr-status.py`: one GraphQL request per 30 PRs, and on GitHub's hourly
  limit it waits and reads again. A PR-feedback run now waits for checks with it, and a build's completion gate reads every
  PR together.

## 3.11.0

### Minor Changes

- [#386](https://github.com/jbuffin/skills/pull/386) [`aa1c59f`](https://github.com/jbuffin/skills/commit/aa1c59fa274a9303a14e283e87ddb2a191991610) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` now puts merge steps in every stacked PR. A PR whose base is another unit's branch starts its body with a `## How to merge` section, written for a gh stack or for plain stacked branches, and `pr-ready.py` won't mark it ready without one. Before, an engineer told only "merge #A, then #B" could merge an upper PR into the branch below instead of the trunk. `references/modes.md` also says how to ship a stack as plain branches when `gh stack` is missing or refused, as it is in an Admiral autopilot ship, and how to rebase after a squash merge.

### Patch Changes

- [#385](https://github.com/jbuffin/skills/pull/385) [`d5dbca5`](https://github.com/jbuffin/skills/commit/d5dbca58a85919e2f981f59e16eab7860a3a0cab) Thanks [@jbuffin](https://github.com/jbuffin)! - run-preflight: on Windows, the `bw` secret backend starts the Bitwarden CLI that npm installs as a `.cmd` shim. It runs node on the shim's script, so a service name never passes through cmd.exe. The `op` and `bw` CLIs are now looked up only in the absolute folders on `PATH`, never in the working directory.

- [#383](https://github.com/jbuffin/skills/pull/383) [`6f5795c`](https://github.com/jbuffin/skills/commit/6f5795c50b5f88d35b6e2b4e9b9aa13b9ca4f6ca) Thanks [@jbuffin](https://github.com/jbuffin)! - The Codex preflight on Windows now treats a `core.hooksPath` like `C:\hooks` as an absolute path. It called every Windows path relative, so it never checked whether a writer could write to the hooks folder.
  
  The Copilot driver treats an absolute `PREFLIGHT_SCRIPTS` or `TEAM_SCRIPTS` in `team.env` the same way. On Windows it dropped them, so a writer never got that folder.

- [#383](https://github.com/jbuffin/skills/pull/383) [`6f5795c`](https://github.com/jbuffin/skills/commit/6f5795c50b5f88d35b6e2b4e9b9aa13b9ca4f6ca) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, a Copilot launch that fails at once no longer stops with a sharing error and leaves its `.err`, `.out` and `.rc` files in the team folder. It waits for the turn's supervisor to let go of them.

- [#383](https://github.com/jbuffin/skills/pull/383) [`6f5795c`](https://github.com/jbuffin/skills/commit/6f5795c50b5f88d35b6e2b4e9b9aa13b9ca4f6ca) Thanks [@jbuffin](https://github.com/jbuffin)! - `evidence.py` on Windows on Arm now finds Git's own bash when `git.exe` sits in Git for Windows' `clangarm64\bin` folder, and in its `clang64\bin` and `mingw32\bin` folders. It reported "no shell to run the proof" there before, so a declared proof never ran.

- [#383](https://github.com/jbuffin/skills/pull/383) [`6f5795c`](https://github.com/jbuffin/skills/commit/6f5795c50b5f88d35b6e2b4e9b9aa13b9ca4f6ca) Thanks [@jbuffin](https://github.com/jbuffin)! - `run-preflight` on Windows now reads and rewrites the settings file (including the `SECRET_BACKEND` record it appends) and reads the CI workflow file in `ci-branch-check.py` as UTF-8. It used the system's ANSI code page before, so a non-ASCII character in a settings or workflow file was misread or failed the branch check.

## 3.10.0

### Minor Changes

- [#357](https://github.com/jbuffin/skills/pull/357) [`7b91a78`](https://github.com/jbuffin/skills/commit/7b91a7828063202af39cd16caf494e9ee291585a) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: a Claude Code lead now works on Windows (outside an Admiral ship, with Claude Code 2.1.257 or later and `VIEWER=none`) and runs the watchdog without the Monitor tool when it has none. Inside an Admiral ship on Windows, teammates run as crew boats against `admiral.exe`, read-only Codex and Copilot ones report from their transcripts, paths work in either slash style, and Codex and Copilot teammates are refused under `ADMIRAL_AUTOPILOT=1` until Admiral accepts them.

- [#362](https://github.com/jbuffin/skills/pull/362) [`037b44e`](https://github.com/jbuffin/skills/commit/037b44ecf286346390e0cc3bf56a16afa9902024) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, `agent-teammates`' Codex driver now reads its Windows sandbox level (`windows.sandbox`). Preflight fails when there is none, warns on `unelevated`, and names `mxc` or `elevated`. A `--read-only` launch or re-task is refused when there is no sandbox, with a line naming the fix, and warns on `unelevated`. The sandbox flags are unchanged, and macOS and Linux behave as before.

- [#363](https://github.com/jbuffin/skills/pull/363) [`da747ab`](https://github.com/jbuffin/skills/commit/da747abefe74b14e71b301b619f2ab0622dbe5f8) Thanks [@jbuffin](https://github.com/jbuffin)! - commodore: reports each teammate's harness and, inside an Admiral ship, its access in Admiral's words, through the new `scripts/crew-access.py`. Access comes from `admiral crew list --json`, never from the role or `--read-only`; outside a ship the report shows the harness only. After launching a reading role in a ship, the coordinator runs it. A reviewer, security reviewer, brief checker, triager or fix checker launched as a writer doesn't count as a review: the coordinator closes it and launches it once more `--read-only`, and if that one is flagged too, the build mission sends the unit's review to a human. The build unit summary gains a `Crew:` line.

- [#340](https://github.com/jbuffin/skills/pull/340) [`ec301fb`](https://github.com/jbuffin/skills/commit/ec301fb6116f0b5e3e56a962c904fa0a3b499f94) Thanks [@jbuffin](https://github.com/jbuffin)! - commodore: inside an Admiral ship, a run that uses Copilot or Codex reads the fleet's risk acceptance (`admiral risks`, through the new `scripts/fleet-acceptance.py`) instead of asking about Copilot's sandbox every time. With the risks accepted it doesn't ask; without acceptance it stops before launching anyone and points at Admiral's Accept sheet; under autopilot the run ends `partial`, and `/commodore resume` checks the acceptance again. Codex "Known limits" that no accepted risk names are still asked, and outside a ship the question is unchanged.

- [#360](https://github.com/jbuffin/skills/pull/360) [`e7aa2e2`](https://github.com/jbuffin/skills/commit/e7aa2e2d4057e26d8537b16c7206737de4366be3) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore`, `crew` and `setup-commodore`: their scripts now run under a Claude Code lead on Windows.

- [#371](https://github.com/jbuffin/skills/pull/371) [`06f9a4a`](https://github.com/jbuffin/skills/commit/06f9a4a1bc5db2eacd0826dc52e6e9430c9240a7) Thanks [@jbuffin](https://github.com/jbuffin)! - `run-preflight` drafts `--add-dir` flags for an unattended Copilot CLI lead: `allow-rules.py copilot unattended` now takes one or more skill directories and requires `--run-dir <run-dir>`, and prints an `--add-dir` line for each directory with a warning that the lead can read and write there. The probe for an unattended Copilot lead runs a skill script under exactly those settings, so a missing directory shows as DENIED before the run.

- [#352](https://github.com/jbuffin/skills/pull/352) [`c5b4b4f`](https://github.com/jbuffin/skills/commit/c5b4b4f4414aaa3bad44cd6b679cf03578086b95) Thanks [@jbuffin](https://github.com/jbuffin)! - `run-preflight` drafts the rule for an unattended Copilot CLI lead with `allow-rules.py copilot`: `shell(python)` on Windows, `shell(python3)` on macOS and Linux, with a warning that it lets any Python code run and, when the run has secrets, a second one that the lead can read every secret. An attended lead gets no rule.

- [#358](https://github.com/jbuffin/skills/pull/358) [`f3a986e`](https://github.com/jbuffin/skills/commit/f3a986ef82238f89f457946a3d68043d5f8203eb) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: in a Windows session with no Credential Manager (key-auth SSH), Copilot teammates and preflight use the `agent-team/copilot/github-token` secret, unless `COPILOT_GITHUB_TOKEN` is already set; without either, a failed preflight turn names both. `run-preflight`: in such a session the `gh not authenticated` failure says to set `GH_TOKEN`.
  
  `agent-teammates`: on Windows, the Copilot driver preflight's writer turn and the `watch:` hint call `python` when PATH resolves it to the running interpreter, else that interpreter by path, instead of `python3`, and `evidence.py` runs declared proofs with Git for Windows' `bash`.

- [#338](https://github.com/jbuffin/skills/pull/338) [`26df473`](https://github.com/jbuffin/skills/commit/26df4738ee3c40b725881ad536f15c24cd2a647f) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`, `commodore` and `crew`: inside an Admiral ship every teammate is now a crew boat, including read-only Codex and Copilot teammates and Codex and Copilot under `ADMIRAL_AUTOPILOT=1`, so `--member` works for them too. The watchdog saves a read-only Codex or Copilot boat's closing message as its report. A launch under a name a boat already holds says what to do next. Before you upgrade, close the teammates still running from an earlier version: nothing watches or stops a read-only teammate that it launched headless inside a ship (an `admiral-delegated` file in the team directory lists them). Such a teammate reads as GONE afterwards, and closing it then doesn't stop a turn that is still running.

- [#344](https://github.com/jbuffin/skills/pull/344) [`5558ffb`](https://github.com/jbuffin/skills/commit/5558ffb26fd71725a40a2171126a02a2bb24b769) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, `agent-teammates` now runs each Codex and Copilot turn in a named Job Object, so status reports a live turn, stop ends the turn and the processes it started (one that escaped the Job Object, as under the Store `pwsh.exe`, is tracked while the turn runs and ended with it, unless its parent started it and exited between two checks, or Windows refused to move it into the Job Object and the supervisor was then killed), and a stopped session can be resumed. A sandbox that refuses to let a process leave its job gets `NO_BG:` with exit 2. macOS and Linux behave as before.

### Patch Changes

- [#376](https://github.com/jbuffin/skills/pull/376) [`534ca0e`](https://github.com/jbuffin/skills/commit/534ca0e5dc5b79e2cc0e1f632e1d4a9cd44a8773) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, the `agent-teammates` Codex driver now tells a failed sandbox level detector run (as over key-auth SSH) from a real level `none`. Preflight and read-only launches and re-tasks name the detector failure and say to run from a console session, instead of reporting level `none` and telling you to set `windows.sandbox`. A read-only turn is still refused when the level can't be read.

- [#378](https://github.com/jbuffin/skills/pull/378) [`e286d1c`](https://github.com/jbuffin/skills/commit/e286d1c13cc14dfc59c33f3e730a70e8d5dfc1f7) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates` now tells a Codex lead on Windows to recognize `NO_BG` by its `NO_BG:` line. Codex's PowerShell tool runs commands through `pwsh -Command`, which reports the launcher's exit 2 as exit 1.

- [#339](https://github.com/jbuffin/skills/pull/339) [`8158dc3`](https://github.com/jbuffin/skills/commit/8158dc3b5db8bf4771fd93cc5a98dbfcf3fda656) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: Copilot teammates on Windows now get the `powershell` shell tool instead of `bash`, which Copilot doesn't have there. Under `ADMIRAL_AUTOPILOT=1` on Windows, Admiral refuses the launch.

- [#375](https://github.com/jbuffin/skills/pull/375) [`2626e97`](https://github.com/jbuffin/skills/commit/2626e97c5bf4b971dc2a375e05744343b70a8611) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: re-tasking a retired Claude teammate resumes it with its full `sessionId`, looked up in `claude agents --json --all`, instead of its short id, which started a new session. `resume.py` exits 0 only once the original session is live again under its name. Otherwise it exits 1, stops the session the resume started in its place, and `retask.py` records nothing.

- [#377](https://github.com/jbuffin/skills/pull/377) [`9aa2c52`](https://github.com/jbuffin/skills/commit/9aa2c52641757c28930be04105feadf65acacffc) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: a re-task now restarts the watchdog's BLOCKED and STALL repeat limit and the BLOCKED count for that teammate. Before, a teammate that went BLOCKED again within ten minutes of its last alert got no alert for the new turn, so the lead never heard it had stopped.

- [#369](https://github.com/jbuffin/skills/pull/369) [`e83c820`](https://github.com/jbuffin/skills/commit/e83c820fcf87ca4bb0724c52ff47e2b595ffcaed) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`: a Claude teammate the daemon retires under memory pressure now reads `retired` in `status`, and the watchdog prints `GONE <name> <id> retired`. `GONE` also fires after a fresh `.done` marker. `retask.py` resumes a retired Claude teammate with `claude --bg --resume` in its workdir and the flags its launch used, instead of telling the lead to use SendMessage.

- [#372](https://github.com/jbuffin/skills/pull/372) [`68fd5de`](https://github.com/jbuffin/skills/commit/68fd5de84c6d9e18ecd9ea8f0321564314cfd06f) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, `agent-teammates` now reads the caller's own token before a launch or re-task and exits 2 with `NO_BG:` when the caller runs in a Codex sandbox (`mxc`, `unelevated` or `elevated`), instead of exiting 1 from a failed start. Outside a sandbox, on other platforms and inside an Admiral ship nothing changes.

- [#368](https://github.com/jbuffin/skills/pull/368) [`9d5c7ac`](https://github.com/jbuffin/skills/commit/9d5c7ac497adc886d9248db5f73ae50968431ed7) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, the `agent-teammates` and `commodore` scripts now write plain ASCII for their own text, so hint lines and usage read the same in PowerShell and Git Bash. Every `agent-teammates` entry point writes UTF-8 to stdout and stderr, so a teammate's text with characters outside the console code page prints instead of crashing, and a driver op's captured output is read as UTF-8.

## 3.9.0

### Minor Changes

- [#349](https://github.com/jbuffin/skills/pull/349) [`89e00e5`](https://github.com/jbuffin/skills/commit/89e00e51665d6a8accaf58985db575cf3756f5e8) Thanks [@jbuffin](https://github.com/jbuffin)! - `run-preflight` drafts its script allow rules with a new helper, `allow-rules.py`, for Claude Code's Bash and PowerShell tools and for Codex. On Windows all three use `python` and one `C:/…` forward-slash path, and a Claude rule for a path with no space comes as an unquoted and quoted pair, so rules drafted before may need redrafting. The probe's secret read and wait loop no longer assume a Unix shell.

- [#336](https://github.com/jbuffin/skills/pull/336) [`5aec7d0`](https://github.com/jbuffin/skills/commit/5aec7d0c48a1eb711ba968023b3f32f117b1e1af) Thanks [@jbuffin](https://github.com/jbuffin)! - On Windows, `agent-teammates`, `commodore`, `crew`, `retro`, `run-preflight` and `setup-commodore` run `python` in place of `python3`. When Python is missing or is the Microsoft Store stub, the agent stops, tells you to run `winget install Python.Python.3.13`, and doesn't try `py -3`. `run-preflight` now fails on a missing or stub Python, and Commodore's pre-flight checks for `python` on Windows.

- [#342](https://github.com/jbuffin/skills/pull/342) [`e1d458b`](https://github.com/jbuffin/skills/commit/e1d458bb909d201ac17f8fc03d120750b95d9d5e) Thanks [@jbuffin](https://github.com/jbuffin)! - run-preflight: add the Windows secret backends `wincred` (Credential Manager) and `dpapi` (DPAPI-protected files,
  for SSH sessions). `secret-run.py` runs commands on Windows, and `secret-store.py` accepts piped input ending in CRLF.

## 3.8.1

### Patch Changes

- [#332](https://github.com/jbuffin/skills/pull/332) [`4171e0c`](https://github.com/jbuffin/skills/commit/4171e0cae883efbbcae57e080d6c239de978af3b) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: inside an Admiral ship the Claude driver runs `claude` with the fleet dock's `CLAUDE_CONFIG_DIR` (`fleets.<fleet>.claude.env` in `~/.admiral/config.json`). A Copilot or Codex ship has no `CLAUDE_CONFIG_DIR` of its own, so since the login check of [#320](https://github.com/jbuffin/skills/issues/320) the preflight checked login and trust under `~/.claude` and failed with "claude is not logged in" for a fleet whose Claude login lives elsewhere. The login `FAIL` now names the config dir it checked.

- [#331](https://github.com/jbuffin/skills/pull/331) [`5c5ec09`](https://github.com/jbuffin/skills/commit/5c5ec094a5fca17116013443e2550c9ef0b69a13) Thanks [@jbuffin](https://github.com/jbuffin)! - The `jasonbuffin` plugin now installs in Copilot CLI and Codex as well as Claude Code. Its root is `skills/`, so an install copies only the promoted skills instead of the whole repo.

## 3.8.0

### Minor Changes

- [#320](https://github.com/jbuffin/skills/pull/320) [`0aebb73`](https://github.com/jbuffin/skills/commit/0aebb73dc608f303341b88f543aa76c139870add) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the Claude driver's `preflight.py` now fails, printing the fix, on each first-run gate of `claude --bg`: no login (`claude auth status`), an untrusted repository (formerly a WARN), and, under `PERMISSION_MODE=bypassPermissions`, an unaccepted bypass disclaimer. It never writes `~/.claude.json`.
  
  When Claude Code has no login of its own, teammates use a `claude setup-token` token stored as `agent-team/claude/oauth-token` (run-preflight's `secret-store.py`). `launch.py` passes it to the daemon through `secret-run.py`. With the stored token, preflight fails while a claude daemon is already running and prints the stop command; it never stops the daemon. Inside an Admiral ship the daemon line is dropped, like the other `claude --bg` lines.

- [#326](https://github.com/jbuffin/skills/pull/326) [`95edee2`](https://github.com/jbuffin/skills/commit/95edee2b4bef07c386e09d948b614bd9fce0f79d) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the Codex driver's `preflight.py` now runs two commands through `codex sandbox` and fails, printing one fix, when read-only lets a write through or a workspace-write run can't start. It also fails when `codex login status` does, naming `codex login --device-auth` and the `--with-api-key` pipe. It never runs `sudo`, logs in or writes config.
  
  commodore's Codex reference gains the Linux prerequisites for these checks.

- [#315](https://github.com/jbuffin/skills/pull/315) [`e4a5ade`](https://github.com/jbuffin/skills/commit/e4a5adec9c961a822bdfcf86365c45113f4e6e57) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the Copilot driver is Python 3.9 stdlib, so it runs on Linux without zsh, perl, jq or uuidgen. Run each operation as `python3 <teammates>/drivers/copilot/<op>.py`. Update allow rules that name the old paths:
  
  | Old | New |
  | --- | --- |
  | `scripts/drivers/copilot/available` | `python3 scripts/drivers/copilot/available.py` |
  | `scripts/drivers/copilot/has-skill` | `python3 scripts/drivers/copilot/has-skill.py` |
  | `scripts/drivers/copilot/launch` | `python3 scripts/drivers/copilot/launch.py` |
  | `scripts/drivers/copilot/list-skills` | `python3 scripts/drivers/copilot/list-skills.py` |
  | `scripts/drivers/copilot/preflight` | `python3 scripts/drivers/copilot/preflight.py` |
  | `scripts/drivers/copilot/send` | `python3 scripts/drivers/copilot/send.py` |
  | `scripts/drivers/copilot/status` | `python3 scripts/drivers/copilot/status.py` |
  | `scripts/drivers/copilot/stop` | `python3 scripts/drivers/copilot/stop.py` |
  | `scripts/drivers/copilot/tail` | `python3 scripts/drivers/copilot/tail.py` |
  | `scripts/drivers/copilot/lib.zsh` and `skills.zsh` (sourced) | `scripts/drivers/copilot/copilot_lib.py` (module) |
  
  Sessions started on the zsh driver can be resumed: the state files keep their format. `team.env` is read literally, so `~` and `$VAR` are no longer expanded in the Copilot driver either, and `export KEY=` lines are ignored (the key is unset): write `KEY=value`.
  
  `scripts/team-env.zsh` is removed: no driver sources it now.

- [#313](https://github.com/jbuffin/skills/pull/313) [`86ba4e6`](https://github.com/jbuffin/skills/commit/86ba4e6f6ca0b206ee9d2d8b361041be37c9a42a) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the Codex driver is Python 3.9 stdlib, so it runs on Linux without zsh. Run each operation as `python3 <teammates>/drivers/codex/<op>.py`. Update allow rules that name the old paths:
  
  | Old | New |
  | --- | --- |
  | `scripts/drivers/codex/available` | `python3 scripts/drivers/codex/available.py` |
  | `scripts/drivers/codex/has-skill` | `python3 scripts/drivers/codex/has-skill.py` |
  | `scripts/drivers/codex/launch` | `python3 scripts/drivers/codex/launch.py` |
  | `scripts/drivers/codex/list-skills` | `python3 scripts/drivers/codex/list-skills.py` |
  | `scripts/drivers/codex/preflight` | `python3 scripts/drivers/codex/preflight.py` |
  | `scripts/drivers/codex/send` | `python3 scripts/drivers/codex/send.py` |
  | `scripts/drivers/codex/status` | `python3 scripts/drivers/codex/status.py` |
  | `scripts/drivers/codex/stop` | `python3 scripts/drivers/codex/stop.py` |
  | `scripts/drivers/codex/tail` | `python3 scripts/drivers/codex/tail.py` |
  | `scripts/drivers/codex/turn` | `python3 scripts/drivers/codex/turn.py` |
  | `scripts/drivers/codex/lib.zsh`, `skills.zsh` (sourced) | `scripts/drivers/codex/codex_lib.py` (private module) |
  
  `team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded. The session state file `codex-<thread>.state` is now JSON and the new scripts don't read the old zsh-written files, so close Codex teammates before upgrading. `team-env.zsh` now serves only the Copilot driver.
  
  Two behaviors differ for callers: `launch` and `send` leave out `-m` when the teammate has no model (the zsh passed a bare `-m`), `tail` requires a numeric line count, printing its usage and exiting 5 otherwise, and `send` exits 1 and records nothing when the teammate's working directory is gone (the zsh exited 0 and the failure surfaced later as `BLOCKED`).

- [#323](https://github.com/jbuffin/skills/pull/323) [`3437f40`](https://github.com/jbuffin/skills/commit/3437f406ad2758da4580dd64d5b262cfcfc642a9) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: teammates inherit the run's recorded secret backend. When `team.env` records `SECRET_BACKEND`, every plain claude, codex and copilot teammate and every Admiral codex boat sees the value in its shell as `AGENT_TEAM_SECRET_BACKEND`, on launch and after each re-task, so run-preflight's secret helpers use the same backend. The launcher never passes on a bare `SECRET_BACKEND`, even one the caller exports, because libsecret reads it as its own setting. A name that isn't a secret backend exits 5 on launch and re-task. Admiral claude and copilot boats don't get it and launch as before, because `admiral crew launch` has no way to set a boat's environment.

- [#317](https://github.com/jbuffin/skills/pull/317) [`0f048e4`](https://github.com/jbuffin/skills/commit/0f048e49d3cfa6a0bc43325ab8d2666f31d2791d) Thanks [@jbuffin](https://github.com/jbuffin)! - commodore: the run scripts are Python 3.9 stdlib, so they run on Linux without zsh. Run each as `python3 <team>/<name>.py`. Update allow rules that name the old paths:
  
  | Old | New |
  | --- | --- |
  | `scripts/state-set.sh` | `python3 scripts/state-set.py` |
  | `scripts/review-round.sh` | `python3 scripts/review-round.py` |
  | `scripts/push-branch.sh` | `python3 scripts/push-branch.py` |
  | `scripts/pr-ready.sh` | `python3 scripts/pr-ready.py` |
  | `scripts/admiral-io.sh` | `python3 scripts/admiral-io.py` |
  | `scripts/watch-ci.sh` | `python3 scripts/watch-ci.py` |
  | `scripts/unit-worktree.sh` | `python3 scripts/unit-worktree.py` |
  | `scripts/team-init.sh` | `python3 scripts/team-init.py` |
  | `scripts/team-preflight.sh` | `python3 scripts/team-preflight.py` |
  | `scripts/advisor-probe.sh` | `python3 scripts/advisor-probe.py` |
  | `skills/engineering/agent-teammates/scripts/advisor-family.zsh` | `skills/engineering/agent-teammates/scripts/advisor_family.py` (imported, not run) |
  
  `team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded. `pr-ready` no longer needs `jq`. A new `team.env` sets `REQUIRED_TOOLS="git gh python3 security"`: `jq` and `curl` are no longer required. An existing `team.env` keeps its value. agent-teammates' `advisor-family.zsh` is gone; `advisor_family.py` replaces it.

- [#316](https://github.com/jbuffin/skills/pull/316) [`44e89a9`](https://github.com/jbuffin/skills/commit/44e89a9573334a64bd205ad5e094b8d74192a5b5) Thanks [@jbuffin](https://github.com/jbuffin)! - crew and setup-commodore: `context` and `crew-draft` are Python 3.9 stdlib, so they run on Linux without zsh, and crew-draft no longer needs `jq`. Run each as `python3 <skill>/scripts/<name>.py`. Update allow rules that name the old commands:
  
  | Old | New |
  | --- | --- |
  | `zsh crew/scripts/context.sh` | `python3 crew/scripts/context.py` |
  | `zsh setup-commodore/scripts/crew-draft.sh` | `python3 setup-commodore/scripts/crew-draft.py` |

- [#322](https://github.com/jbuffin/skills/pull/322) [`c62cc7d`](https://github.com/jbuffin/skills/commit/c62cc7d1457e7747051e8007898f7de35934d448) Thanks [@jbuffin](https://github.com/jbuffin)! - run-preflight: the secret helpers work on Linux. They detect the secret backend (macOS Keychain, then `secret-tool`, `keyctl`, `systemd-creds`), and `op`, `pass` and `bw` are used through `AGENT_SECRET_BACKEND`. `preflight.py` checks the backend on every run, fails naming `libsecret-tools` and `keyutils` when there is none, and records `SECRET_BACKEND` in the run's settings file. A process gets the recorded name as `AGENT_TEAM_SECRET_BACKEND`, ranked below `AGENT_SECRET_BACKEND`, because libsecret reads `SECRET_BACKEND` itself. See `references/secret-backends.md`.
  
  commodore: a new `team.env` sets `REQUIRED_TOOLS` to the tool of the detected secret backend instead of `security`. An existing `team.env` keeps its value.

- [#325](https://github.com/jbuffin/skills/pull/325) [`15b3a25`](https://github.com/jbuffin/skills/commit/15b3a256ecfa63aefee95fed78d5331d25299024) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates and commodore: off macOS, `VIEWER=cmux` opens no panes and preflight warns to use `tmux` or `none`, and a new `team.env` has no `CMUX*` settings.

### Patch Changes

- [#327](https://github.com/jbuffin/skills/pull/327) [`fc3af01`](https://github.com/jbuffin/skills/commit/fc3af01fb5a78970c7845aa99415dc3c031fa63b) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: `drv` runs only a driver operation's `<op>.py` and no longer falls back to a legacy executable.

## 3.7.0

### Minor Changes

- [#314](https://github.com/jbuffin/skills/pull/314) [`dac13ab`](https://github.com/jbuffin/skills/commit/dac13abc94b2eac6ce58d66709c82bfed0ca6bd4) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the Admiral driver is Python 3.9 stdlib, so it runs on Linux without zsh, `jq` or `/usr/bin/python3`. Run each operation as `python3 <teammates>/drivers/admiral/<op>.py`. Update allow rules that name the old paths:
  
  | Old | New |
  | --- | --- |
  | `scripts/drivers/admiral/advisor-probe` | `python3 scripts/drivers/admiral/advisor-probe.py` |
  | `scripts/drivers/admiral/available` | `python3 scripts/drivers/admiral/available.py` |
  | `scripts/drivers/admiral/has-skill` | `python3 scripts/drivers/admiral/has-skill.py` |
  | `scripts/drivers/admiral/launch` | `python3 scripts/drivers/admiral/launch.py` |
  | `scripts/drivers/admiral/list-skills` | `python3 scripts/drivers/admiral/list-skills.py` |
  | `scripts/drivers/admiral/preflight` | `python3 scripts/drivers/admiral/preflight.py` |
  | `scripts/drivers/admiral/send` | `python3 scripts/drivers/admiral/send.py` |
  | `scripts/drivers/admiral/status` | `python3 scripts/drivers/admiral/status.py` |
  | `scripts/drivers/admiral/stop` | `python3 scripts/drivers/admiral/stop.py` |
  | `scripts/drivers/admiral/tail` | `python3 scripts/drivers/admiral/tail.py` |
  | `scripts/drivers/admiral/lib.zsh` (sourced) | `scripts/drivers/admiral/admiral_lib.py` (module) |
  
  `team-env.zsh` stays for the Codex and Copilot drivers.

- [#310](https://github.com/jbuffin/skills/pull/310) [`bee7835`](https://github.com/jbuffin/skills/commit/bee7835a6b5eb9909d8a050ae24535fe1d1f9c4a) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates: the core scripts and the Claude driver are Python 3.9 stdlib, so they run on Linux without zsh. Run each script as `python3 <teammates>/<name>.py` (`python` on Windows). Update allow rules that name the old paths:
  
  | Old | New |
  | --- | --- |
  | `scripts/launch-teammate.sh` | `python3 scripts/launch-teammate.py` |
  | `scripts/close-teammate.sh` | `python3 scripts/close-teammate.py` |
  | `scripts/retask.sh` | `python3 scripts/retask.py` |
  | `scripts/retasked.sh` | `python3 scripts/retasked.py` |
  | `scripts/watch-teammates.sh` | `python3 scripts/watch-teammates.py` |
  | `scripts/verify-report.sh` | `python3 scripts/verify-report.py` |
  | `scripts/evidence.sh` | `python3 scripts/evidence.py` |
  | `scripts/teammate-tail.sh` | `python3 scripts/teammate-tail.py` |
  | `scripts/detect-harness.sh` | `python3 scripts/detect-harness.py` |
  | `scripts/harness-available.sh` | `python3 scripts/harness-available.py` |
  | `scripts/team-env.zsh` (sourced) | `scripts/team_env.py` (module; `team-env.zsh` stays for the Codex and Copilot drivers) |
  | `scripts/advisor-family.zsh` (sourced) | `scripts/advisor_family.py` (module; the `.zsh` stays for commodore's `team-preflight.sh`) |
  | `scripts/drivers/claude/<op>` | `python3 scripts/drivers/claude/<op>.py` (`advisor-probe`, `available`, `has-skill`, `launch`, `list-skills`, `preflight`, `status`, `stop`, `tail`) |
  
  `team.env` values are read literally, so `$HOME`, `~` and `export` are no longer expanded.
  
  `evidence.py` runs a declared proof with the first of `zsh`, `bash` and `sh` on `PATH`, where `evidence.sh` always used `zsh`.

- [#311](https://github.com/jbuffin/skills/pull/311) [`d3d211f`](https://github.com/jbuffin/skills/commit/d3d211f2efa525cf896de1e11541ef08e637e258) Thanks [@jbuffin](https://github.com/jbuffin)! - run-preflight's scripts are now Python, and it gains a secret backend and a command that stores secrets. Allow rules
  name the script paths, so update yours:
  
  - `run-preflight/scripts/preflight.sh` → `run-preflight/scripts/preflight.py`
  - `run-preflight/scripts/secret-run.sh` → `run-preflight/scripts/secret-run.py`
  - new: `run-preflight/scripts/secret-backend.py`
  - new: `run-preflight/scripts/secret-store.py`
  
  Run each as `python3 <skill-dir>/scripts/<name>.py` (`python` on Windows). The only secret backend is the macOS
  Keychain, and existing items keep working. `secret-store.py` replaces an existing item and keeps its account. It
  stores values longer than 128 characters, and refuses a value that isn't printable ASCII (no tab or carriage return)
  or is too long for one `security` command (about 2,000 characters), and a service name with spaces, quotes or
  backslashes. It fails when it can't reuse the existing item's account, or when the service holds more than one item;
  delete the old items, then store again. Usage and error messages now go to stderr. `preflight.py` reads the settings
  file as `KEY=value` lines and never runs it, so `$VAR` and `~` in a value stay literal.

- [#312](https://github.com/jbuffin/skills/pull/312) [`f735526`](https://github.com/jbuffin/skills/commit/f73552647009f94b0b9c5f0a753af07cdad45044) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates' watchdog (`watch-teammates.py`) now exits after its first event, or after 30 polls, unless you pass `--stream`, so a coordinator that runs it as a background command is woken. On Claude Code, run it under the Monitor tool with `--stream`.

### Patch Changes

- [#258](https://github.com/jbuffin/skills/pull/258) [`4c401cc`](https://github.com/jbuffin/skills/commit/4c401cc87511125b86247583da4ef9822591ee49) Thanks [@jbuffin](https://github.com/jbuffin)! - Skill text and docs now use American spelling.

## 3.6.0

### Minor Changes

- [#247](https://github.com/jbuffin/skills/pull/247) [`66288e6`](https://github.com/jbuffin/skills/commit/66288e690cf38167d2ce7685f9f778d0ace4c3c3) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's crew resolver now reads the provenance sidecar (`<member>.shared.json`) Admiral writes beside a shared member. `crew.py resolve` gives every member a `shared` field (`null`, or the owner, repo, commit, tag and whether the member was edited here), a bad sidecar warns `shared-unreadable` without failing the member, and `crew.py cast` shows `fleet (shared by owner/repo@abc1234)` in the Source column. The schema is documented in `references/crew-members.md`.

## 3.5.0

### Minor Changes

- [#244](https://github.com/jbuffin/skills/pull/244) [`ec5bf32`](https://github.com/jbuffin/skills/commit/ec5bf321d0246a0e3a38d1e10cbd426e89dea949) Thanks [@jbuffin](https://github.com/jbuffin)! - At the end of a run on an ad hoc mission, Commodore now offers to keep it. Outside Admiral it asks once whether to keep it user-global, keep it for the repo, or drop it, and `mission.py keep` saves the validated file into that layer without overwriting anything. Inside Admiral the Admiral report gains an optional `missions` field carrying the proposal for Admiral's Inbox. A saved mission then shows up in `mission.py list` for later runs.

- [#243](https://github.com/jbuffin/skills/pull/243) [`348675f`](https://github.com/jbuffin/skills/commit/348675f96e3b98f4bd7370697f4c95c088837e50) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore now finds saved missions beside the built-in ones. `mission.py list` resolves missions over the built-in, user-global (or fleet, inside Admiral) and repo (`--repo-dir`) layers, tags each with its `layer` and `path`, and drops a saved mission named like a built-in one with a warning. When you confirm a saved mission, the run works from a validated copy recorded as `saved file:` in `state.md`.

## 3.4.0

### Minor Changes

- [#241](https://github.com/jbuffin/skills/pull/241) [`259b30f`](https://github.com/jbuffin/skills/commit/259b30fb48e6bde17c935b8a775542aafdca747c) Thanks [@jbuffin](https://github.com/jbuffin)! - When no registered mission fits what you point Commodore at, it now designs an ad hoc mission for the run instead of only asking which one you mean. It validates the mission with `mission.py validate`, shows its source of truth, task force, builder, checker, stop rule and delivery, and asks you to confirm it; under autopilot the proposal is a question item and the run stops. The Admiral report gains an optional `mission` field, `{name, ad_hoc}`, which Commodore writes when the run has a settled mission or stops with an ad hoc proposal pending, and leaves out otherwise.

## 3.3.0

### Minor Changes

- [#238](https://github.com/jbuffin/skills/pull/238) [`e87b67c`](https://github.com/jbuffin/skills/commit/e87b67c0811891e72790019063ce068019b1637e) Thanks [@jbuffin](https://github.com/jbuffin)! - New `crew` skill. At a hand-off moment (opening a PR, reviewing, writing tests or docs) it lists the engineer's crew members with `crew.py resolve`, asks before launching them through agent-teammates unless autopilot is on, and does nothing on event ships, in fenced checkouts or in teammate sessions. It offers the Commodore handoff and never starts it.

- [#235](https://github.com/jbuffin/skills/pull/235) [`15c4562`](https://github.com/jbuffin/skills/commit/15c456291bf22cdcd4498e503f87d3014704ad3a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's three built-in missions (build, review and PR feedback) are now mission files in `missions/`, each with frontmatter for its task force, builder, checker, stop rule and delivery. A new `mission.py list` reads them as text, and the skill's mission detection picks a mission by its `pick-me-when` instead of a fixed table. The procedures are unchanged.

- [#237](https://github.com/jbuffin/skills/pull/237) [`879d1b0`](https://github.com/jbuffin/skills/commit/879d1b0b1f344d76ac0f1cacc9f81ef747609083) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates' `launch-teammate.sh` takes `--member <member>` and launches the teammate as that Admiral crew member through `admiral crew launch --member`. The member's model applies when no `--model` is given, `--member` satisfies `REQUIRE_ROLE=1`, and the admiral driver shows Admiral's warnings after a launch. Outside an Admiral ship, and for codex or copilot teammates under autopilot or read-only, it exits 5.

## 3.2.0

### Minor Changes

- [#227](https://github.com/jbuffin/skills/pull/227) [`1f17f39`](https://github.com/jbuffin/skills/commit/1f17f3973e16702c2613215eec09fa1a197cf42a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's autopilot mode classifies each call with `admiral-io.sh advise`, which asks Admiral's judge through `admiral advise`, instead of the harness advisor. It works on Claude, Codex and Copilot, only `low` takes the recommended default, and `## Autopilot calls` records each call's reason and cost. Outside Admiral every classified call is high-stakes.

## 3.1.0

### Minor Changes

- [#210](https://github.com/jbuffin/skills/pull/210) [`4d593bd`](https://github.com/jbuffin/skills/commit/4d593bd751f3adcb3e9dd3fabc9749332eeb1a26) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore inside Admiral takes pins and run state from Admiral's environment only: a crew member, pin or `--autopilot` switch in the launch text is ignored and Commodore writes no run member. `ADMIRAL_LOW_STAKES` loses its `never` value, so the classifier always asks the advisor. Nothing merges any more: `pr-ready.sh` drops `ADMIRAL_AUTO_MERGE`, the clean check and the `gh pr merge --auto` line, and runs end with PRs ready for review.

- [#212](https://github.com/jbuffin/skills/pull/212) [`4f67f54`](https://github.com/jbuffin/skills/commit/4f67f549b80db6e34826e7acedf363c147aff981) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore runs feedback rounds inside Admiral. A moored ship's relaunch, `/commodore resume <run-name>` then `feedback round <N> on <PR>`, starts or resumes round `<N>` in the run's directory even when the run is finished, after checking that `<N>` is a positive integer and the PR is one in `state.md`'s units table. The round follows the pr-feedback mission under `feedback/<N>/`, reads Admiral's `.admiral/untrusted/feedback-<N>.md` as data only, posts one findings item and pushes nothing before the engineer's answer. A clean rebase of a PR that is behind its base, or of a stack whose lower layer moved, pushes through `push-branch.sh` without a findings item, and a conflict goes into the findings item. Every round ends with a fresh Admiral report.

- [#211](https://github.com/jbuffin/skills/pull/211) [`9c76791`](https://github.com/jbuffin/skills/commit/9c7679111b8ccd340697f17464a098ae150a3aa4) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's Admiral report is version 2. `prs` lists objects with each PR's `url` and the issues it `closes`, an optional `cast` lists the crew members the run used, and `resume` is also written whenever a listed PR is open, because Admiral uses it as the wake prompt of a moored ship. Inside Admiral, a launch that names two or more issues is a slice, always built as one gh stack where exactly one PR closes each child issue; a child no PR closes fails the completion gate and the run ends `partial`.

- [#215](https://github.com/jbuffin/skills/pull/215) [`04493d6`](https://github.com/jbuffin/skills/commit/04493d6ddced2e75cc4c1f862151d32994b4b57f) Thanks [@jbuffin](https://github.com/jbuffin)! - Add crew notes: facts each crew member keeps across runs, loaded into its brief and shown by `crew.py notes`. A teammate can end its report with up to 3 note proposals. Commodore carries them in the Admiral report's `notes` inside Admiral, and outside Admiral the engineer keeps or drops each one in the final decision batch before `crew.py note add` writes it. The fix checker gets no notes and proposes none.

### Patch Changes

- [#218](https://github.com/jbuffin/skills/pull/218) [`2ae9f52`](https://github.com/jbuffin/skills/commit/2ae9f52405036063f91e5574d0eb00e40a952885) Thanks [@jbuffin](https://github.com/jbuffin)! - The agent-teammates scripts read file times with `zstat`, so they run on Linux as well as macOS.

- [#224](https://github.com/jbuffin/skills/pull/224) [`209b353`](https://github.com/jbuffin/skills/commit/209b3536b75ef90e932f5489747fc2e222658b4f) Thanks [@jbuffin](https://github.com/jbuffin)! - Trim comments and docstrings across the shipped scripts to one-line whys, and lint them in `validate.sh`.

## 3.0.0

### Major Changes

- [#203](https://github.com/jbuffin/skills/pull/203) [`aa8a93c`](https://github.com/jbuffin/skills/commit/aa8a93c2a80cf82ce1dede81781cef35a7f70ec3) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore casts its crew from member files, and `roles.json` is no longer read. `scripts/crew.py cast` replaces `role-skills.sh`: it picks one member per role (a run-layer member is a pin, then `--pick`, then the latest layer's member), drops skills the harness can't load, prints the table for the profile, and with `--save` writes `cast.json` and the `MODEL_<ROLE>` lines in `team.env`. `team-preflight.sh` runs it, `team-init.sh` keeps the Admiral crew layers in `team.env`, and `setup-commodore` now drafts member files with `crew-draft.sh` in place of `roles-draft.sh`. To migrate, run `setup-commodore/scripts/convert-roles.py <roles.json> <crew-dir>` once for each `roles.json` (user-global, repo and run), then delete it. `cast` warns while one is left behind.

### Minor Changes

- [#206](https://github.com/jbuffin/skills/pull/206) [`710257c`](https://github.com/jbuffin/skills/commit/710257c39abe1cf8e231742b517ba057a6348bd5) Thanks [@jbuffin](https://github.com/jbuffin)! - Add ad hoc crew members, written by `crew.py adhoc` outside the repo and resolved only by the run that wrote them. Every mission's final report lists the ad hoc members its run made.

- [#205](https://github.com/jbuffin/skills/pull/205) [`5e45559`](https://github.com/jbuffin/skills/commit/5e455596ace511cf2dd5058cce166cc7cac67efd) Thanks [@jbuffin](https://github.com/jbuffin)! - A crew member's `harness` now locks that role to its harness. `launch-teammate.sh` takes `--harness` and `HARNESS_<ROLE>` from `team.env`, records the teammate's harness as column 6 of `teammates.tsv`, and `retask.sh`, `close-teammate.sh`, `teammate-tail.sh` and `watch-teammates.sh` route by it (drivers read `TEAMMATE_HARNESS`). Drivers may add an `available` operation, called through `harness-available.sh`. `crew.py cast` checks each locked harness, exits 4 when one is unavailable, takes `--unlock <role>` (kept in `cast.json` as `unlocks`), and `--save` writes `HARNESS_<ROLE>` lines. `team-preflight.sh` runs each locked harness's own preflight and skips locked roles' models in the advisor probe.

- [#202](https://github.com/jbuffin/skills/pull/202) [`a4f063b`](https://github.com/jbuffin/skills/commit/a4f063b6d34620ad3a7cc2e486e974fbb9722b6a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore gains crew members: Markdown member files layered as built-in, fleet, user-global, repo and run. The nine built-in members ship in `crew/`, and `scripts/crew.py resolve` reads the layers as text (python3 stdlib, never running or sourcing a file) and prints the resolved members, errors and warnings as JSON. Shared cases for the resolver live in `fixtures/crew-resolution/`.

### Patch Changes

- [#208](https://github.com/jbuffin/skills/pull/208) [`4463181`](https://github.com/jbuffin/skills/commit/44631813fa05912b68045e70c5aa72bb1922f7a3) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's build mission has the PR that completes an issue say `Closes #<n>` (the top PR of a stack), so merging it closes the issue; every other PR says `Part of #<n>`.

## 2.9.1

### Patch Changes

- [#189](https://github.com/jbuffin/skills/pull/189) [`b91cbe2`](https://github.com/jbuffin/skills/commit/b91cbe2a6daa66f7ad7df04dd41353097ae12d37) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore and retro now write a question item's answer file when the engineer answers it in the session (the terminal, or a resume without `--autopilot`) instead of in Admiral's inbox, so Admiral stops showing the item. `admiral-io.sh answer-write <inbox-dir> <id> <draft>` writes `<id>.answer.json` in ADR 0016's question shape through a temp file and a link, after checking it against `references/admiral-answer.schema.json` and, with the new `answer-check.py`, against the item: every question answered, only the item's question ids, and option labels only (a list only on a `multi` question). It never replaces an existing answer (exit 4). `schema-check.py` gains `--new <file>`, which publishes to an exact path and never replaces it.

## 2.9.0

### Minor Changes

- [#186](https://github.com/jbuffin/skills/pull/186) [`d9cacee`](https://github.com/jbuffin/skills/commit/d9cacee83ffcd0945f0043308160208c1d0f5b8a) Thanks [@jbuffin](https://github.com/jbuffin)! - Inside an Admiral ship with autopilot off, Commodore no longer asks the engineer through a `needs input:` line. While the team has independent work it publishes one question item and keeps going, checking for the answer on every wake; when nothing independent is left, and at the review mission's posting gate, it uses AskUserQuestion. A question item still open when a run ends goes in the Admiral report's `inbox`, and resume reads `## Inbox questions`. Outside Admiral nothing changes.

### Patch Changes

- [#183](https://github.com/jbuffin/skills/pull/183) [`c51d027`](https://github.com/jbuffin/skills/commit/c51d02709930a9fa35ff85b949b40efb959c4b3b) Thanks [@jbuffin](https://github.com/jbuffin)! - The admiral driver's `status` maps the crew state `idle` to `blocked`, so the watchdog still raises BLOCKED for an idle boat that never wrote its marker. A test now covers `stop` closing an idle boat with exit 0 (it already did). The Codex and Copilot references say an idle writer boat shows `idle`, not `needs_you`, and the Claude reference lists an idle boat among the blocked states.

## 2.8.0

### Minor Changes

- [#181](https://github.com/jbuffin/skills/pull/181) [`52867b9`](https://github.com/jbuffin/skills/commit/52867b922caec5ad2c159ad0b673b040d25c1813) Thanks [@jbuffin](https://github.com/jbuffin)! - Review round 2 is now a fix check, run by a new read-only `fix-checker` role in place of a second reviewer. `review-round.sh` names `u<unit>-fix-checker` in round 2. The fix checker gets the fix range `<reviewed SHA>..HEAD` and the fix job, runs no role skills, sub-agents or advisor calls, and reports each fix-job item as `fixed`, `partly` or `not fixed`, what the fixes introduced, and up to five "seen in passing" notes. Only a HIGH the fixes introduced blocks. Other things the fixes introduced and unfixed items go to a human as `status=human`; notes are recorded `status=open` and never block auto-merge. The coordinator never re-tasks the implementer for a fix-check result or carries one into a later unit. `role-skills.sh` lists `fix-checker` with no skills and drops an override naming it with a `WARN`; `roles-draft.sh` and setup-commodore don't offer it. `team-init.sh` writes `MODEL_FIX_CHECKER` (and `EFFORT_FIX_CHECKER` where the harness uses effort) on each harness's implementer model. A `team.env` from before this change needs `MODEL_FIX_CHECKER` added, set to the run's implementer model, before a fix checker launches, and a profile that changes the implementer's model or effort changes the fix checker's with it. The fix checker never runs in-process: on `NO_BG` the coordinator retries the launch once, then tells the engineer, skips the fix check and sends every fix-job item to a human. The harness references list the role as read-only with no `.proof`.

## 2.7.0

### Minor Changes

- [#178](https://github.com/jbuffin/skills/pull/178) [`2636a32`](https://github.com/jbuffin/skills/commit/2636a32dbc22933d598467932d60f39d20d75690) Thanks [@jbuffin](https://github.com/jbuffin)! - A Claude teammate launches without `--advisor` when its model is in the same family as `ADVISOR` (`opus`, `sonnet`, `haiku` or `fable`, matched case-insensitively as a substring, so `sonnet[1m]` and `claude-opus-5.5` resolve). On the default models the reviewer, security reviewer, brief checker and triager now run with no advisor by design; the implementer, test writer, steward and scribe keep it. The rule follows models, not roles, and covers the `claude` and `admiral` launch paths through one check in `advisor-family.zsh`. An unrecognised family on either side keeps the flag, and `ADVISOR=none` still leaves it out. `team-preflight.sh` starts no probe for a same-family model and prints `OK    no advisor for <model> (<roles>): same family as ADVISOR=<advisor>, by design` instead of `WARN  ADVISOR OFF`. The Claude `advisor-probe` prints a new last line, `ADVISOR SAME-FAMILY <model>`, for such a model and starts no session; `mission-review` and `mission-pr-feedback` do nothing on it. `brief-common.md` tells those teammates to skip "Asking the advisor" and write `none` under `## Advisor consults`, and the unit summary's `Advisor:` line reports `none by design` instead of `off`.

## 2.6.0

### Minor Changes

- [#161](https://github.com/jbuffin/skills/pull/161) [`03bd846`](https://github.com/jbuffin/skills/commit/03bd84689674efb21dcf3bebda5efec76ea030ce) Thanks [@jbuffin](https://github.com/jbuffin)! - Inside an Admiral ship, agent-teammates now runs Codex and Copilot writers as crew boats too. With `HARNESS=codex` or `copilot` and `ADMIRAL_SHIP` set, `launch-teammate.sh` starts a teammate without `--read-only` through `admiral crew launch --harness <harness>`, and `retask.sh` re-tasks it with `admiral crew send`. A `--read-only` teammate stays headless, and under `ADMIRAL_AUTOPILOT=1` every Codex and Copilot teammate does. `teammate-tail.sh` prints a Codex or Copilot boat's transcript path and last lines raw. A new boat stops at an unsettled folder-trust or hook-review prompt: settle them once per dock, and run `drivers/admiral/preflight` to check. A malformed `LAUNCH_WAIT` or `LAUNCH_POLL` now exits 5 naming the variable. ADR 0006 records the change.

- [#160](https://github.com/jbuffin/skills/pull/160) [`5b5c069`](https://github.com/jbuffin/skills/commit/5b5c0691fa999446fdb63b25d2287530a197d33c) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates has an admiral driver. In an Admiral ship (`ADMIRAL_SHIP` set in the environment or `team.env`) with `HARNESS=claude`, `launch-teammate.sh`, `retask.sh`, `watch-teammates.sh`, `close-teammate.sh` and `teammate-tail.sh` run teammates as Admiral crew boats through `admiral crew launch|send|list|close`, and `VIEWER` is ignored. It needs Admiral main at 992f678 or later; on 0.3.0 a launch exits 5. `launch-teammate.sh --role` now passes the role to the driver as `TEAMMATE_ROLE`. Outside Admiral every script behaves as before. A launch returns after the boat's first hook (`LAUNCH_WAIT`, default 90 s) and closes a boat stuck at a startup prompt, exiting 5.

### Patch Changes

- [#161](https://github.com/jbuffin/skills/pull/161) [`03bd846`](https://github.com/jbuffin/skills/commit/03bd84689674efb21dcf3bebda5efec76ea030ce) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's `references/brief-common.md` says that inside an Admiral ship the teammate-contract variant is per teammate: writers get the `LIVE_MESSAGING=1` lines and read-only Codex and Copilot teammates the `LIVE_MESSAGING=0` lines.

## 2.5.0

### Minor Changes

- [#155](https://github.com/jbuffin/skills/pull/155) [`3ac17ab`](https://github.com/jbuffin/skills/commit/3ac17abfd2470969b9c300f64f7e1d86df2f3c7a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's `state-set.sh` sets several `state.md` fields in one call. `mode --set <key>=<value> …` takes several mode keys, and `units`, `trace` and `findings` take `--set <row> <column>=<value> … [--set <row> …]` for several columns across several rows of one table. A call edits one section and gives the same `state.md` as the same fields set one call at a time, in order; it is refused whole, with one stderr line that names the bad field, when any field is bad. The coordinator now updates `state.md` in one `--set` call per section at each milestone (unit start, review round done, unit ships, unit closes, phase change) instead of one call per field, and `mission-build.md` shows the calls. `--add` and `--drop` stay one row per call, and the existing forms behave as before. The usage text for exit 5 now prints; it never did, because `$0` inside the usage function was not the script's path.

### Patch Changes

- [#157](https://github.com/jbuffin/skills/pull/157) [`a35ad49`](https://github.com/jbuffin/skills/commit/a35ad49cf21a0af82f79158910be24fa653f6da3) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's `watch-ci.sh` now runs `gh` from the run's target repo (`REPO`, or `WORKTREE`, in `team.env`). Before, `gh` picked the repo from the coordinator's working directory, so a coordinator started in a different repo from the one it was building found no CI run and exited 1 with "could not find any workflows named CI".

## 2.4.0

### Minor Changes

- [#140](https://github.com/jbuffin/skills/pull/140) [`c04c275`](https://github.com/jbuffin/skills/commit/c04c275e8fe7b63b6f441a89291e967eedf8fc70) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's build mission marks a clean PR ready in autopilot mode. At the end of the run, the new `pr-ready.sh` checks each unit's PR (open, on the base branch, CI green, at the branch head, no `human` rows in the findings table) and prints the `gh pr ready` and, when `ADMIRAL_AUTO_MERGE` is set, `gh pr merge --auto --<method>` commands. Commodore runs each as its own tool call so Admiral's guard sees it, and a refusal is reported, not retried. A PR that isn't clean stays draft, and the Admiral report's `why` names it and the reason.

- [#139](https://github.com/jbuffin/skills/pull/139) [`4fd9c50`](https://github.com/jbuffin/skills/commit/4fd9c50d82933bc6fde5bfb0881ea9b5fdd6de4a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's pr-feedback mission sorts feedback into finding cards. The triager ends its report with one card per triage item (quote, verdict, reason, proposal, evidence), in the format defined once in `references/finding-cards.md`, and chat presents the same cards before the decision batch asks approve, edit or reject per card. In autopilot mode the mission publishes one `findings` inbox item, built by the new `cards-draft.py` from the triager's report so no comment text is retyped (it checks the cards against the item list, refuses a duplicate key, a misplaced `rerun` or a missing thread link, and exits 1 for the triager's mistakes and 2 for the coordinator's), instead of a question item. A resume applies the answer: approved and edited cards go through the fix-unit loop, then a push-approval item carries the test and lint proof, and the next resume pushes and posts the replies. A CI check that looks flaky gets a `rerun` card, behind its own `Rerun` / `Don't rerun` question. The inbox item schema gains the `rerun` proposal kind.

- [#144](https://github.com/jbuffin/skills/pull/144) [`272ce1a`](https://github.com/jbuffin/skills/commit/272ce1ae8c21bad1b7b5452e3ae7afe577ea578b) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore no longer stops to ask before it pushes or marks a PR ready. The agent pushes the run's own branches through `push-branch.sh` and opens, marks ready and comments on the run's own PRs without a call. Posts and settings outside the run's own branches and PRs stay high-stakes. The `Push` / `Don't push` push-approval item, added in the unreleased finding-cards change, is removed again, and so is the pr-feedback `Post` / `Don't post` item for runs with no fixes: the findings-item approval releases the pushes and the replies, and the replies post once CI is green. The `Rerun` item stays.
  
  The default ground rule is now "PRs end ready for review; nothing is merged except through auto-merge where the repo allows it". PRs still open as drafts. At Phase 3 step 4 the agent runs `pr-ready.sh` with autopilot on or off and marks ready every PR the run opened whose unit and lower stack units are closed, `human` findings included. `pr-ready.sh` prints `run: gh pr ready` for any open draft PR and prints `run: gh pr merge --auto` only when autopilot is on, `ADMIRAL_AUTO_MERGE` is set and the PR is clean; when auto-merge was requested and the PR isn't clean, it prints `no auto-merge: <url>: <reason>`. It exits 1 with `not ready:` when the PR isn't open. An autopilot build run takes the recommended defaults after phase 1 and runs to the end; missing secrets, security stops, product and scope calls and "no security role skill" still stop it. With autopilot off, every build run's phase 1 drafts allow rules for `pr-ready.sh` and `gh pr ready`; in autopilot only `pr-ready.sh`.

- [#142](https://github.com/jbuffin/skills/pull/142) [`8395ef8`](https://github.com/jbuffin/skills/commit/8395ef89308f9744a9ba6b1bf95a371f3b9a0d19) Thanks [@jbuffin](https://github.com/jbuffin)! - New `retro` skill: a retrospective on one Admiral panel's autopilot Commodore runs. `retro-analyze.py` reads the saved `admiral outcomes` records and the runs' `state.md` files and writes `analysis.json` and `retro.md`: stops and engineer edits that repeat across two or more runs, each with evidence, a cause and one proposed change (an allow rule, a skill edit, a panel setting, or none). The skill opens one draft PR only for a skill edit, and under autopilot it asks through the inbox and ends its Admiral report with a `retro` record that the next retro starts from.

## 2.3.1

### Patch Changes

- [#136](https://github.com/jbuffin/skills/pull/136) [`40531be`](https://github.com/jbuffin/skills/commit/40531be8705b15adb99c26f2a103b475db74c713) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore keeps waiting on CI with `watch-ci.sh` after a compaction. Phase 1 writes the run's exact ship and CI commands on a new `ship:` line in `state.md`, and after a compaction the coordinator re-reads its mission's current phase as well as `state.md`. In a 13-unit run, a compaction summary dropped `watch-ci.sh`, and the coordinator hand-wrote about 33 CI-wait calls for the remaining seven units, one of which marked a red run green. On a red run, `watch-ci.sh` now saves `gh run view --log-failed` to the run directory and prints the path and up to 20 failing lines, so the coordinator doesn't fetch the log itself.

## 2.3.0

### Minor Changes

- [#134](https://github.com/jbuffin/skills/pull/134) [`6b5ec40`](https://github.com/jbuffin/skills/commit/6b5ec40256059b86d6343900a986e03bd244de39) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore's `state.md` gets a fixed format: `key: value` lines under the mode heading, and tables for units, the acceptance trace and non-blocking findings, each row keyed by its first column. The new `state-set.sh` edits one field per call and prints nothing, and refuses an unknown row or column or a status outside the table's set. The coordinator now changes those parts only through it, and edits the prose sections with its file-editing tool, never `python3` heredocs or `sed -i`, which took hundreds of calls in a 13-unit run. A `state.md` from before this change isn't migrated: `state-set.sh` refuses its old sections.

## 2.2.0

### Minor Changes

- [#130](https://github.com/jbuffin/skills/pull/130) [`4d7e765`](https://github.com/jbuffin/skills/commit/4d7e765d0946903b6fef464728b5d089e51f944a) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore caps review at two rounds per unit. Round 1 is the full review, with the unit's only security review. Round 2 is one fresh reviewer on the fix range: it checks that each fix-job item was fixed, and only HIGH findings block. Whatever is left goes to a human in the round-cap PR comment, HIGH first. The new `review-round.sh` counts each unit's rounds in `rounds.tsv` and refuses a third, so the cap holds. Over 91 reviewed units, 43% had gone three or more rounds and five went past the old cap of 3, mostly on MEDIUM findings that the previous fix had introduced.

## 2.1.0

### Minor Changes

- [#120](https://github.com/jbuffin/skills/pull/120) [`0462d06`](https://github.com/jbuffin/skills/commit/0462d06ecfe91dbe715533c5befd01320f355470) Thanks [@jbuffin](https://github.com/jbuffin)! - Add autopilot mode to Commodore for unattended Admiral runs. With `ADMIRAL_AUTOPILOT=1` or a launch text starting with `--autopilot`, Commodore takes the recommended default on low-stakes calls, puts each high-stakes call in one inbox question item and stops `partial`, and leaves a review PENDING for the inbox. It resumes from `/commodore resume <run-name>` once the answers land. When `ADMIRAL_REPORT` is set, every run now publishes an Admiral report.

## 2.0.1

### Patch Changes

- [#90](https://github.com/jbuffin/skills/pull/90) [`0ec3557`](https://github.com/jbuffin/skills/commit/0ec35578d0fd1da164c996c13b37dc19af422583) Thanks [@jbuffin](https://github.com/jbuffin)! - Teammates no longer run full test suites at the same time. agent-teammates' `evidence.sh` takes a team-wide lock while its command runs and logs how long it waited, and the teammate contract sends every full suite, type check and build through it. Commodore's test writer runs only its new tests, the implementer runs only the files it's changing until its proofs, and the profile caps each test command's workers. Two parallel Jest runs had used 10–15 GB and run an 18 GB Mac out of memory.

## 2.0.0

### Major Changes

- [#86](https://github.com/jbuffin/skills/pull/86) [`53f5a55`](https://github.com/jbuffin/skills/commit/53f5a5555d9a1c9e65b480fa92158715a7f6638f) Thanks [@jbuffin](https://github.com/jbuffin)! - Commodore resolves each role's skills from override files instead of the profile's free-text line: user-global `~/.config/commodore/roles.json`, the repo's committed `.commodore/roles.json`, and the run's own `roles.json`, set only from the engineer's prompt or what they say while the profile is written (ADR 0004). Each file maps a role to an ordered `skills` list and optional `instructions`. The new `commodore/scripts/role-skills.sh` resolves them and prints the profile's table, and drops a skill the harness can't load, using the new optional `has-skill` driver operation and the `SKILL_PREFIX` (`/` or `$`) declaration. Breaking: Commodore no longer defaults to `/code-review` or `/security-review`, and the profile's free-text skill line is gone. Each role section in `roles.md` is split into a contract that always applies and a minimal fallback. With no security role skill, no security reviewer is launched, the run's decision batch asks the engineer to approve that, and `team-preflight.sh` warns about it.

### Minor Changes

- [#87](https://github.com/jbuffin/skills/pull/87) [`9594a31`](https://github.com/jbuffin/skills/commit/9594a3170f88214ec74652eda82622000bdf43c0) Thanks [@jbuffin](https://github.com/jbuffin)! - agent-teammates drivers gain an optional `list-skills <team-dir>` operation. It prints one `<name><TAB><file>` line for each skill the harness can load for the run's repo. Each driver's `has-skill` and `list-skills` now share one search in `skills.zsh`, so the two always agree. A new incubator skill, `setup-commodore`, uses it to write Commodore role-override files interactively.

- [#88](https://github.com/jbuffin/skills/pull/88) [`fb184b8`](https://github.com/jbuffin/skills/commit/fb184b84f04601757fa160e99e155ff6ead737ce) Thanks [@jbuffin](https://github.com/jbuffin)! - Promote `setup-commodore` out of the incubator into `skills/engineering`, so `npx skills add` and the Claude Code plugin install it next to `commodore`. It walks you through choosing the skills for each Commodore role and saves the role-override file for just you or for the whole repo.

### Patch Changes

- [#87](https://github.com/jbuffin/skills/pull/87) [`9594a31`](https://github.com/jbuffin/skills/commit/9594a3170f88214ec74652eda82622000bdf43c0) Thanks [@jbuffin](https://github.com/jbuffin)! - The Claude Code agent-teammates driver's `has-skill` and `list-skills` now find every installed plugin's skills: a project-scoped plugin no longer stops the search and drops the plugins listed after it. They also find the plugins and skills synced from claude.ai (`plugins/synced/`, `skills/synced/`), so Commodore role skills from those sources resolve instead of being dropped as missing.

- [#82](https://github.com/jbuffin/skills/pull/82) [`9f27d4e`](https://github.com/jbuffin/skills/commit/9f27d4ee0b265eac93141de05c2405331a95986d) Thanks [@jbuffin](https://github.com/jbuffin)! - Copilot writer teammates can run the skill scripts again. Copilot's path guard refused `evidence.sh` (and `secret-run.sh` and `push-branch.sh`) because they live outside the writer's added directories, so `verify-report.sh` always said `unverified` for a Copilot writer. Writer launches and resumes now also get `--add-dir` for the agent-teammates scripts directory and for `PREFLIGHT_SCRIPTS` and `TEAM_SCRIPTS` from `team.env`. Read-only runs keep their flags. `drivers/copilot/preflight` runs a second, writer turn that calls `evidence.sh` and fails, naming the path guard, when it can't. The Copilot reference lists the directories (checked on Copilot CLI 1.0.96) and adds a security caveat: a writer can now edit those scripts.

## 1.3.0

### Minor Changes

- [#64](https://github.com/jbuffin/skills/pull/64) [`d4d1933`](https://github.com/jbuffin/skills/commit/d4d19336e9961f18eee53246d5ba3d471d06e33b) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` detects a run started in Codex (`CODEX_THREAD_ID` set) and `team-init.sh` writes a Codex `team.env`: `HARNESS=codex`, `MODEL=gpt-6.1-sol`, a `MODEL_<ROLE>` and an `EFFORT_<ROLE>` per role, and no `ADVISOR`, `PERMISSION_MODE` or `CLAUDE_CONFIG_DIR` line. A run with both `CLAUDECODE=1` and `CODEX_THREAD_ID` still exits 7. Launching Codex teammates and the Codex guidance come in later changes; until then a Codex run's driver operations exit 5. Claude runs are unchanged.

- [#65](https://github.com/jbuffin/skills/pull/65) [`2640401`](https://github.com/jbuffin/skills/commit/26404017d4a2c40de18ef426ec415b09f3204968) Thanks [@jbuffin](https://github.com/jbuffin)! - Codex teammates can be launched, re-tasked, watched, tailed and closed. `agent-teammates` has a Codex driver (`scripts/drivers/codex`) with `launch`, `send`, `status`, `tail`, `stop` and `preflight`. Each turn runs as `codex exec` or `codex exec resume` in its own background process group; read-only roles get a read-only sandbox with `--ignore-rules` (an allow rule would run its command outside the sandbox) and the driver writes their report marker after a completed turn, writers get workspace-write with network access and the run's `reports/` directory. `launch-teammate.sh --role <role>` now hands `EFFORT_<ROLE>` to the driver's `launch` as `TEAMMATE_EFFORT` (empty without `--role`); the Claude driver ignores it and its launch is unchanged. The Codex preflight checks that `~/.codex/rules` has the `git add` and `git commit` rules writers need (read-only roles need none) and fails with the exact line to add. It also fails when the run's repo sets `core.hooksPath` to a relative path or to a directory inside a worktree or the run's `reports/`, and warns when it can't check. The `git add` and `git commit` rules run those commands outside the sandbox, so a Codex writer can run code of its own through them (a nested repo's hooks or `core.fsmonitor`, a rewritten `.git` file) and effectively has the engineer's permissions; the `core.hooksPath` check narrows only the tracked-hooks route and doesn't cover every writable root (`/tmp` and `$TMPDIR` aren't checked) (follow-up [#66](https://github.com/jbuffin/skills/issues/66)). Read-only roles run with `--ignore-rules`, which also skips any `forbidden` rule of the engineer's.
  
  `watch-teammates.sh --until-event <max-min> <team-dir>` is a bounded run for a coordinator with no Monitor tool: it polls once a minute, exits 0 right after the poll that printed an event, or prints `WATCH timeout <max-min>` after that many polls. Its BLOCKED counts and alert times persist in `<team-dir>/.watch-state`, so reruns neither repeat a DONE nor reset the BLOCKED and 10-minute rules. A read-only Codex teammate's launch prompt now says its sandbox is read-only and that its final message is its report. `launch-teammate.sh`'s usage text no longer describes only Claude.
  
  The Codex driver hardens read-only reports and `stop`: codex writes the report to a private path in the team directory, and the wrapper renames it and the marker into `reports/` so a planted symlink is replaced rather than followed. `stop` also ends tool commands that run in their own process group. The preflight ignores commented-out rules, reads `decision` by name, and fails a needed command that a `forbidden` or `prompt` rule covers.

- [#67](https://github.com/jbuffin/skills/pull/67) [`91fec06`](https://github.com/jbuffin/skills/commit/91fec060d3df108ac765fb8231d0e1f1c80470e7) Thanks [@jbuffin](https://github.com/jbuffin)! - Codex runs are supported end to end. `agent-teammates` and `commodore` each get a `references/harness-codex.md`. agent-teammates' covers turn-based re-tasking with `retask.sh`, the sandbox per role, how a read-only teammate reports (its final message is its report and the driver writes the marker), the two `git` rules in `~/.codex/rules` that writers need, the bounded watchdog (`watch-teammates.sh --until-event`), where sessions live, that those two rules run outside the sandbox so writers effectively run with the engineer's permissions (follow-up [#66](https://github.com/jbuffin/skills/issues/66)), why read-only roles launch with `--ignore-rules`, the commands never to run in place of `close-teammate.sh`, and what to do when a launch fails (there is no `NO_BG` on Codex). commodore's gives the default model and effort per role, the capability rule on Codex, the advisor as n/a, and a "where commodore says X, on Codex do Y" list.
  
  The teammate contract gains Codex read-only variant lines: a read-only Codex teammate writes no files, has no `.proof`, and a Codex coordinator escalates a problem it can't move forward without an advisor. The README and the `agent-teammates` description name Codex as supported. The `commodore` description drops the harness, is shorter, and says when to use it.
  
  Both Codex references now list the known limits of Codex teammates and the caveats to settle before a run: writers run with the engineer's permissions through the `git` rules ([#66](https://github.com/jbuffin/skills/issues/66)), the read-only sandbox doesn't cover the MCP servers in the user's Codex config, a writer can replace a read-only report (so check every one against its events log), the sandbox follows `--read-only` rather than `--role`, and what that means for the review mission's target steward. ADR 0003 now says the driver passes the sandbox on resume as `-c sandbox_mode`, since `codex exec resume` has no `-s`.

- [#72](https://github.com/jbuffin/skills/pull/72) [`77b4714`](https://github.com/jbuffin/skills/commit/77b4714eec618f6cc0ee19d39b30952c58cb3a85) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` detects a run started in Copilot CLI (`COPILOT_CLI=1`), as does agent-teammates' `detect-harness.sh`, and `team-init.sh` writes a Copilot `team.env`: `HARNESS=copilot`, `MODEL=claude-sonnet-5.5`, a `MODEL_<ROLE>` and an empty `EFFORT_<ROLE>` per role, and no `ADVISOR`, `PERMISSION_MODE` or `CLAUDE_CONFIG_DIR` line. A run with both `CLAUDECODE=1` and `COPILOT_CLI=1` now exits 7 instead of starting as Claude. The Copilot driver records the role's effort at launch and passes `--reasoning-effort <effort>` on launch and every resume only when it is set. Claude and Codex runs are unchanged.

- [#69](https://github.com/jbuffin/skills/pull/69) [`ccf39a4`](https://github.com/jbuffin/skills/commit/ccf39a4f07d0e6ae0ac42d5e45fa4eafbd10aada) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates` has a Copilot CLI driver (`scripts/drivers/copilot/`), so a run with `HARNESS=copilot` in `team.env` can launch, re-task, watch, tail and close Copilot teammates. It is turn-based (`LIVE_MESSAGING=0`, `SEND=script`): each turn is a `copilot -p` run in its own process group with a fixed `--session-id`, and `retask.sh` resumes that session. Every run passes a trimmed `--available-tools` list and `--no-ask-user`. Read-only roles get no write tools, and the driver saves their final message as `reports/<name>.md` and touches the marker. Writer roles get `--allow-all-tools` with pushes, PR merges and creates, `gh api` and `gh issue` denied. These flags are guardrails, not a sandbox: the new `references/harness-copilot.md` covers the current setup (`HARNESS=copilot` set by hand) and the security caveats, including that a read-only teammate can write into the team directory through `git log --output=`. The preflight fails when `copilot` is missing or a headless turn prints nothing, and there is no advisor probe, so `team-preflight.sh` prints `ADVISOR n/a (copilot)`. Detection and the `team-init.sh` defaults come later; Claude behaviour is unchanged.

- [#73](https://github.com/jbuffin/skills/pull/73) [`fb456ff`](https://github.com/jbuffin/skills/commit/fb456ffd1b140e4ef5598cb7ac5aa4624ac41917) Thanks [@jbuffin](https://github.com/jbuffin)! - Copilot CLI runs are documented end to end. commodore gets a `references/harness-copilot.md`, and agent-teammates' is brought up to date. agent-teammates' covers the `team.env` settings `team-init.sh` writes for Copilot (including `EFFORT_<ROLE>`, passed as `--reasoning-effort` only when set), turn-based re-tasking with `retask.sh`, the permission flags per role, the security caveats (a read-only teammate's allowed `git` commands accept `--output=<file>`, so `--read-only` is a guardrail and not a boundary, and read-only Copilot teammates stay off untrusted input until Copilot's OS sandbox lands), the bounded watchdog (`watch-teammates.sh --until-event`), where sessions live (`~/.copilot/session-state/`, kept on stop, no delete command), and the commands never to run in place of `close-teammate.sh`. commodore's gives the default model per role, the capability rule, the advisor as n/a, who is live, fix rounds and the read-only roles. The `agent-teammates` team.env table gains an `EFFORT_<ROLE>` row, and the README lists Copilot CLI as supported with its requirements.

- [#51](https://github.com/jbuffin/skills/pull/51) [`f832aab`](https://github.com/jbuffin/skills/commit/f832aabac0419ade15886ed892a00411af6f187b) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates` has a new `retask.sh <team-dir> <name> <message-file>` that gives a teammate its next job through the driver's `send` operation on harnesses that declare `SEND=script`, then records the re-task so the old `.done` marker stops counting. It refuses unregistered and closed teammates and a missing or empty message file, exits 5 when the driver has no `send`, and on a `SEND=tool` harness (Claude) sends nothing and says to use the harness's tool and then `retasked.sh`. The driver contract's `send` text now fits turn-based harnesses: it resumes the session if its process has exited and returns once the job has started. Claude re-tasking is unchanged.

### Patch Changes

- [#60](https://github.com/jbuffin/skills/pull/60) [`13ea390`](https://github.com/jbuffin/skills/commit/13ea390424f3b95636dc13731e5b9bda0d812e91) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` re-tasks live teammates the way `agent-teammates`' re-tasking section says, so fix rounds work on turn-based (`SEND=script`) harnesses too. Phase 2 of `mission-build.md` has one rule for every re-task, and step 5 writes the merged findings to a file and defers to that section instead of naming one harness's path. The verify-FAIL line in `SKILL.md` re-tasks the same way, and the implementer and steward roles in `roles.md` no longer assume messages. Claude re-tasking is unchanged.

- [#78](https://github.com/jbuffin/skills/pull/78) [`77758e8`](https://github.com/jbuffin/skills/commit/77758e8a2eb2611e4193e6f90f50e300a8214556) Thanks [@jbuffin](https://github.com/jbuffin)! - The Copilot references say plainly that `--read-only` is a guardrail and not a boundary: a read-only teammate's allowed `git log`, `git show` and `git diff` accept `--output=<file>` and write any path the engineer can, so read-only Copilot teammates stay off untrusted input until Copilot's OS sandbox lands. The checksum and baseline procedure is gone from agent-teammates' Copilot reference, and commodore's "Fix rounds" points there instead. The `EFFORT_<ROLE>` row is the single source for the effort value, commodore's Copilot defaults table drops its effort column, and the settings text tells the coordinator to keep `MODEL` set. The `STALL` pointers in both agent-teammates harness references link to the Watch section, and the teammate-contract note in `SKILL.md` follows the run's `LIVE_MESSAGING` value and `ADVISOR n/a`.

- [#74](https://github.com/jbuffin/skills/pull/74) [`bf0f4df`](https://github.com/jbuffin/skills/commit/bf0f4dfecd01bbb6d905fda404aa8f276f8f84d9) Thanks [@jbuffin](https://github.com/jbuffin)! - Text fixes across the team skills. `agent-teammates` lists `send` among the driver operations and states the `LIVE_MESSAGING=0` contract-pasting note once, with the Codex and Copilot references pointing at it and at the `STALL` row. `commodore` states the capability rule once in `roles.md`, and its PR-feedback mission checks the advisor only where the harness has one. `run-preflight` points to where the Codex and Copilot equivalents of allow rules are documented.

- [#70](https://github.com/jbuffin/skills/pull/70) [`6cb923c`](https://github.com/jbuffin/skills/commit/6cb923cb5db7b2d5069506868c485f4ab37dbaae) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`' description no longer names the supported harnesses, which the harness references and drivers already list. It also drops a repeated close instruction and says plainly what to do when a turn-based teammate stalls.

- [#75](https://github.com/jbuffin/skills/pull/75) [`d29abb0`](https://github.com/jbuffin/skills/commit/d29abb093536ffdd0683c957aaafa71e3208eb85) Thanks [@jbuffin](https://github.com/jbuffin)! - The driver contract moves to `agent-teammates/scripts/drivers/CONTRACT.md`, and each `driver.env` keeps only its own values. `tail` on Claude and Copilot prints the last N tool lines and then the latest message, as the contract says, and Copilot's `tail` skips a malformed line. Codex `launch` and `send` stop with "codex is not on PATH" when the CLI is missing. Copilot `launch` exits 5 for a malformed `TEAMMATE_EFFORT` (anything outside letters, digits, `.`, `_` and `-`, or starting with `-`) and passes any other value to the CLI, which validates it. `team-init.sh` writes `REPO` without the old `WORKTREE` alias (old `team.env` files still work), and Codex `.state` files no longer record `PERM`.

- [#77](https://github.com/jbuffin/skills/pull/77) [`3369fb7`](https://github.com/jbuffin/skills/commit/3369fb7796a76a20f57853bca31f96f9bd3a71b4) Thanks [@jbuffin](https://github.com/jbuffin)! - Copilot `launch` checks the shape of `TEAMMATE_EFFORT` instead of a fixed list of values, so efforts a newer Copilot CLI accepts work without a driver change. Claude `launch` stops with "claude is not on PATH" when the CLI is missing, instead of blaming the session list.

- [#62](https://github.com/jbuffin/skills/pull/62) [`9d56e14`](https://github.com/jbuffin/skills/commit/9d56e142727f94c5ed69cc904ec796116c0d2925) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates`' watchdog table now sends `DONE` (unverified) and `BLOCKED` to the re-tasking paragraph instead of saying "message it", and on `STALL` with `LIVE_MESSAGING=0` tells the coordinator to close the teammate with `close-teammate.sh` and relaunch it fresh instead of nudging. `commodore` states the re-task job-file rule once (`<run>/prompts/<name>.job-<n>.md`, written with the file-writing tool) for every mission, and the implementer role says "end your turn" instead of "wait for". Claude behaviour is unchanged.

## 1.2.0

### Minor Changes

- [#44](https://github.com/jbuffin/skills/pull/44) [`83df522`](https://github.com/jbuffin/skills/commit/83df5225e597d8ddff3bdaf8e926038f5fe45c3d) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-teammates` and `commodore` are now harness-aware, with Claude Code the supported harness today (Codex and Copilot CLI are planned, [#9](https://github.com/jbuffin/skills/issues/9)). `team-init.sh` detects the harness from where the run starts and writes `HARNESS` to `team.env`, and the Claude calls live in a driver under `agent-teammates/scripts/drivers/claude/`. The skill text is harness-neutral and reads `references/harness-<HARNESS>.md` for anything Claude-specific: sending work with SendMessage, running the watchdog under Monitor, the default model per role, and the advisor. The teammate contract has `LIVE_MESSAGING=1` and `LIVE_MESSAGING=0` variants. Claude runs behave as before.

## 1.1.0

### Minor Changes

- [#34](https://github.com/jbuffin/skills/pull/34) [`cd56724`](https://github.com/jbuffin/skills/commit/cd56724014ac7789d4498f4b281a086646567fda) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` now works out the run's mission (`build`, `review` or `pr-feedback`) from what you point it at, confirms it with you before launching any teammate, and records it in `state.md`. Explicit wording such as "build [#17](https://github.com/jbuffin/skills/issues/17)" overrides detection. The existing flow is now the build mission, unchanged, and lives in `references/mission-build.md`.

- [#34](https://github.com/jbuffin/skills/pull/34) [`cd56724`](https://github.com/jbuffin/skills/commit/cd56724014ac7789d4498f4b281a086646567fda) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` now runs a PR-feedback mission when you point it at your own open PR, even when only CI is failing; it no longer runs your own PR as a build mission. A new read-only `triager` role (`--role triager`, `MODEL_TRIAGER=opus` in a fresh `team.env`) sorts every unresolved review thread, top-level review comment and failing check into fix, push back, needs your call or already done, and drafts the push-back replies. You see people's and bots' feedback grouped separately, approve the fixes, answer every needs-your-call item and approve every reply before you leave. The fixes then run through the usual review loop and CI in existing-PR mode and are pushed with the run's push wrapper. After that, the approved replies are posted, fixed items cite their commit, fixed bot threads are resolved, and people's threads stay open. Nothing else is posted, not even at the review-round cap. Feedback that arrives during the run is listed in the final report and not acted on.

- [#34](https://github.com/jbuffin/skills/pull/34) [`cd56724`](https://github.com/jbuffin/skills/commit/cd56724014ac7789d4498f4b281a086646567fda) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` now runs a review mission when you point it at someone else's open PR, including one from a fork. It creates detached worktrees on the PR's head (read-only for the reviewers), stops for your go-ahead when the repo's Claude Code project settings set anything beyond `permissions` deny and ask rules, when it defines MCP server commands, or when the PR changes agent config such as `CLAUDE.md` or `.claude/`, launches a fresh reviewer and security reviewer for one round on the PR's full range, who never run the PR's code, and adds the target steward only when the PR changes something a user would touch. Phase 1 skips Keychain secrets, push allow rules and the implementer probe. You get merged findings and a recommended verdict first, and nothing is posted until you approve. It then posts one GitHub review with inline comments, as `COMMENT` unless you choose `APPROVE` or `REQUEST_CHANGES`. The run never commits or pushes to the PR's branch. A finding on a file whose path contains a quote or a newline is kept in the review body, unverified and with the file name flagged.

### Patch Changes

- [#34](https://github.com/jbuffin/skills/pull/34) [`cd56724`](https://github.com/jbuffin/skills/commit/cd56724014ac7789d4498f4b281a086646567fda) Thanks [@jbuffin](https://github.com/jbuffin)! - `commodore` now writes a `result:` line into `state.md` when a run ends, and treats a run with that line as finished: it doesn't resume it, and a new run never reuses its directory. A new request checks only a run directory you name.

## 1.0.0

### Major Changes

- [#27](https://github.com/jbuffin/skills/pull/27) [`412f924`](https://github.com/jbuffin/skills/commit/412f924ee74594c3cfdafa84f75168b53c5e1ee1) Thanks [@jbuffin](https://github.com/jbuffin)! - Rename the `agent-team-build` skill to `commodore`. `/agent-team-build` (`/jasonbuffin:agent-team-build`) no longer exists, so call `/jasonbuffin:commodore`. The skill's behaviour, scripts and references are unchanged. A run started before the rename keeps the old resolved paths in its `team.env` (`SKILL=…/agent-team-build`, `TEAM_SCRIPTS=…`), because plugin installs are versioned.

## 0.3.0

### Minor Changes

- [#19](https://github.com/jbuffin/skills/pull/19) [`3dc121b`](https://github.com/jbuffin/skills/commit/3dc121bb0d96da37d02ab9196b6515b2aac22289) Thanks [@jbuffin](https://github.com/jbuffin)! - Choose each teammate's model by role. `launch-teammate.sh` takes `--model` and `--role` in any order, reads `MODEL_<ROLE>` from `team.env`, and refuses a launch with no model for its role. `REQUIRE_ROLE=1` makes a forgotten flag fail. `agent-team-build` records a model per role in the profile and writes the defaults into `team.env`.

- [#19](https://github.com/jbuffin/skills/pull/19) [`3dc121b`](https://github.com/jbuffin/skills/commit/3dc121bb0d96da37d02ab9196b6515b2aac22289) Thanks [@jbuffin](https://github.com/jbuffin)! - `agent-team-build` adds a security reviewer that runs in every review round alongside the reviewer, with merged, source-labelled findings, blocking and non-blocking severities, new profile security fields, and a `MODEL_SECURITY_REVIEWER` default in `team.env`. Both `agent-team-build` and `agent-teammates` now limit concurrency to two teammates that write, plus the steward; read-only teammates don't count.

- [#19](https://github.com/jbuffin/skills/pull/19) [`3dc121b`](https://github.com/jbuffin/skills/commit/3dc121bb0d96da37d02ab9196b6515b2aac22289) Thanks [@jbuffin](https://github.com/jbuffin)! - Give every teammate Claude Code's built-in advisor. In `agent-teammates`, `launch-teammate.sh` passes `--advisor $ADVISOR` (default `opus`, `none` turns it off) on every launch. The teammate contract asks for an `## Advisor consults` section in every report, and the common brief says when to consult. `team-preflight.sh` probes the advisor once per distinct teammate model with the new `advisor-probe.sh` and warns `ADVISOR OFF` where it didn't come on; `agent-team-build` tells the engineer before launching and reads the consults.

## 0.2.2

### Patch Changes

- [#5](https://github.com/jbuffin/skills/pull/5) [`803252f`](https://github.com/jbuffin/skills/commit/803252f8a8c65c80477062ac8d234d140ca7a88e) Thanks [@jbuffin](https://github.com/jbuffin)! - The skills are now MIT licensed ([#4](https://github.com/jbuffin/skills/pull/4)). Versions and this changelog are now managed with Changesets.

## 0.2.1

Versions up to here were bumped by hand, before Changesets.

- [#3](https://github.com/jbuffin/skills/pull/3): authoring guidelines in `AGENTS.md`, lint CI (shell, Markdown, Python, workflows, plugin, discovery) and a local denylist pre-commit hook.
- [#2](https://github.com/jbuffin/skills/pull/2): the engineering team skills explain themselves when one is used without the others.
- [#1](https://github.com/jbuffin/skills/pull/1): adds `agent-team-build`, `agent-teammates`, `run-preflight` and `target-evaluation`.
