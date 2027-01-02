# Glossary

**Review round**: one pass of review over a unit. Round 1 reviews the unit's diff; round 2, the last, is a fix check, which confirms the fixes landed without reviewing the unit again. _Avoid_: review cycle, iteration.

**Fix check**: review round 2. A fresh fix checker looks only at the range since round 1, `<reviewed SHA>..HEAD`, and the fix job. It reports each fix-job item as `fixed`, `partly` or `not fixed`, what the fixes themselves broke, and up to five notes on anything else. It isn't a second review. _Avoid_: second review, re-review.

**Fix checker**: the read-only teammate that runs the fix check, launched once per unit as `u<unit>-fix-checker` ([exceptions](skills/engineering/commodore/SKILL.md#launching-teammates)). It runs no role skills and no sub-agents and makes no advisor calls, and it has no fallback procedure. _Avoid_: round-2 reviewer.

**Security reviewer**: a read-only teammate, launched once per unit in review round 1 ([exceptions](skills/engineering/commodore/SKILL.md#launching-teammates)), that reviews the unit's diff only for security vulnerabilities, alongside the reviewer. _Avoid_: security auditor, security checker.

**Blocking finding**: a review finding at or above the profile's severity threshold in round 1, or, in the fix check, a HIGH finding the fixes introduced, which must be fixed (or handed to a human at the round cap) before the unit ships. A MEDIUM or LOW the fixes introduced isn't blocking, but it goes to a human. _Avoid_: must-fix, critical finding.

**Non-blocking finding**: a review finding below the threshold. It's recorded for the run's final summary, and the implementer may fix it if the fix is trivial. A note from the fix check is recorded the same way but never goes to the implementer, whatever its severity. _Avoid_: nit, minor finding.

**Mission**: what a commodore run is for, worked out from what the engineer points it at. It decides the run's task force. A mission is registered by its mission file: the built-in ones are build, review and PR feedback, and a **Saved mission** adds to them. _Avoid_: job, task type.

**Task force**: the set of roles a mission assembles for a run. _Avoid_: team composition, cast.

**Mission file**: the Markdown file that registers a mission, in the skill's `missions/` for a built-in one or in an override layer's `missions/` directory for a saved one: frontmatter naming its task force, builder, checker, stop rule and delivery, then the procedure as the body. `mission.py` reads it as text and never runs it. _Avoid_: mission definition, mission config.

**Ad hoc mission**: a mission Commodore designs for one run when no registered mission fits, written in the mission-file format into the run directory and checked with `mission.py validate`. It registers nothing, and only that run uses it. Unlike an **Ad hoc crew member**, it is kept for later runs only when the engineer answers a **Keep proposal** at the end of the run, which turns it into a **Saved mission**. _Avoid_: custom mission, temporary mission.

**Keep proposal**: the end-of-run offer to save a run's **Ad hoc mission** as a **Saved mission**: a question to the engineer outside Admiral, an entry in the Admiral report's `missions` inside it. It is not the ad hoc mission proposal the engineer confirms before the run starts.

**Saved mission**: a mission file kept in the user-global, fleet or repo layer's `missions/` directory, which `mission.py list` shows beside the built-in missions. It adds to them and is dropped with a warning when it is named like a built-in one. A run that uses it works from a validated copy in its run directory. _Avoid_: custom mission.

**Builder**: the role in a mission's task force that makes the mission's work: the implementer in build and PR feedback, the reviewer in review. It is a slot in the mission file, not a role of its own. Unlike the brief checker and the **Fix checker**, which are roles that check a brief or a fix, the builder produces what the checker checks. _Avoid_: implementer, author.

**Checker**: the slot in a mission file for who checks the builder's work: a role in the task force, or the engineer. It is never the builder. It is not a role: unlike the brief checker, which verifies one brief, or a **Fix checker**, which runs only the fix check, it names whoever signs off the mission's work as a whole. _Avoid_: reviewer.

**Triager**: a read-only teammate on a PR-feedback mission that sorts each review comment and failing check on the engineer's own PR into fix, push back, needs the engineer's call, or already done. _Avoid_: comment reviewer.

**Harness**: the agent CLI a run is started from (Claude Code, Codex or Copilot CLI). The coordinator and every teammate in the run use it, and it decides how teammates are launched, messaged, watched and stopped, unless a host driver decides instead. _Avoid_: runtime, backend, agent CLI.

**Platform**: the OS and session a run executes on (macOS, Linux desktop, Linux headless, Windows 11). It decides which secret backends are available and how processes are controlled, not how teammates are launched, which is the **Harness**. _Avoid_: OS, environment.

**Secret store**: where the engineer keeps a run's secrets, outside the repo and the session. _Avoid_: Keychain (as the generic word), vault.

**Secret backend**: the mechanism the run-preflight helpers use to reach the secret store on this platform: keychain, secret-service, keyctl, systemd-creds, op, pass, bw, wincred or dpapi. A run's settings file records it as `SECRET_BACKEND`, and processes get it as `AGENT_TEAM_SECRET_BACKEND`, since libsecret reads the bare name itself. _Avoid_: backend alone, store.

**Host driver**: a driver chosen by where the run lives, such as an Admiral ship, not by its harness. Inside a host, the host decides how teammates are launched, messaged, watched and stopped, and the run's harness is the one the host's teammates run. Inside Admiral, read-only Codex and Copilot teammates are still run by their harness driver. _Avoid_: platform driver, environment driver.

**Advisor**: a stronger model built into the harness and paired with a teammate's session, which sees the teammate's own transcript when the teammate consults it. A sub-agent the teammate has to brief or fork through its prompt is not an advisor, so a harness without one reports the advisor as not available. A teammate whose model is in the same family as the advisor has none by design: that is a third state, neither off (should have one and doesn't) nor not available. It never classifies autopilot calls: that is the **Advise call**. _Avoid_: second opinion, rubber duck, consultant.

**Advise call**: Admiral's per-ship judge call, `admiral advise`, which Commodore reaches through `admiral-io.py advise` to rate one autopilot call `low` or `high` stakes with a reason and a cost. It runs on the fleet's judge harness whatever harness Commodore runs on, and is not the **Advisor**. It is one step of Commodore's classifier, which also keeps the never-classified calls away from it. Only `low` takes the recommended default. _Avoid_: advisor call.

**Stack fallback**: a stack run shipping as plain branches instead of one gh stack, allowed only by the engineer's answer to the `stack-fallback` question. It is unrelated to a role's fallback procedure. _Avoid_: plain-branch mode, fallback alone.

**Role skill**: a skill a teammate in a role runs within its role contract. A crew member sets its role skills. A role can have several, run in order, or none. With none, the role follows its fallback procedure, except the security reviewer, which isn't launched, and the fix checker, which never has role skills and has no fallback. _Avoid_: role tool, persona skill.

**Role contract**: the part of a role that always applies, whatever role skill runs: its inputs, launch flags, scope, report, done signal, proofs and safety rules. A role skill or its instructions can't override it. _Avoid_: role rules, base prompt.

**Override layer**: one of the places a crew member or a mission is defined, in precedence order: built-in, fleet inside an Admiral ship or user-global outside one, repo, then, for crew members only, the run, which only the engineer's prompt or the launch can set. A member in a later layer replaces the one with the same name. A saved mission in a later layer replaces an earlier saved one, but adds to the built-in missions and never replaces one. _Avoid_: config level, scope, tier.

**Unit**: one slice of a run's work that ships as its own branch and PR, reviewed in its own review rounds. _Avoid_: task, chunk, slice.

**Acceptance trace**: the run's table mapping each acceptance criterion in the source of truth to the unit that owns it, the test or scenario that will show it, its status, and the evidence. _Avoid_: requirements matrix, checklist.

**Question item**: an item Commodore writes to its Admiral ship's inbox to ask the engineer one or more questions, each with options and a recommendation. The engineer answers it from the inbox, not in the session. _Avoid_: inbox question, needs-input line.

**Admiral report**: the JSON at `$ADMIRAL_REPORT` that Commodore publishes for its Admiral ship at the end of the build and of each PR-feedback run, overwriting the last. In version 2, each of its `prs` has a `url` and `closes`, an optional `mission` names the run's mission and whether it is ad hoc, and an optional `cast` lists each crew member used, its role and whether it is ad hoc. It isn't the final report, the text report to the engineer.

**Crew member**: a named, reusable definition of a teammate that fills one role: its role skills, instructions, model, optional harness lock, and when to pick it. The role contract applies whatever member fills the role. A role can have several members, and the lead picks one for each role its task force needs. A teammate at work is a crew member running. _Avoid_: agent definition, persona, crew type.

**Crew note**: a short fact a crew member learned and will need again, kept for that member alone once the engineer approves it, for the whole fleet or for one repo. It is knowledge, never reasoning: no verdicts, opinions on code quality, past review findings or accounts of what happened on a run.

**Custom role**: a role the engineer adds by basing it on an existing role, whose contract it takes. A custom role fills a role's slot at cast time and never appears in a mission file; it never adds a mission. _Avoid_: custom mission, new role type.

**Harness lock**: a crew member's setting that makes it always run on one harness, whatever harness the run started from. _Avoid_: harness preference.

**Ad hoc crew member**: a crew member the lead makes during a run because none fits a role. Only that run uses it until the engineer keeps it; the engineer can also edit it or drop it. _Avoid_: temporary member, draft crew.
