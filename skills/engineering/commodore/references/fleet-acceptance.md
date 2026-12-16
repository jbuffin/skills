# The fleet's risk acceptance

Run `python3 <team>/fleet-acceptance.py <harness>` for `copilot` and `codex` before you put the decision batch together, when the run uses that harness in either way:

- an unattended run on it;
- on any harness, a crew member locked to it (`HARNESS_<ROLE>` in `team.env`).

Run every check that applies before you act on any of them. Each prints one line:

- `accepted: <risk ids>`, `no list` or `not in a ship`: do what that harness's own section says ([Copilot](harness-copilot.md#the-fleets-risk-acceptance), [Codex](harness-codex.md#the-fleets-risk-acceptance)).
- `not accepted: <new risk ids, or why the record can't be read>`: stop before you launch anyone. Tell the engineer what the line names, and to accept that harness's risks for this fleet in Admiral's Accept sheet. Under autopilot, make [the autopilot stop](#the-autopilot-stop).

## The autopilot stop

File no question item. Under `## Autopilot calls` in `state.md`, record one call for each harness that isn't accepted, with the line the helper printed in the backticks:

```text
- <harness> risk acceptance for this fleet? — stakes: high — reason: `<line>` — cost: null — open: re-run fleet-acceptance.py <harness>
```

In the Admiral report's `assumptions`, write it as `stopped: <harness> risk acceptance for this fleet`. Then [end the run](../SKILL.md#ending-a-run) as `partial`, with the line as its `why`. The open call keeps the run unfinished, so `/commodore resume <run-name>` resumes it.

## Resuming an autopilot stop

The call has no inbox item and takes no answer. For each open one, run the helper again for its harness, and follow this whether or not autopilot is on now:

- `accepted`: mark the call applied.
- Any other line: keep the call open and stop again the same way, with the new line as the `why`.

When every such call is applied, replace the old `result: partial` line and carry on to the decision batch.
