"""Tests for watch-ci.sh: its exit code, output and failed log for the checks a fake `gh` reports on the head commit."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "watch-ci.sh"

BRANCH = "u1-branch"
FAILURE_LINE = "AssertionError: expected 3, got 4"
# Far above a run with a zero interval and deadline; it only stops a script that ignores them.
GUARD = 10

STUB_GH = r"""
import json, os, re, subprocess, sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

home = Path(os.environ["GH_STUB"])
world = json.loads((home / "world.json").read_text())
argv = sys.argv[1:]
with (home / "calls.log").open("a") as log:
    log.write(json.dumps(argv) + "\n")


def unexpected(why):
    with (home / "unexpected.log").open("a") as log:
        log.write(why + ": gh " + " ".join(argv) + "\n")
    print("stub gh: " + why, file=sys.stderr)
    sys.exit(1)


VALUED = {
    "--jq": "jq", "-q": "jq", "--json": "json", "--workflow": "workflow", "-w": "workflow", "--branch": "branch",
    "-b": "branch", "--commit": "commit", "-c": "commit", "--job": "job", "-j": "job", "--method": "method",
    "-X": "method", "-f": "field", "-F": "field", "--field": "field", "--raw-field": "field", "-H": "header",
    "--header": "header", "--repo": "repo", "-R": "repo", "--limit": "limit", "-L": "limit", "--interval": "interval",
    "-i": "interval", "--event": "event", "--status": "status",
}
opts, flags, words = {}, set(), []
args = iter(argv)
for arg in args:
    name, eq, value = arg.partition("=") if arg.startswith("--") else (arg, "", "")
    if name in VALUED:
        opts.setdefault(VALUED[name], []).append(value if eq else next(args, ""))
    elif arg.startswith("-"):
        flags.add(arg)
    else:
        words.append(arg)


def opt(key):
    return opts.get(key, [""])[-1]


def emit(*pages):
    if "--slurp" in flags:
        pages = [list(pages)]
    for page in pages:
        text = json.dumps(page)
        if opt("jq"):
            done = subprocess.run(["jq", "-r", opt("jq")], input=text, capture_output=True, text=True)
            if done.returncode:
                unexpected("jq failed: " + done.stderr.strip())
            sys.stdout.write(done.stdout)
        else:
            print(text)


def served(key):
    # Each read of an endpoint gets the next answer; the last one repeats.
    seq = world[key]
    counter = home / ("count-" + key)
    seen = int(counter.read_text()) if counter.exists() else 0
    counter.write_text(str(seen + 1))
    return seq[min(seen, len(seq) - 1)]


def paged(items, query):
    size = int(query.get("per_page", ["30"])[0])
    size = min(size, 100)
    first = int(query.get("page", ["1"])[0])
    pages = [items[i : i + size] for i in range(0, len(items), size)] or [[]]
    if "--paginate" in flags:
        return pages[first - 1 :]
    return [pages[first - 1] if first <= len(pages) else []]


def runs_of(workflow):
    return [r for r in world["runs"] if workflow in ("", r["name"], r["file"], str(r["workflow_id"]))]


def listings():
    counter = home / "count-listings"
    return int(counter.read_text()) if counter.exists() else 0


def listed(workflow):
    (home / "count-listings").write_text(str(listings() + 1))
    return runs_of(workflow)


def busy(r):
    return listings() <= r["busy_listings"]


def state(r):
    return ("in_progress", None) if busy(r) else ("completed", r["conclusion"])


def visible(checks):
    # A late run has no check run until the runs were listed once, then a running one until it completes.
    shown = []
    for c in checks:
        late = [r for r in world["runs"] if r["busy_listings"] and r["suite"] == c["check_suite"]["id"]]
        if not late or not busy(late[0]):
            shown.append(c)
        elif listings():
            shown.append({**c, "status": "in_progress", "conclusion": None})
    return shown


def api_run(r):
    status, conclusion = state(r)
    return {
        "id": r["id"], "name": r["name"], "head_sha": world["sha"], "status": status,
        "conclusion": conclusion, "check_suite_id": r["suite"], "workflow_id": r["workflow_id"],
        "path": ".github/workflows/" + r["file"],
    }


def cli_run(r):
    status, conclusion = state(r)
    return {
        "databaseId": r["id"], "headSha": world["sha"], "status": status, "conclusion": conclusion or "",
        "name": r["name"], "workflowName": r["name"], "workflowDatabaseId": r["workflow_id"],
        "jobs": [{"databaseId": j["id"], "name": j["name"], "conclusion": j["conclusion"]} for j in r["jobs"]],
    }


def run_by_id(run_id):
    for r in world["runs"]:
        if str(r["id"]) == run_id:
            return r
    unexpected("no such run")


def api(url):
    method = opt("method").upper()
    if method not in ("", "GET") or (opts.get("field") and method != "GET"):
        unexpected("this would not be a GET")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    for field in opts.get("field", []):
        key, _, value = field.partition("=")
        query[key] = [value]
    path = "/" + parts.path.strip("/")
    commit = "/commits/" + world["sha"]
    if path.endswith(commit + "/check-runs"):
        checks = visible(served("check_runs"))
        emit(*[{"total_count": len(checks), "check_runs": page} for page in paged(checks, query)])
    elif path.endswith(commit + "/status"):
        statuses = served("statuses")
        states = {s["state"] for s in statuses}
        if states & {"failure", "error"}:
            state = "failure"
        else:
            state = "success" if statuses and "pending" not in states else "pending"
        emit(*[
            {"state": state, "sha": world["sha"], "total_count": len(statuses), "statuses": page}
            for page in paged(statuses, query)
        ])
    elif path.endswith(commit + "/statuses"):
        emit(*paged(served("statuses"), query))
    elif match := re.search(r"/actions/runs/(\d+)/jobs$", path):
        run = run_by_id(match[1])
        emit({"total_count": len(run["jobs"]), "jobs": run["jobs"]})
    elif match := re.search(r"/actions(?:/workflows/([^/]+))?/runs$", path):
        if query.get("head_sha", [world["sha"]]) != [world["sha"]]:
            unexpected("runs of another commit")
        runs = [api_run(r) for r in listed(match[1] or "")]
        emit(*[{"total_count": len(runs), "workflow_runs": page} for page in paged(runs, query)])
    else:
        unexpected("unknown api path")


def show_log(run, job_id):
    for job in run["jobs"]:
        if job["conclusion"] != "success" and job_id in ("", str(job["id"])):
            print(f"{job['name']}\tRun tests\t2026-01-01T00:00:00.0000000Z {world['failure_line']}")


if words[:1] == ["api"] and len(words) == 2:
    api(words[1])
elif words == ["repo", "view"]:
    emit({"nameWithOwner": "example/fixture", "name": "fixture", "owner": {"login": "example"}})
elif words == ["run", "list"]:
    if opt("commit") in ("", world["sha"]):
        emit([cli_run(r) for r in listed(opt("workflow"))])
    else:
        unexpected("runs of another commit")
elif words[:2] == ["run", "watch"]:
    sys.exit(1 if "--exit-status" in flags and run_by_id(words[2])["conclusion"] != "success" else 0)
elif words[:2] == ["run", "view"]:
    if opt("job"):
        run = next((r for r in world["runs"] if any(str(j["id"]) == opt("job") for j in r["jobs"])), None)
        if run is None:
            unexpected("no such job")
    else:
        run = run_by_id(words[2] if len(words) > 2 else "")
    if flags & {"--log-failed", "--log"}:
        show_log(run, opt("job"))
    else:
        emit(cli_run(run))
else:
    unexpected("unknown command")
"""


def check(name, conclusion="success", *, suite=900, app="github-actions", url=""):
    link = url or f"https://github.com/example/fixture/runs/{name}"
    return {
        "id": sum(name.encode()),
        "name": name,
        "status": "completed",
        "conclusion": conclusion,
        "details_url": link,
        "html_url": link,
        "app": {"slug": app},
        "check_suite": {"id": suite},
    }


def running(item):
    return {**item, "status": "in_progress", "conclusion": None}


def commit_status(context, state):
    return {"context": context, "state": state, "description": context, "target_url": "https://ci.example.com/1"}


class Workflow:
    """One workflow run with one job, and the check run GitHub makes for that job."""

    def __init__(self, number, name, job, conclusion="success", *, busy_listings=0):
        run_id, job_id, suite = 7000 + number, 8000 + number, 900 + number
        url = f"https://github.com/example/fixture/actions/runs/{run_id}/job/{job_id}"
        self.check = {**check(job, conclusion, suite=suite, url=url), "id": job_id}
        self.run = {
            "id": run_id,
            "name": name,
            "file": f"{name}.yml",
            "workflow_id": sum(name.encode()),
            "suite": suite,
            "conclusion": conclusion,
            "busy_listings": busy_listings,
            "jobs": [{"id": job_id, "name": job, "status": "completed", "conclusion": conclusion}],
        }


class Result:
    def __init__(self, code, out, run_dir):
        self.code = code
        self.out = out
        self.run_dir = run_dir


class WatchCiCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(f"#!{sys.executable}\n{STUB_GH}")
        gh.chmod(0o755)
        self.repo = self.tmp / "repo"
        self.git_env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "-q", str(self.repo), cwd=self.tmp)
        self.git("remote", "add", "origin", "https://github.com/example/fixture.git")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "one")
        self.git("branch", BRANCH)
        self.sha = self.git("rev-parse", BRANCH).strip()
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        # A run with one workflow named in team.env still watches every check unless the call names one.
        (self.run_dir / "team.env").write_text(f"WORKTREE={self.repo}\nCI_WORKFLOW=lint\n")

    def git(self, *args, cwd=None):
        return subprocess.run(
            ["git", *args], cwd=cwd or self.repo, env=self.git_env, capture_output=True, text=True, check=True
        ).stdout

    def watch(self, *extra, workflows=(), checks=None, statuses=((),), deadline=0, ceiling=None):
        """Run the script; `checks` and `statuses` are the answers to successive reads, the last one repeating."""
        if checks is None:
            checks = [[w.check for w in workflows]]
        world = {
            "sha": self.sha,
            "failure_line": FAILURE_LINE,
            "runs": [w.run for w in workflows],
            "check_runs": [list(c) for c in checks],
            "statuses": [list(s) for s in statuses],
        }
        stub = self.tmp / "stub"
        stub.mkdir()
        (stub / "world.json").write_text(json.dumps(world))
        inherited = ("REPO", "CI_WORKFLOW", "WORKTREE", "WATCH_CI_CEILING")
        env = {k: v for k, v in self.git_env.items() if k not in inherited}
        env.update(
            PATH=f"{self.bin}{os.pathsep}{env['PATH']}",
            ZDOTDIR=str(self.tmp),
            GH_STUB=str(stub),
            WATCH_CI_INTERVAL="0",
            WATCH_CI_DEADLINE=str(deadline),
        )
        if ceiling is not None:
            env["WATCH_CI_CEILING"] = str(ceiling)
        proc = subprocess.Popen(
            [str(SCRIPT), str(self.run_dir), BRANCH, *extra],
            env=env,
            cwd=self.tmp,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            out, _ = proc.communicate(timeout=GUARD)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            self.fail(f"still running after {GUARD}s with WATCH_CI_INTERVAL=0 and WATCH_CI_DEADLINE={deadline}")
        bad = stub / "unexpected.log"
        self.assertEqual(bad.read_text() if bad.exists() else "", "", out)
        return Result(proc.returncode, out, self.run_dir)

    def assert_code(self, result, code):
        self.assertEqual(result.code, code, result.out)


LINT = Workflow(1, "lint", "lint-job")
TESTS = Workflow(2, "tests", "unit-job")
RED_TESTS = Workflow(2, "tests", "unit-job", "failure")
LATE_TESTS = Workflow(2, "tests", "unit-job", busy_listings=2)
LATE_RED_TESTS = Workflow(2, "tests", "unit-job", "failure", busy_listings=2)


class Green(WatchCiCase):
    def test_every_check_and_status_green_exits_0_and_names_each(self):
        scanner = check("scanner-check", app="scanner")
        skipped = check("docs-job", "skipped", suite=901)
        r = self.watch(
            workflows=(LINT, TESTS),
            checks=[[LINT.check, skipped, TESTS.check, scanner]],
            statuses=[[commit_status("deploy-status", "success")]],
        )
        self.assert_code(r, 0)
        for name in ("lint-job", "unit-job", "scanner-check", "deploy-status"):
            self.assertIn(name, r.out)

    def test_waits_for_a_running_check_then_exits_0(self):
        queued = {**TESTS.check, "status": "queued", "conclusion": None}
        r = self.watch(
            workflows=(LINT, TESTS),
            checks=[[LINT.check, queued], [LINT.check, running(TESTS.check)], [LINT.check, TESTS.check]],
        )
        self.assert_code(r, 0)
        self.assertIn("unit-job", r.out)

    def test_waits_for_checks_that_have_not_appeared_yet(self):
        r = self.watch(workflows=(LINT, TESTS), checks=[[], [LINT.check, TESTS.check]], deadline=60)
        self.assert_code(r, 0)
        for name in ("lint-job", "unit-job"):
            self.assertIn(name, r.out)

    def test_waits_for_a_workflow_run_that_has_no_check_yet(self):
        r = self.watch(workflows=(LINT, LATE_TESTS))
        self.assert_code(r, 0)
        self.assertIn("unit-job", r.out)

    def test_waits_when_the_only_workflow_run_has_no_check_yet(self):
        r = self.watch(workflows=(LATE_TESTS,), checks=[[], [LATE_TESTS.check]])
        self.assert_code(r, 0)
        self.assertIn("unit-job", r.out)

    def test_a_name_with_a_newline_cannot_forge_a_pending_line(self):
        forged = "x\npending\ty"
        r = self.watch(
            workflows=(LINT,),
            checks=[[LINT.check, check(forged, suite=901, app="scanner")]],
            statuses=[[commit_status(forged, "success")]],
        )
        self.assert_code(r, 0)


class Red(WatchCiCase):
    def test_one_red_workflow_among_several_exits_1_and_names_it(self):
        r = self.watch(workflows=(LINT, RED_TESTS))
        self.assert_code(r, 1)
        self.assertIn("unit-job", r.out)

    def test_late_workflow_run_that_goes_red_exits_1(self):
        r = self.watch(workflows=(LINT, LATE_RED_TESTS))
        self.assert_code(r, 1)
        self.assertIn("unit-job", r.out)

    def test_cancelled_check_is_red(self):
        r = self.watch(workflows=(LINT,), checks=[[LINT.check, check("scanner-check", "cancelled", app="scanner")]])
        self.assert_code(r, 1)

    def test_check_that_goes_red_after_running_exits_1(self):
        r = self.watch(
            workflows=(LINT, RED_TESTS),
            checks=[[LINT.check, running(RED_TESTS.check)], [LINT.check, RED_TESTS.check]],
        )
        self.assert_code(r, 1)

    def test_failed_commit_status_is_red(self):
        r = self.watch(workflows=(LINT,), statuses=[[commit_status("deploy-status", "failure")]])
        self.assert_code(r, 1)
        self.assertIn("deploy-status", r.out)

    def test_waits_for_a_pending_commit_status(self):
        r = self.watch(
            workflows=(LINT,),
            statuses=[[commit_status("deploy-status", "pending")], [commit_status("deploy-status", "error")]],
        )
        self.assert_code(r, 1)

    def test_red_check_past_the_first_page_is_red(self):
        many = [check(f"matrix-{n}", suite=901) for n in range(100)]
        last = check("scanner-check", "failure", app="scanner")
        r = self.watch(workflows=(LINT,), checks=[[LINT.check, *many, last]])
        self.assert_code(r, 1)

    def test_failed_actions_run_leaves_its_log(self):
        r = self.watch(workflows=(LINT, RED_TESTS))
        self.assert_code(r, 1)
        log = r.run_dir / f"ci-{BRANCH}-{self.sha[:7]}.log"
        self.assertTrue(log.is_file(), r.out)
        self.assertIn(FAILURE_LINE, log.read_text())
        self.assertIn(f"failed log: {log}", r.out.splitlines())
        self.assertIn(FAILURE_LINE, r.out)


    def test_a_workflow_that_never_started_is_red_though_it_has_no_check(self):
        broken = Workflow(3, "deploy", "deploy-job", "startup_failure")
        broken.run["jobs"] = []
        r = self.watch(workflows=(broken,), checks=[[]])
        self.assert_code(r, 1)
        self.assertIn("deploy never started", r.out)


class NeverFinishes(WatchCiCase):
    def test_a_check_still_running_at_the_ceiling_exits_1_and_names_it(self):
        r = self.watch(workflows=(LINT, TESTS), checks=[[LINT.check, running(TESTS.check)]], ceiling=0)
        self.assert_code(r, 1)
        self.assertIn("still pending", r.out)
        self.assertIn("unit-job", r.out)
        self.assertNotIn("lint-job", r.out)


class NoChecks(WatchCiCase):
    def test_no_check_by_the_deadline_exits_3(self):
        r = self.watch(checks=[[]])
        self.assert_code(r, 3)


class OneWorkflow(WatchCiCase):
    def test_narrowed_to_a_workflow_ignores_the_others(self):
        again = Workflow(3, "lint", "lint-again-job")
        r = self.watch("lint", workflows=(LINT, again, RED_TESTS))
        self.assert_code(r, 0)
        self.assertIn("lint-job", r.out)
        self.assertIn("lint-again-job", r.out)
        self.assertNotIn("unit-job", r.out)

    def test_narrowed_workflow_with_one_red_run_exits_1(self):
        again = Workflow(3, "lint", "lint-again-job", "failure")
        r = self.watch("lint", workflows=(LINT, again, TESTS))
        self.assert_code(r, 1)


if __name__ == "__main__":
    unittest.main()
