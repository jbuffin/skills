<!-- The hero image is the title, so there is no top-level heading. -->
<!-- markdownlint-disable-next-line MD041 -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/hero-light.png">
  <img alt="jbuffin/skills: agent skills" src="docs/images/hero-light.png" width="1280">
</picture>

Personal collection of agent skills ([Agent Skills spec](https://agentskills.io)), installable with the
[`skills` CLI](https://github.com/vercel-labs/skills) or as a Claude Code plugin.

## Skills

### Engineering

| Skill | What it does |
| --- | --- |
| `commodore` | Entry point for team work: works out the mission from what you point it at, then runs it as chief of staff over teammates, each on the model its role calls for, in git worktrees. The build mission plans units, briefs, builds, reviews independently and evaluates on the real target, delivered as a PR, a gh stack or fixes to an existing PR. The review mission reviews someone else's PR and posts one GitHub review once you approve it. The PR-feedback mission triages the comments and failing checks on your own PR, fixes what you approve and posts the replies you approve. Type `/commodore`; it doesn't load on its own. |
| `agent-teammates` | Launches, watches, re-tasks and closes teammates as background agent sessions on the harness the run starts in (Claude Code, Codex and Copilot CLI are supported), with a report-and-marker contract, a watchdog and proof checks. |
| `run-preflight` | Before an unattended run, settles secrets (the platform's secret store), allow rules, environments and decisions, then proves them with a probe. |
| `target-evaluation` | Evaluates a change on its real target (device, browser against stage, deployed API, clean install) with light checks and full evaluations. |
| `setup-commodore` | Picks installed skills for each Commodore role with you, drafts how they combine, and saves them as crew member files for just you or for the whole repo. |
| `retro` | Reviews one Admiral panel's autopilot Commodore runs, finds stops and engineer edits that repeat, and proposes one change per finding, with a draft PR only for a skill edit. |
| `crew` | Offers your crew members at hand-off moments (a PR, a review, tests, a doc) and launches them as teammates through agent-teammates, asking first unless autopilot is on. Does nothing on event ships or in teammate sessions. |

## Layout

```text
skills/<category>/<name>/    Promoted, grouped by category (e.g. engineering). Discovered and
                             installed by `npx skills add`.
incubator/<name>/SKILL.md    In development. Not in a discovery path, and marked
                             `metadata.internal: true` as a second guard.
templates/SKILL.template.md  Starting point used by scripts/new-skill.sh.
templates/AGENTS.template.md Generic AGENTS.md starting point for other repos.
scripts/                     new-skill, promote, validate, and the check-* scripts.
docs/                        Agent docs (docs/agents) and ADRs (docs/adr).
.githooks/                   Optional pre-commit hook.
.claude-plugin/              Plugin marketplace manifest (Claude Code, Copilot CLI, Codex).
skills/.claude-plugin/       Plugin manifest. The plugin root is skills/, so installs copy only
                             promoted skills.
.changeset/                  Pending changesets; they become CHANGELOG.md entries on release.
.github/ISSUE_TEMPLATE/      Issue forms: skill problem, skill idea.
```

## Install

```bash
# list / install promoted skills
npx skills add jbuffin/skills --list
npx skills add jbuffin/skills --skill <name>
npx skills add jbuffin/skills            # all promoted skills
```

In PowerShell, use `npx.cmd skills add …` instead: its default execution policy blocks `npx.ps1`.

As a plugin, from a shell (Claude Code, Copilot CLI or Codex):

```bash
claude plugin marketplace add jbuffin/skills
claude plugin install jasonbuffin@jbuffinskills

copilot plugin marketplace add jbuffin/skills
copilot plugin install jasonbuffin@jbuffinskills

codex plugin marketplace add jbuffin/skills
codex plugin add jasonbuffin@jbuffinskills
```

Or inside a Claude Code session, type `/plugin marketplace add jbuffin/skills`, then
`/plugin install jasonbuffin@jbuffinskills`, then restart Claude Code to load the skills.
To try an incubator skill without promoting it, point the CLI at its folder:

```bash
npx skills add ./incubator/<name>
```

## Prerequisites

### Engineering team skills

`skills/engineering/` holds four skills that work together (`retro` is a fifth that borrows from `commodore`, see below): `commodore` (the orchestrator),
`agent-teammates`, `run-preflight` and `target-evaluation`.

`commodore` starts every run by working out its mission from what you point it at, and confirms it
with you before anyone starts. A spec, an issue or a request is a build mission. Someone else's PR is a
review mission: one read-only round, and one GitHub review posted only after you approve the findings.
Your own PR is a PR-feedback mission: a triager sorts its review comments and failing checks, you decide
and approve every reply before you leave, and the fixes and replies land on the PR.

- **Install all four together.** `commodore` runs scripts from the other three by sibling path, so
  `npx skills add jbuffin/skills --skill commodore` alone leaves it broken. The plugin route always
  installs all four.
- **`retro` uses `commodore`'s scripts when both are installed.** It publishes its report, inbox items and
  answers through `commodore/scripts/admiral-io.py` by sibling path. Installed alone, it falls back to `cp` for
  the report and writes its questions to `notes.md` instead of the inbox.
- **A supported platform,** with its packages. See [Platforms](#platforms).
- **Claude Code with background sessions, Codex, or Copilot CLI.** These are the supported harnesses. The
  harness is detected from where the run starts. On Claude Code, teammates run as `claude --bg`
  sessions and are watched with `claude agents`. Run `claude` once in the target repo and accept the trust
  prompt, or launches fail with "Workspace not trusted". Without background sessions, teammates fall back to
  in-process subagents. On Codex, they run as background `codex exec` turns, one turn at a time, and need
  prefix rules in `~/.codex/rules` (see `agent-teammates/references/harness-codex.md`). On Copilot CLI, they run as background `copilot -p`
  turns, one turn at a time. Copilot CLI must be on `PATH` and signed in, and its permission flags are
  guardrails, not a sandbox (see `agent-teammates/references/harness-copilot.md`). A Copilot CLI started from a
  Claude Code shell inherits `CLAUDECODE=1`, so `team-init.py` exits 7 with "more than one harness detected":
  unset it, or start Copilot from a plain shell.
- **`gh-stack` 0.2.0 or later** for stack mode: `gh extension install github/gh-stack`. Also installable
  as a skill (`npx skills add github/gh-stack`), which the stack mode reads if it's there.
- **Optional:** `cmux` (macOS only) or `tmux` (when the lead runs inside tmux) for viewer panes on each teammate
  (`VIEWER` in `team.env`, Claude only).
- **Crew members.** Each role is filled by a crew member: a Markdown file with the role, its skills, an optional
  model and the instructions for combining them. Commodore ships a built-in member per role with no skills, so
  each role runs a minimal fallback and the security reviewer runs only with a skill. Put your own members in
  `~/.config/commodore/crew/` (just you) or `.commodore/crew/` (everyone on the repo), for example
  `.commodore/crew/scribe.md` with `skills: [pr, unslop]` and a body of "Draft with pr, then run unslop." A
  `roles.json` from an earlier version is no longer read: convert it once with
  `setup-commodore/scripts/convert-roles.py <roles.json> <crew-dir>`. `/setup-commodore` writes members with you.
  The format is in `commodore/references/crew-members.md`, the layers in `commodore/SKILL.md` (Crew members) and
  `docs/adr/0007-crew-members-are-layered-markdown-files.md`.

`commodore/scripts/team-preflight.py` checks most of this at the start of a run.

#### Platforms

Every platform needs `git`, `gh` (logged in with `gh auth login`), Python 3.9+ and `curl`.

| Platform | Secret backend | Extra packages | Notes |
| --- | --- | --- | --- |
| macOS | Keychain | none | The Command Line Tools `python3` is enough. |
| Linux desktop | `secret-tool` | `libsecret-tools`, plus bubblewrap for Codex | x86_64 or arm64. CI runs on `ubuntu-latest`. |
| Linux headless | `keyctl`, then `systemd-creds` | `keyutils`, or systemd 256 or later for `systemd-creds`, plus bubblewrap for Codex | See Claude Code's [first-run gates](skills/engineering/agent-teammates/references/harness-claude.md#before-the-first-launch). |
| WSL2 | As Linux | As Linux | Behaves as Linux. Keep the repo on the Linux filesystem, not under `/mnt/c`. |
| Windows 11 (x64, arm64) | `wincred` for console and RDP logons, `dpapi` for an SSH logon | Git for Windows, plus Python 3.9+ from `winget install Python.Python.3.13` | Claude Code lead, tested in Git Bash (not required; see [the watchdog](skills/engineering/agent-teammates/references/harness-claude.md#run-the-watchdog)). Codex and Copilot leads from PowerShell are supported. Run a Codex lead from a console or RDP session, not SSH ([why](skills/engineering/agent-teammates/references/harness-codex.md#sandbox-per-role)). Copilot over SSH needs [a token](#copilot-over-ssh-on-windows). Store each secret from the same kind of logon the run uses: a `wincred` item stored at the console can't be read over SSH, while a `dpapi` item reads from both. |

On Linux, the secret backend is detected in this order: `secret-tool` (libsecret, plus a running Secret
Service such as GNOME Keyring or KWallet, with its collection unlocked), then `keyctl` (keyutils; its keys are
lost on reboot), then `systemd-creds`. `AGENT_SECRET_BACKEND` overrides detection, and there is no plaintext fallback. See
[detection order](skills/engineering/run-preflight/references/secret-backends.md#detection-order).

Codex teammates on Linux need bubblewrap (`bwrap`) for Codex's sandbox. Where AppArmor restricts user
namespaces, add the AppArmor profile for bwrap rather than lifting the restriction. See
[the Codex preflight's checks](skills/engineering/agent-teammates/references/harness-codex.md#the-codexrules-lines).

##### Copilot over SSH on Windows

On native Windows over key-auth SSH there is no Credential Manager, so Copilot can't reach the engineer's sign-in. Store a fine-grained token with only the **Copilot Requests** permission as `agent-team/copilot/github-token`, or set `COPILOT_GITHUB_TOKEN`. If you also set `GH_TOKEN` so Copilot's own `gh` calls work, every Copilot teammate inherits it and its repo rights, so use a token scoped to the repos the run needs.

## Workflow

```bash
scripts/new-skill.sh my-skill      # scaffold incubator/my-skill
# ...iterate...
scripts/validate.sh                # frontmatter, plugin categories, README list, versions, links, script modes
scripts/promote.sh my-skill engineering   # move to skills/engineering/, drop internal flag
npm install && npx changeset       # describe the change and pick patch / minor / major
```

### Releases

Versions and `CHANGELOG.md` are managed by [Changesets](https://github.com/changesets/changesets). Merging
a PR doesn't release anything: its changeset waits on `main` until you decide to release.

1. Run the release workflow by hand: Actions → release → Run workflow, or `gh workflow run release.yml`.
   It opens or refreshes a "Release skills" PR from the pending changesets. That PR bumps `package.json`,
   copies the version into `.claude-plugin/marketplace.json` and `skills/.claude-plugin/plugin.json` (`scripts/sync-plugin-version.mjs`) and
   writes the changelog.
2. Approve the PR's CI run. The PR is opened by the Actions token, so GitHub holds its checks until
   someone approves them: the "Approve workflows to run" button on the PR, or

   ```bash
   gh run list --branch changeset-release/main --json databaseId,conclusion \
     --jq '.[] | select(.conclusion=="action_required") | .databaseId'
   gh api -X POST repos/jbuffin/skills/actions/runs/<id>/approve
   ```

3. Merge the PR once the checks pass. The push to `main` tags the release `v<version>`.

## Checks

CI (`.github/workflows/validate.yml`) runs on every pull request and on pushes to `main`. A new commit on a pull
request cancels the run in progress.

| Job | What it checks |
| --- | --- |
| validate | `scripts/validate.sh`, including that both plugin manifests match the `package.json` version |
| shell | `shellcheck` on bash scripts outside `skills/` and `incubator/` |
| markdown | `markdownlint-cli2` (line length off, see `.markdownlint-cli2.jsonc`) |
| python | `ruff check` and `ruff format --check` (see `ruff.toml`) |
| evals | the script tests in `evals/` (see [`docs/agents/testing.md`](docs/agents/testing.md)), on four runners. `ubuntu-latest` proves they pass on Python 3.9 with no zsh. `macos-latest` runs every test with the stock bash 3.2. `windows-latest` (Python 3.9) and `windows-11-arm` (Python 3.11) run the tests of ported scripts with the default `core.autocrlf=true` checkout, skip the unported ones with a reason, and run a ported skill's entry commands from PowerShell |
| workflows | `actionlint` |
| plugin | `claude plugin validate .` |

Other workflows:

| Workflow | What it does |
| --- | --- |
| `release.yml` | Run by hand: opens the Changesets release PR. On every push to `main`: tags the version if it has no tag yet |
| `needs-info.yml` | Daily: closes issues still labeled `needs-info` 14 days later. A reply removes the label and puts the issue back in `needs-triage` |

### Local pre-commit hook

```bash
git config core.hooksPath .githooks
```

The hook runs `scripts/validate.sh` and `scripts/check-denylist.sh --staged`. The denylist check reads
`.denylist` at the repo root, one case-insensitive regex per line, and blocks any commit that adds a
match. It's for names that must never land here, like employers and internal systems. `.denylist` is
gitignored, because committing it would publish the very names it keeps out, so CI can't run this check.

## Contributing

Issues are welcome; pull requests aren't accepted. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
