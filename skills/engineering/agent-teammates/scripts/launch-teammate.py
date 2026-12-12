#!/usr/bin/env python3
"""usage: launch-teammate.py [--read-only] [--model <model>] [--role <role>] [--member <member>] [--harness <harness>]
                          <team-dir> <name> <workdir|unit> [prompt-file]
Starts a teammate as a background session of its harness (drivers/<harness>) named <name>, in <workdir>, told to
read [prompt-file] (default <team-dir>/prompts/<name>.md). Registers "<name> <id> <epoch> <viewer|-> <workdir>"
in <team-dir>/teammates.tsv, plus the teammate's harness as a sixth column. <unit> is looked up in
<team-dir>/worktrees.tsv ("unit branch path") when it isn't a directory. With VIEWER=cmux|tmux in team.env, also opens
a pane attached to it where the harness has one.
Model: --model <model>, else with --role <role> the MODEL_<ROLE> from team.env (<ROLE> is the role uppercased, '-' and
'.' as '_'; unset or empty exits 5), else MODEL. With REQUIRE_ROLE=1 in team.env, a launch with none of --role, --model
and --member exits 5.
Harness: --harness <harness>, else with --role <role> the HARNESS_<ROLE> from team.env (same mangling as MODEL_<ROLE>),
else HARNESS (the run's); a name that isn't a harness with a driver exits 5 before any driver call. The driver gets it
as TEAMMATE_HARNESS.
--read-only keeps the teammate from editing files in <workdir> (a reviewer, a brief checker); how strictly, how it
gets its report out, the advisor and what exit 2 (no background session) means depend on the harness: see
references/harness-<harness>.md.
--member <member> launches it as that Admiral crew member (`admiral crew launch --member`) inside an Admiral ship: it
satisfies REQUIRE_ROLE=1, and without --model the launch names no model, so Admiral applies the member's. Admiral
refuses a harness that differs from the member's lock, so pass --harness <the lock>. Anywhere else it exits 5.
With --role, EFFORT_<ROLE> from team.env goes to the driver's launch as TEAMMATE_EFFORT (empty otherwise), and the
role itself as TEAMMATE_ROLE (empty without --role); the admiral driver names the crew boat's role with it.
"""

import os
import time

import drv
from team_env import Refusal, Team, column, git_toplevel, last_line_fields, main, usage, valid_name

OPTIONS = ("--model", "--role", "--member", "--harness")
POSITIONALS = 3


def parse(argv):
    opts, rest = {"--read-only": False}, list(argv)
    while rest and rest[0].startswith("--"):
        flag = rest.pop(0)
        if flag == "--read-only":
            opts[flag] = True
        elif flag in OPTIONS and rest and rest[0] and not rest[0].startswith("-"):
            opts[flag] = rest.pop(0)
        else:
            return None, None
    # a flag after a positional would otherwise be dropped, and a dropped --read-only launches a writer
    if not POSITIONALS <= len(rest) <= POSITIONALS + 1 or not all(rest[:POSITIONALS]):
        return None, None
    if any(arg.startswith("--") for arg in rest):
        return None, None
    return opts, rest


def choose_model(team, name, role, opts):
    if opts.get("--model"):
        return opts["--model"]
    if opts.get("--member"):
        return ""  # Admiral applies the member's model, or the dock's default
    if role:
        var = "MODEL_" + mangle(role)
        chosen = team.get(var)
        if not chosen:
            raise Refusal(
                f"{var} is unset or empty in {team.dir}/team.env; set it (or pass --model) before launching {name}"
                f" with --role {role}"
            )
        return chosen
    if team.get("REQUIRE_ROLE") == "1":
        raise Refusal(
            f"REQUIRE_ROLE=1 in {team.dir}/team.env: launch {name} with --role <role>, --model <model> or"
            " --member <member>"
        )
    return team.get("MODEL")


def mangle(role):
    return role.upper().replace("-", "_").replace(".", "_")


def choose_harness(team, role, opts):
    if opts.get("--harness"):
        return team.select(opts["--harness"], "--harness")
    var = "HARNESS_" + mangle(role) if role else ""
    if var and team.get(var):
        return team.select(team.get(var), var, f"{team.dir}/team.env")
    return team.select(team.harness, "HARNESS", f"{team.dir}/team.env")


def check_member(team, driver, name, member, read_only):
    why = ""
    if not team.ship:
        why = "there is no Admiral ship (ADMIRAL_SHIP is unset)"
    elif not driver.is_admiral:
        why = f"a {driver.th} teammate under ADMIRAL_AUTOPILOT=1 runs on its own driver, not an Admiral crew boat"
    elif read_only and driver.th != "claude":
        why = f"a read-only {driver.th} teammate runs headless on its own driver, not an Admiral crew boat"
    if why:
        raise Refusal(
            f"--member needs a launch through admiral crew launch, and {why}; put {member}'s instructions in the"
            f" prompt file and launch {name} with --role instead"
        )


def workdir_of(team, given):
    if os.path.isdir(given):
        return os.path.realpath(given)
    row = last_line_fields(team.dir / "worktrees.tsv", lambda f: column(f, 1) == given)
    found = column(row, 3)
    if not found:
        raise Refusal(f"no directory or registered worktree for '{given}'")
    return os.path.realpath(found)


def run(argv):
    opts, rest = parse(argv)
    if opts is None:
        return usage(__doc__)
    team_arg, name, where = rest[:POSITIONALS]
    prompt = os.path.realpath(rest[3] if len(rest) > POSITIONALS and rest[3] else f"{team_arg}/prompts/{name}.md")
    team = Team(team_arg)
    valid_name(name)
    # Choose the model and the harness before anything else, so a refused launch never calls the driver.
    role, member, read_only = opts.get("--role", ""), opts.get("--member", ""), opts["--read-only"]
    if role:
        valid_name(role)
    chosen = choose_model(team, name, role, opts)
    effort = team.get("EFFORT_" + mangle(role)) if role else ""
    driver = choose_harness(team, role, opts)
    if member:
        check_member(team, driver, name, member, read_only)
    team.secret_backend()
    workdir = workdir_of(team, where)
    # Anywhere inside the engineer's checkout counts, not only its top directory; a worktree has its own top level.
    repo = team.get("REPO")
    if repo and os.path.realpath(git_toplevel(workdir) or workdir) == os.path.realpath(repo):
        raise Refusal(f"refusing to start {name} in the repository's own checkout ({repo}); give it a worktree")
    if not os.path.isfile(prompt):
        raise Refusal(f"missing prompt file {prompt}")
    os.environ.update(TEAMMATE_EFFORT=effort, TEAMMATE_ROLE=role, TEAMMATE_MEMBER=member)
    # Success prints "<id> <viewer|->", then the lines to show after "launched".
    rc, out = team.drv(
        driver, "launch", team.dir, name, workdir, chosen, prompt, "1" if read_only else "0", capture=True
    )
    out = out.rstrip("\n")
    if rc == drv.MISSING:
        return 5
    if rc != 0:
        print(out)
        return rc
    first, _, more = out.partition("\n")
    session_id, _, viewer = first.strip().partition(" ")
    viewer = viewer.strip()
    viewer = "" if viewer == "-" else viewer
    team.append(name, session_id, str(int(time.time())), viewer or "-", workdir, driver.th)
    suffix = (" (read-only)" if read_only else "") + (f" (viewer {viewer})" if viewer else "")
    print(f"launched {name} as background session {session_id} in {workdir}{suffix}")
    if more:
        print(more)
    return 0


if __name__ == "__main__":
    main(run)
