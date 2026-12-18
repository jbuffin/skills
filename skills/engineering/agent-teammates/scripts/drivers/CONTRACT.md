# Driver contract

Every harness has a folder here (`claude/`, `codex/`, `copilot/`), and one **host driver**, `admiral/`, is chosen by where the run lives instead of by its harness. Each holds a `driver.env` and one Python file per operation, `<op>.py`. The shared scripts run an operation through `drv` (`drv.py`), which runs `<op>.py` with the caller's interpreter (`sys.executable`). A missing operation (no `<op>.py`) makes `drv` return 9 with a message on stderr, which the callers map to exit 5. Operations must never exit 9 themselves. `team_env.py` selects `admiral/` when `ADMIRAL_SHIP` is non-empty (from the caller's environment or `team.env`); every other run uses `drivers/<h>` for the teammate's harness `<h>` (see "The teammate's harness"; `<h>` is `HARNESS` unless a crew member is locked). Inside a host, the host decides how teammates are launched, messaged, watched and stopped, and `HARNESS` names the run harness while a teammate runs on its own harness `<h>` (the run's unless locked). The host driver runs that harness's driver for the operations the host doesn't own (`has-skill`, `list-skills`, `advisor-probe`, and the transcript read in `tail`). Every teammate in a host is a crew boat. The coordinator reads the declarations through the harness reference; the shared scripts don't source `driver.env`, except that `retask.py` and `harness-available.py` read its `SEND=` line.

## The teammate's harness

A run has a harness (`HARNESS` in `team.env`), and each teammate has its own: the run's unless a crew member is locked to another. `launch-teammate.py` picks it (`--harness`, else `HARNESS_<ROLE>` from `team.env`, else `HARNESS`) and records it as column 6 of `teammates.tsv` (`name id epoch|closed viewer workdir harness`; a five-column row means the run's `HARNESS`; `retask.py` keeps a row's shape, and `close-teammate.py` writes the column). Every later script (`retask.py`, `close-teammate.py`, `teammate-tail.py`, `watch-teammates.py`) reads that column and runs the teammate's driver. Every driver call carries `TEAMMATE_HARNESS=<the teammate's harness>` in its environment, and the driver reads `TEAMMATE_HARNESS` where it once read `HARNESS`. An unset `TEAMMATE_HARNESS` means the run's `HARNESS`. `watch-teammates.py` calls `status` once per driver in use, with `TEAMMATE_HARNESS` set to one of that driver's harnesses. Treat column 6 as untrusted: `select_driver` accepts only `^[a-z0-9-]+$` naming an existing `drivers/<h>/` other than `admiral`, and a bad value skips that teammate: `close-teammate.py` prints a message and goes on to the next name, and `watch-teammates.py` prints `WATCH <name> has a bad harness in the registry; skipped`. It never exits 5 for the registry; only a bad `--harness` or `TEAMMATE_HARNESS` does.

## Declarations

Each harness driver's `driver.env` sets three values and holds nothing else the contract cares about:

- `LIVE_MESSAGING`: `1` when a live teammate can be sent new work, so the coordinator keeps its session open between rounds. `0` when a teammate works one turn at a time. The admiral driver declares `1`, which holds for every teammate inside a ship, whatever its harness.
- `SEND`: `tool` when sending is a harness tool call (the driver has no `send` operation), `script` when `retask.py` calls the driver's `send`.
- `SKILL_PREFIX`: what goes before a skill's name to invoke it: `/` (Claude Code, Copilot CLI) or `$` (Codex). commodore's `crew.py cast` reads this line from `drivers/<h>` for the harness each cast member runs on. A host driver omits it and defers to the run harness's.

## Operations

`<team-dir>` is the run directory; the driver reads its `team.env` (parsed by `team_env.py`, never sourced) for its own settings. Every operation exits 0 on success; a non-zero exit is the shared script's exit code.

### launch

`launch <team-dir> <name> <workdir> <model> <prompt-file> <read-only: 0|1>`

Starts a background session named `<name>` in `<workdir>` (an existing directory) on `<model>` (empty only when `TEAMMATE_MEMBER` is set: the launch names no model), told to read `<prompt-file>`, and opens a viewer pane if `team.env` asks for one. On success prints line 1 `<session-id> <viewer-ref|->`, then the lines to show the engineer after the "launched" line. Failure prints a message and exits:

- 1: sessions couldn't be listed, the session started with no id, the harness CLI isn't on `PATH`, or the admiral driver refuses the teammate (on Windows under `ADMIRAL_AUTOPILOT=1`, a Codex or Copilot one).
- 2: no background session can run. The last line starts `NO_BG:` and names what to do instead. A host driver never exits 2, because the host is the only way to start a teammate there.
- 5: a live session already has `<name>`, or the harness refuses an input, such as a malformed `TEAMMATE_EFFORT` (Copilot does).

Optional input: the environment variable `TEAMMATE_EFFORT`, set on every launch call (empty when the launch has no `--role` or the role has no `EFFORT_<ROLE>` in `team.env`), is the reasoning effort for harnesses that take one. Drivers may ignore it.

Optional input: the environment variable `TEAMMATE_ROLE`, set on every launch call (empty without `--role`), is the teammate's role. The admiral driver passes it to Admiral as the crew boat's `--role`; other drivers ignore it.

Optional input: the environment variable `TEAMMATE_MEMBER`, set on every launch call (empty without `--member`), is the Admiral crew member to launch as. Only the admiral driver reads it: it passes `--member` to Admiral, which applies the member's model, instructions and notes, and exits 5 for a name outside Admiral's member slug rule or an Admiral without `--member`. Admiral's own refusals exit 1. `launch-teammate.py` refuses `--member` before any driver call when there is no Admiral ship.

Drivers that start a harness read `SECRET_BACKEND` from `team.env` themselves, on `launch` and again on `send`, through `Team.secret_backend()`, which refuses a name that isn't a secret backend. The harness's shell gets it as `AGENT_TEAM_SECRET_BACKEND`, by a flag (claude `--settings` env, codex `-c shell_environment_policy.set.AGENT_TEAM_SECRET_BACKEND`) or, where the harness has no flag, through its process environment (copilot). A driver that builds a harness's environment from the caller's does it with `team_env.child_env()`, which drops a bare `SECRET_BACKEND` (run-preflight's `references/secret-backends.md` says why). A driver that can't carry it launches unchanged: the admiral driver gives it to codex boats only, because `admiral crew launch` has no way to set a boat's environment, so claude and copilot boats don't get it.

### status

`status <team-dir>`

Prints one line per known session: `<session-id> <status> <state> <last-activity-epoch|->`, `-` for an empty value; exits 3, printing nothing, when the sessions can't be listed. Only `<session-id>`, `<state>` and `<last-activity-epoch>` are read (`watch-teammates.py`); `<status>` is unused and may be `-`. `<last-activity-epoch>` is when the session last did anything, however the driver finds out; `-` when unknown, and `STALL` then never fires for that session. The watchdog acts on `<state>`, and a session with no row counts as `missing`:

- `working`: the session is mid-turn; `STALL` fires when its last activity is older than `STALL_MIN`.
- `blocked`: its turn ended, or it waits on a prompt; two polls in a row fire `BLOCKED`.
- `done`: its turn ended normally; counts like `blocked` (no `.done` marker yet).
- anything else: resets the `BLOCKED` count and fires nothing but `STALE`.
- `stopped`, `failed`, `missing`, `retired`: the session is gone; `GONE` fires, even after a fresh `.done` marker (the marker still hides `BLOCKED`, `STALL` and `STALE`). `retired` means the harness stopped an idle session to free memory, leaving it finished (`done`) and no longer active, and can start it again with `resume`. A harness whose process exits when a turn ends must report that as `blocked` or `done`, never `stopped` or `failed`.

### tail

`tail <team-dir> <label> <session-id> <n>`

Prints a `transcript: ...` line, then the session's last `<n>` tool calls as `TOOL` lines and its latest message as one `SAID` line, as plain text. The admiral driver prints a Codex or Copilot crew boat's transcript path and its last `<n>` lines raw instead, each cut to 300 characters, because those harnesses' tails can't read a crew boat's transcript. `<label>` is the name or id the engineer typed, for the message when nothing is found (exit 3).

### stop

`stop <team-dir> <session-id>`

Stops the session without removing anything it created. Exits 0 if it was running, non-zero if not.

### send

`send <team-dir> <session-id> <message-file>`

Reserved for drivers that declare `SEND=script` (read by `retask.py`). Gives the session `<message-file>` as its next job, resuming it if its process has exited. Returns once the job has started, without waiting for the turn to end, and exits non-zero if it couldn't start the job. Drivers with `SEND=tool` have no `send` operation; the coordinator sends through the harness's own tool.

### resume

`resume <team-dir> <session-id> <workdir> <message-file>` (optional)

For a `SEND=tool` driver whose `status` can report `retired`. Starts the retired session again in `<workdir>` with the options its launch used, told to read `<message-file>`, and exits 0 only once the original session is live again, not merely once the harness started something. `retask.py` calls it only when `status` reports the session `retired`, then records the re-task; a non-zero exit records nothing and is `retask.py`'s own. A driver without `resume` leaves `retask.py` at exit 4.

### advisor-probe

`advisor-probe <team-dir> <model>`

Prints `ADVISOR ON <model>`, `ADVISOR OFF <model>: <reason>` or `ADVISOR SAME-FAMILY <model>` as its last line; exits 0 on all three. `SAME-FAMILY` means `<model>` is in the same family as `ADVISOR` (`advisor_family.py`), so it has no advisor by design: the driver starts no session and checks nothing else first. It is neither ON nor OFF. A driver with no `advisor-probe` makes `team-preflight` print `ADVISOR n/a (<harness>)`.

### has-skill

`has-skill <team-dir> <name>` (optional)

Exits 0 when the harness can load the skill `<name>` (a bare name, no prefix) for the run's repo (`REPO` in `team.env`), and 1 when it can't. It looks wherever the harness finds skills: the repo, the user's own skills, installed plugins and the skills built into the CLI. It reads `team.env` and writes nothing. commodore's `crew.py cast` drops a skill this rejects. A driver without `has-skill` makes every named skill count as available, with a warning.

### list-skills

`list-skills <team-dir>` (optional)

Prints one `<name><TAB><file>` line for each skill the harness can load for the run's repo, sorted by name, each name once. The names are the ones `has-skill` accepts, by bare name, so build both from one search (the Claude driver's `claude_lib.py`, the Codex driver's `codex_lib.py`, the Copilot driver's `copilot_lib.py`). `<file>` is the skill's `SKILL.md`, or another file with a `description:` line such as a Copilot agent's `.agent.yaml`, and `-` when no file describes it, as for a skill built into the Claude Code CLI. It reads `team.env` and writes nothing. `setup-commodore` lists candidate role skills with it.

### available

`available <team-dir>` (optional)

Exits 0 when a teammate can run on `TEAMMATE_HARNESS` in this run, and 1 when it can't, printing one reason line on stdout. A line starting `WARN` on stdout is passed through with exit 0, for a check the driver can't settle (the admiral driver prints `WARN  can't confirm a codex dock for ship <ship>` when it can't read the fleet). Reads `team.env`, writes nothing. The harness drivers check that their CLI is on `PATH`; the admiral driver also checks that Admiral is on `PATH` and, for Codex, that the ship's fleet has a `codex` key, and on Windows under `ADMIRAL_AUTOPILOT=1` it refuses Codex and Copilot, as its `launch` does. `harness-available.py <team-dir> <harness>` calls it and first refuses a lead that can't message the teammate outside Admiral (`SEND=tool` on a different harness than the run's). A driver without `available` counts as available, with `WARN  harness <h> has no available operation`. commodore's `crew.py cast` and `team-preflight.py` call `harness-available.py` for each locked harness.

### preflight

`preflight <run-dir>` (optional)

The harness's own runtime checks: prints `OK` / `WARN` / `FAIL` lines, exits 1 if any is `FAIL`.

## Per-session state

A driver may keep its own files per session under `<team-dir>` (name them after the driver, e.g. `<team-dir>/<harness>-<session-id>`). `launch` must record there whatever the driver's re-tasking (`send` or `resume`) needs that `teammates.tsv` doesn't hold: the read-only flag, the model and the workdir.

The admiral driver keeps `<team-dir>/admiral-<name>` for a read-only Codex or Copilot boat: its harness and when it got its current job; `send` moves that time forward. `status` saves the newest closing message written after the session received that job as `reports/<name>.md` and creates `reports/<name>.done`, replacing both when a later one appears. Such a report lands only while something polls `status`, such as `watch-teammates.py`.
