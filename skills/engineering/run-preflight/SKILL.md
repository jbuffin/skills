---
name: run-preflight
description: Pre-flight for an unattended run. List what only the engineer can give (secrets, allow rules, environments, data the run may write, decisions), store secrets in the secret store, and prove each gated action with a probe. Use when the user is about to leave a run unattended or overnight.
---

# Run pre-flight

An unattended run fails at the first thing only the engineer can give it, like a password, a permission prompt or a decision. And it fails while they're asleep. One denied file read a few hours in can leave the whole run waiting until morning. Pre-flight finds every one of those things while the engineer is still at the keyboard, settles it, and proves it's settled.

A requirement counts as settled only once it has actually been exercised. Someone saying yes isn't enough.

`<skill-dir>` is this skill's folder; write it as a literal absolute path in every command and rule.

On Windows, run `python` in place of `python3`. If `python` or `python3` is not found, or is the Microsoft Store stub (exit 9009, or 49 in Git Bash, with "Python was not found"), stop and tell the user to install Python 3.9+ (on Windows: `winget install Python.Python.3.13`); don't try `py -3` or another spelling.

## 1. Requirements manifest

Walk through the plan step by step, including every agent's actions within each step, and write `requirements.md` in the run directory (one you choose, or the one an orchestrating skill gives you). It lists everything the run can't provide for itself. Done when every agent action in the plan either maps to a row or needs nothing from the engineer.

| Kind | Examples | Settled by |
| --- | --- | --- |
| Secrets | a stage test user's password, API tokens; `agent-team/claude/oauth-token` when Claude Code teammates have no login of their own | the engineer storing them (section 2) |
| Accounts and data | a test user with several tenants, or enough records for the scenarios | the engineer confirming, or choosing scenarios the data supports |
| Shared data the run writes | stage records a test changes, uploads, sent messages | named test records, a way to reset them, and the engineer's OK |
| Target | the device, browser or environment the work is evaluated on, who else uses it, what must not be touched | the `target-evaluation` skill, and telling other sessions to stay off it |
| Build environment | which backend or config the build under test points at, and that the accounts exist there | reading the build's config where the agents will build it (an ignored env file that a fresh worktree lacks is the usual miss), then the probe |
| Manual target changes | settings the target won't let an agent change, like an OS setting or a device mode the scenarios need | the engineer making them before leaving, asked for in the same batch |
| Tools | the CLIs, SDKs and extensions the run calls | `python3 <skill-dir>/scripts/preflight.py` |
| Gated actions | installs and deploys, typing or passing credentials, `gh pr create/edit/comment/ready`, force-pushes to the run's branches, writes to external systems (ticket trackers, chat) | allow rules (section 3), approved in the batch (section 4), then the probe (section 5) |
| Decisions | anything only the engineer can decide: product behavior, departures from the design, scope, PR state | one batch (section 4) |
| Availability | when the engineer will be away | a plan where nothing in that window needs them |

## 2. Secrets go in a store

The engineer stores each secret in their own terminal, outside the session. Typing it into the session or a `!` command leaves the command line in a transcript.

```bash
python3 <skill-dir>/scripts/secret-store.py <service>
# asks for the value without echo; replaces an existing item and keeps its account
```

Name the services per project and environment, like `agent-team/<project>/stage-test-pass`, with no spaces, quotes or backslashes. A value is one line of printable ASCII (no tab or carriage return, though piped input may end in a newline or CRLF); it can be longer than 128 characters, up to 2560 bytes with `wincred`. The store exits 1 when it can't reuse the existing item's account, or when the service holds more than one item; delete the old items, then store again. Agents use secrets only through this skill's helpers, which read the secret store and hand the value straight to whatever consumes it. Every other skill's secret rule points here. `python3 <skill-dir>/scripts/secret-run.py <service> <ENV_VAR> -- <command…>` runs a command with the secret in one environment variable. That fits a UI-test run that fills a field from the environment, an API script, or a CLI. It exits with the command's code, or 3 when the item is missing or, on the Keychain, unreadable, 1 when the secret backend fails, 4 when there is no secret backend and 5 on bad arguments.

`python3 <skill-dir>/scripts/secret-backend.py` names the secret backend. It detects the macOS Keychain, then Secret Service (`secret-tool`), then keyctl, then systemd-creds. On Windows it picks Credential Manager (`wincred`), or DPAPI-protected files (`dpapi`) when the session can't reach Credential Manager, as over SSH. `op`, `pass` and `bw` are used only when `AGENT_SECRET_BACKEND` names them. Where it exits 4 there is none, and no plaintext fallback exists: plan each sign-in as a step the engineer does before leaving. Each backend's package, item mapping and limits are in [references/secret-backends.md](references/secret-backends.md).

If a target needs a secret typed in rather than passed, write a helper of the same shape: secret store straight to the consumer, value never printed. Or make that sign-in a step the engineer does before leaving. If the engineer already uses a password manager CLI, set `AGENT_SECRET_BACKEND=op`, `pass` or `bw` so the helpers read from it. The rule doesn't change. The value goes from the store to its consumer and never passes through a model.

On macOS, the first Keychain read from a new process can pop up an "allow access" dialog. Have the probe trigger it while the engineer is there to click Always Allow.

If the engineer pastes a secret into chat anyway, keep it out of every file, brief, log and message you write. Tell them to store it the way shown above, and to think about rotating it, since it's now in the transcript. Treat a plaintext credentials file left over from an earlier run the same way. Move it to the secret store, delete the file, and remove any allow rule that pointed at it.

## 3. Allow rules

Draft the exact `permissions.allow` rules the manifest needs, and nothing more. Walk every gated action and every command that drives the target: installs, setting changes, file pulls off a device, typing a secret. A permission classifier also judges actions by category, such as credential use or changing a shared resource, so a command that looks harmless still needs its rule. For example:

```text
Bash(python3 <skill-dir>/scripts/secret-run.py agent-team/<project>/stage-test-pass STAGE_PASS -- <the UI test command>:*)
Bash(<the target's install or deploy command>:*)
Bash(gh pr create --draft:*)  Bash(gh pr edit:*)  Bash(gh pr comment:*)
Bash(<a push wrapper that pins the refspec> <run>:*)
```

Pin each `secret-run.py` rule to one service, one variable and one consumer command, and add one rule per consumer. A prefix rule on the helper alone, `Bash(python3 <skill-dir>/scripts/secret-run.py:*)`, is the one to refuse. The command runs from the tail of the helper's arguments, so it approves any command with the secret already exported (`… -- sh -c 'echo $STAGE_PASS'` would print it). The same goes for any helper that runs the command after its `--`.

`secret_win.py` gets no rule and agents never run it: its `read` prints the secret, and the helpers load it themselves. `secret-store.py` gets none either, since only the engineer runs it.

For Claude Code and Codex, every other script gets its own prefix rules, never a rule for bare `python` or `python3`. Draft these with the helper, not by hand:

```bash
python3 <skill-dir>/scripts/allow-rules.py <rule-form> <script-skill-dir> <script.py>...
```

`<rule-form>` is `claude-bash`, `claude-powershell` (Claude Code's PowerShell tool) or `codex`; draft one for each shell tool the run's agents use. `<script-skill-dir>` is the base directory the harness reports for the skill that owns the scripts. It prints each script's rules and exits 5 on a script that gets no rule. In the Claude forms a no-space Windows path gets a pair per script, unquoted and quoted, because Claude matches only a rule's own quoting. It refuses only run-preflight's own secret scripts, so another skill's script that runs the command after its `--` (such as agent-teammates' `evidence.py`) gets no drafted prefix rule: in the Claude forms, hand-write one pinned to that command. A `codex` rule is user-level: it runs its script outside the sandbox for every Codex session (see agent-teammates' `references/harness-codex.md`, the `~/.codex/rules` lines), so write no `prefix_rule` for a script that reads or writes a path a writer can change, since a writer could run its own code through it.

Copilot CLI has no per-script rule. For an unattended Copilot lead, draft its one rule and its `--add-dir` flags with the helper: every skill directory whose scripts the lead runs (the base directory the harness reports for each, such as commodore, agent-teammates and run-preflight), then the run directory. Add `--secrets` when the manifest has a Secrets row:

```bash
python3 <skill-dir>/scripts/allow-rules.py copilot unattended <script-skill-dir>... --run-dir <run-dir> [--secrets]
```

It prints the rule, `shell(python)` on Windows and `shell(python3)` on macOS and Linux, then one `--add-dir <dir>` line per directory, then the `WARN` lines that go into the batch with them. Launch the lead with the printed flags: `copilot -p … --no-ask-user --allow-tool '<rule>' --add-dir <dir> …`. Copilot's path guard refuses a script or run directory outside the lead's working directory even when the shell rule matches, and a `trustedFolders` entry didn't lift it on Copilot CLI 1.0.128. An attended Copilot lead gets no proposed rule, since Copilot's own prompt handles it. A read-only teammate never gets `shell(python)` or `shell(python3)`, which would let it run any code.

On Windows, script rules and the commands agents type, in either shell, share one spelling: `python` and the `C:/…` path with forward slashes, so turn backslashes in the reported base directory into forward slashes before typing a script path; a command typed with backslashes matches no rule. Type a script path that has a space in double quotes, not single quotes, as the drafted rule does: `python "C:/Users/a b/skill/scripts/x.py"`. Hand-written `secret-run.py` rules follow the same spelling and pairing. Path rules (Read, Edit, Write) keep each harness's own spelling: Claude Code `//c/…`, Copilot CLI `C:\…`. A rule that doesn't match what agents type shows up as PROMPTED or DENIED in the probe; fix it in the batch.

Force-pushes go through a wrapper that pins the refspec to the run's own branches, such as commodore's `push-branch.py`. A prefix rule on `git push --force-with-lease origin <branch-prefix>*` also matches `origin <branch-prefix>x:main`, which force-pushes main.

Rules match the literal command, so agents make every call bare: one command, run directly by its literal absolute path, with no `;`, `&&`, pipes, `source` or shell variables. For a skill's script that is the interpreter and the path exactly as the drafted rule writes them. Write the paths exactly the way the agents will type them, because a symlinked skills folder resolves to a different path. Where a permission classifier judges actions by their description, add the plain phrasing the environment accepts, such as "pass the stage test user's password to the UI tests via the secret helper". The `Bash(...)` examples above are Claude Code's. For Codex and Copilot CLI permissions, see agent-teammates' `references/harness-codex.md` and `references/harness-copilot.md` (Permissions per role). Done when every gated action in the manifest has a rule. The engineer approves them in the section 4 batch, and then you write them to settings.

## 4. One batch of decisions

Ask the engineer one question (AskUserQuestion, or a single message) that covers the run's ground rules, the allow rules from section 3, the manual target changes, and every decision you can see coming, each with a recommended default. A Copilot lead's `shell(python)` or `shell(python3)` rule gets its own line, followed by the `--add-dir` directories and the warnings: any Python code can run; each `--add-dir` lets the lead read and write everything in that directory (a skill directory is the whole installed skill, not only `scripts/`, and what the lead writes in a skill folder stays there for later sessions); and, on a separate line when the run has secrets, the lead can read every secret in the run, not only through the pinned consumers. Done when every decision is answered and recorded wherever the run keeps its state, and the approved rules are in settings.

## 5. Static checks, then the probe

`python3 <skill-dir>/scripts/preflight.py <dir-or-env-file>` runs the static checks. It covers tools (a missing or Store-stub Python fails), `gh` auth, the repository and base branch, and whether CI actually runs on the run's branches. `scripts/ci-branch-check.py` does that last check, since a filter naming only the base branch skips every stacked PR above the first. It also checks the target URL, the secret backend and whether the secret items exist, and whether plaintext credential files or secret literals have crept into the run's files. The script's header lists the settings it reads; it reads them as data, so `$VAR` and `~` stay literal, and it records the secret backend it found as `SECRET_BACKEND` in the settings file. A process gets that name as `AGENT_TEAM_SECRET_BACKEND`, never as `SECRET_BACKEND`, which libsecret reads itself.

Then comes the probe. It's an agent with the same runtime, model and permission mode as the run's real agents (in a team run, launched with the agent-teammates skill). It performs each gated action once, harmlessly, and reports each one as OK, DENIED or PROMPTED along with the exact message. Your own permissions as coordinator prove nothing here, because other sessions get judged separately. The probe does all of these:

- for an unattended Copilot lead, runs one harmless script from each drafted skill directory plus one call that reads the run directory, so any missing `--add-dir` shows as DENIED. Per skill, run a script that prints its usage line and exits when given no arguments (check by running it once; for example `allow-rules.py` in run-preflight, `evidence.py` in agent-teammates, `schema-check.py` in commodore). For the run directory, run `python3 <skill-dir>/scripts/preflight.py <run-dir>`; a run that prints OK or FAIL lines counts as OK (it was reached), and only a refusal is DENIED. Type `python` and the `C:/…` forward-slash path on Windows, as in section 3. Start this probe with a bare `copilot -p "<run the scripts>" --no-ask-user --allow-tool '<rule>' --add-dir <dir> …` carrying exactly the printed lines and nothing else, from a working directory outside those directories, and not through the agent-teammates Copilot driver, whose own `--add-dir <team-dir>`, scripts directories and `--allow-all-tools` would mask a missing grant
- reads each secret item with `python3 <skill-dir>/scripts/secret-run.py <service> PROBE -- python3 -c pass` (`-- python -c pass` on Windows), on every secret backend, never onto the screen
- confirms the build under test points at the intended environment (the served bundle's or the config's API host), since a build that silently falls back to another environment makes valid credentials fail
- installs or deploys a throwaway build to the target, clears any install dialog, and removes the build
- drives the target once the way the run will, like a tap and a screenshot, a page load and a console read, or one API call
- passes a dummy secret item through whichever helper the target uses
- runs `gh pr view` on an open PR, and opens a throwaway draft PR only if the engineer agrees
- force-pushes one of the run's own branches through the same push command the run will use, while the push can't lose anything (a branch with no commits yet, or one already up to date)
- does a read with each external CLI, plus a write on a sandbox item if one exists
- runs a 2-minute wait loop in the agents' own shell tool and confirms its turn didn't end
- writes its report, then its done marker

The probe records a denial and carries on with the next action, so one pass surfaces every gate. Fix every DENIED or PROMPTED line in one batch with the engineer, then probe again, until the report comes back clean.

## 6. The all-clear

Tell the engineer in so many words what's settled, what the run will do without them, what ends it, roughly how long it'll take, and what would make it stop and wait. Then tell them they can leave.
