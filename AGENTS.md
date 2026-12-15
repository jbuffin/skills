# Working in this repo

This repo publishes agent skills. Each skill is a folder with a `SKILL.md` (YAML frontmatter + instructions).

## Lifecycle

- New skills start in `incubator/` via `scripts/new-skill.sh <name>`. Incubator skills keep
  `metadata.internal: true` and are never installed by `npx skills add`.
- A skill moves to `skills/<category>/` only via `scripts/promote.sh <name> <category>`. It removes the
  internal flag, adds the skill's row to the Skills table in `README.md`, and adds a new category to the
  `skills` array in `skills/.claude-plugin/plugin.json` (the plugin only loads categories listed
  there). Do not hand-move skills between trees.
- The plugin root is `skills/`. Keep symlinks out of it: Copilot CLI's plugin install fails on them.
- When you rename or remove a skill, update its row in the README Skills table yourself.
  `scripts/validate.sh` fails if a promoted skill has no row.
- When promoting or materially changing a skill, add a changeset (`npx changeset`; see `.changeset/README.md`).
  Don't edit `version` in `package.json` or the plugin manifests by hand; the release workflow does it.

## Writing skills

- Frontmatter `name` must equal the folder name (lowercase, hyphens, ≤64 chars). `description` says
  what the skill does and when to use it, ≤1024 chars. It's the only text an agent sees when deciding
  whether to load the skill.
- Set `disable-model-invocation: true` on skills that change shared systems (push, post, deploy, file
  tickets), so they run only when the user types `/<name>`.
- Write for an agent, not a human reader: imperative steps and concrete commands. Leave out background
  prose the agent can't act on.
- Keep skills narrow. If a skill covers two unrelated jobs, split it into two.
- Keep `SKILL.md` focused; put long reference material in `references/`, executables in `scripts/`,
  and static files in `assets/` next to it. Link to them instead of duplicating them.
- Scripts that ship in a skill are Python, keep LF line endings, are executable, and pass `ruff`.

## Tests

A test checks a behavior a caller can see: what a skill's script prints, writes or exits with. Refactoring the
script leaves it green. Markdown gets structure checks from `scripts/validate.sh` and review by a person, never a
test of its wording. Test each behavior once, at the lowest layer that sees it, and read
[`docs/agents/testing.md`](docs/agents/testing.md) before adding or changing a test.

## Comments

Match the comment density of the code around it; most functions need none. A comment says why, in one line: a
hidden constraint, an invariant, a workaround with its link, or behavior that would surprise a reader. Names and
code say what. A script's header holds exactly the usage lines it prints. Issue numbers, unit ids, spec sections,
commit hashes and history go in the commit or PR, where they don't rot. `scripts/check-comments.py` enforces this
rule through `scripts/validate.sh`.

## Checks and pull requests

- Run `scripts/validate.sh` before committing. CI runs it plus shell, Markdown, Python, workflow,
  and plugin checks (see the Checks section of `README.md`).
- When a PR changes a `SKILL.md`, say in the description what behavior changes for the agent.

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues on jbuffin/skills via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one root `GLOSSARY.md` plus `docs/adr/`. See `docs/agents/domain.md`.
