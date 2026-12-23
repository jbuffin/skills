"""Tests for pr-status.py: the lines it prints for a batch of PRs, how it watches them and how it waits out limits."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from evals.helpers import run_script, write_fake

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "engineering" / "commodore" / "scripts" / "pr-status.py"

SHA = "0123456789abcdef0123456789abcdef01234567"
CAP = 65 * 60
CONTROL = {chr(n) for n in (*range(32), *range(127, 160))} - {"\n"}

# The clock the script and the fake gh share: sleeping is instant and moves it forward.
CLOCK = """\
import datetime
import os
import subprocess
import time

# The fake gh's exit code for a call that never returns.
HUNG = 124

LOG = os.environ.get("FAKE_CLOCK")

if LOG:
    real_time, real_monotonic = time.time, time.monotonic

    def offset():
        try:
            with open(LOG) as log:
                return sum(float(line) for line in log)
        except OSError:
            return 0.0

    def sleep(seconds):
        with open(LOG, "a") as log:
            log.write(f"{seconds}\\n")

    class Clock(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(time.time(), tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(time.time(), datetime.timezone.utc).replace(tzinfo=None)

    time.sleep = sleep
    time.time = lambda: real_time() + offset()
    time.monotonic = lambda: real_monotonic() + offset()
    datetime.datetime = Clock
    real_run = subprocess.run

    def run(*args, **more):
        done = real_run(*args, **more)
        if done.returncode == HUNG:
            if more.get("timeout") is None:
                raise RuntimeError("this call would hang for ever")
            time.sleep(more["timeout"])
            raise subprocess.TimeoutExpired(done.args, more["timeout"])
        return done

    subprocess.run = run
"""

# Executes whatever query it is given against the scenario, so no test depends on how the query is written.
FAKE_GH = r'''
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HOME = Path(os.environ["FAKE_GH_HOME"])
scenario = json.loads((HOME / "scenario.json").read_text(encoding="utf-8"))
TOKEN = re.compile(r'\s+|,|#[^\n]*|(\.\.\.|[{}()\[\]:!=$@]|"(?:\\.|[^"\\])*"|-?\d+|[_A-Za-z]\w*)|(.)')
SPECIAL = set('&|<>^%"\r\n')


class Refused(Exception):
    pass


def record(kind, **more):
    with open(HOME / "calls.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps({"kind": kind, "at": time.time(), **more}) + "\n")


def answer(body, message=None):
    print(json.dumps(body))
    if message is not None:
        print(f"gh: {message}", file=sys.stderr)
        sys.exit(1)
    sys.exit(0)


def request(args):
    """(query, variables) from the flags of `gh api graphql`, typed as gh types them."""
    fields, i = {}, 0
    while i < len(args):
        flag, value = args[i], None
        if "=" in flag and flag.startswith("--"):
            flag, value = flag.split("=", 1)
        if flag in ("-f", "-F", "--field", "--raw-field", "--input", "--hostname"):
            if value is None:
                i += 1
                value = args[i]
        else:
            raise Refused(f"unsupported flag {flag}")
        i += 1
        if flag == "--hostname":
            continue
        if flag == "--input":
            text = sys.stdin.read() if value == "-" else Path(value).read_text(encoding="utf-8")
            body = json.loads(text)
            fields.update(body.get("variables") or {})
            fields["query"] = body["query"]
            continue
        key, raw = value.split("=", 1)
        if flag in ("-F", "--field"):
            if raw.startswith("@"):
                raw = sys.stdin.read() if raw == "@-" else Path(raw[1:]).read_text(encoding="utf-8")
            elif re.fullmatch(r"-?\d+", raw):
                raw = int(raw)
            elif raw in ("true", "false", "null"):
                raw = json.loads(raw)
        fields[key] = raw
    return fields.pop("query"), fields


class Parser:
    def __init__(self, text):
        self.tokens = []
        for match in TOKEN.finditer(text):
            if match.group(2):
                raise Refused(f"Parse error at {match.group(2)!r}")
            if match.group(1):
                self.tokens.append(match.group(1))
        self.types, self.fragments, self.operation, self.selections = {}, {}, "query", []
        while self.tokens:
            word = self.peek()
            if word == "fragment":
                self.take()
                name = self.take()
                self.take("on")
                on = self.take()
                self.fragments[name] = (on, self.block())
                continue
            if word != "{":
                self.operation = self.take()
                if self.peek() not in ("(", "{"):
                    self.take()
                if self.peek() == "(":
                    self.declarations()
            self.selections = self.block()

    def peek(self):
        return self.tokens[0] if self.tokens else None

    def take(self, expected=None):
        if not self.tokens or (expected and self.tokens[0] != expected):
            raise Refused(f"Parse error: expected {expected}, found {self.peek()}")
        return self.tokens.pop(0)

    def declarations(self):
        self.take("(")
        while self.peek() != ")":
            self.take("$")
            name = self.take()
            self.take(":")
            kind = ""
            while self.peek() not in ("$", ")"):
                kind += self.take()
            self.types[name] = kind
        self.take(")")

    def value(self):
        token = self.take()
        if token == "$":
            return ("var", self.take())
        if token.startswith('"'):
            return json.loads(token)
        if re.fullmatch(r"-?\d+", token):
            return int(token)
        return {"true": True, "false": False, "null": None}.get(token, token)

    def block(self):
        self.take("{")
        found = []
        while self.peek() != "}":
            if self.peek() == "...":
                self.take()
                if self.peek() == "{":
                    found.append(("inline", None, self.block()))
                elif self.peek() == "on":
                    self.take()
                    on = self.take()
                    found.append(("inline", on, self.block()))
                else:
                    found.append(("spread", self.take()))
                continue
            alias = name = self.take()
            if self.peek() == ":":
                self.take()
                name = self.take()
            args = {}
            if self.peek() == "(":
                self.take()
                while self.peek() != ")":
                    key = self.take()
                    self.take(":")
                    args[key] = self.value()
                self.take()
            found.append(("field", alias, name, args, self.block() if self.peek() == "{" else None))
        self.take("}")
        return found


def check_types(parser, variables):
    wanted = {"String": str, "Int": int, "Boolean": bool, "URI": str}
    for name, kind in parser.types.items():
        base = kind.rstrip("!")
        value = variables.get(name)
        if value is None and not kind.endswith("!"):
            continue
        if base in wanted and type(value) is not wanted[base]:
            raise Refused(f"Variable ${name} of type {kind} was provided invalid value")


class Executor:
    def __init__(self, parser, variables):
        self.parser, self.variables = parser, variables
        self.errors, self.read = [], []

    def run(self, node, selections, path, out):
        for item in selections:
            if item[0] == "spread":
                on, inner = self.parser.fragments[item[1]]
                if on == node["__typename"]:
                    self.run(node, inner, path, out)
            elif item[0] == "inline":
                if item[1] in (None, node["__typename"]):
                    self.run(node, item[2], path, out)
            else:
                _, alias, name, args, inner = item
                if name == "__typename":
                    out[alias] = node["__typename"]
                    continue
                if name not in node:
                    raise Refused(f"Field '{name}' doesn't exist on type '{node['__typename']}'")
                args = {
                    k: self.variables.get(v[1]) if isinstance(v, tuple) else v for k, v in args.items()
                }
                value = node[name](args, [*path, alias]) if callable(node[name]) else node[name]
                out[alias] = self.shape(value, inner, [*path, alias], out.get(alias))
        return out

    def shape(self, value, inner, path, so_far):
        if isinstance(value, list):
            previous = so_far or [None] * len(value)
            return [self.shape(v, inner, [*path, i], previous[i]) for i, v in enumerate(value)]
        if isinstance(value, dict):
            if inner is None:
                raise Refused(f"Field '{path[-1]}' must have selections")
            return self.run(value, inner, path, so_far or {})
        if value is not None and inner is not None:
            raise Refused(f"Field '{path[-1]}' must not have selections")
        return value

    def fail(self, kind, path, message):
        self.errors.append({"type": kind, "path": path, "message": message})


def check_node(check):
    if "context" in check:
        return {
            "__typename": "StatusContext",
            "context": check["context"],
            "state": check["state"],
            "targetUrl": None,
            "description": None,
            "createdAt": None,
        }
    workflow = {"__typename": "Workflow", "name": "ci"}
    run = {"__typename": "WorkflowRun", "workflow": workflow}
    return {
        "__typename": "CheckRun",
        "name": check["run"],
        "status": check["status"],
        "conclusion": check["conclusion"],
        "detailsUrl": None,
        "url": None,
        "startedAt": None,
        "completedAt": None,
        "databaseId": 1,
        "checkSuite": {"__typename": "CheckSuite", "workflowRun": run, "app": None},
    }


def counts(kind, states):
    return [{"__typename": kind, "state": s, "count": states.count(s)} for s in sorted(set(states))]


def rollup_node(pr):
    if pr["rollup"] is None:
        return None
    checks = pr["checks"]
    runs = [c["conclusion"] if c["status"] == "COMPLETED" else c["status"] for c in checks if "run" in c]
    statuses = [c["state"] for c in checks if "context" in c]

    def contexts(args, path):
        first = args.get("first")
        if not isinstance(first, int) or not 0 < first <= 100:
            raise Refused("contexts needs first between 1 and 100")
        start = int(args.get("after") or 0)
        end = start + first
        return {
            "__typename": "StatusCheckRollupContextConnection",
            "totalCount": len(checks),
            "nodes": [check_node(c) for c in checks[start:end]],
            "pageInfo": {"__typename": "PageInfo", "hasNextPage": end < len(checks), "endCursor": str(end)},
            "checkRunCount": len(runs),
            "checkRunCountsByState": counts("CheckRunStateCount", runs),
            "statusContextCount": len(statuses),
            "statusContextCountsByState": counts("StatusContextStateCount", statuses),
        }

    return {"__typename": "StatusCheckRollup", "state": pr["rollup"], "contexts": contexts}


def pr_node(url, number, pr, fail):
    rollup = rollup_node(pr)
    if pr.get("hidden_checks"):
        rollup = lambda args, path: fail("FORBIDDEN", path, "Resource not accessible")
    commit = {
        "__typename": "Commit",
        "oid": pr.get("commit", pr["sha"]),
        "abbreviatedOid": pr["sha"][:7],
        "statusCheckRollup": rollup,
    }
    wrapped = {"__typename": "PullRequestCommit", "commit": commit}
    return {
        "__typename": "PullRequest",
        "url": url,
        "number": number,
        "title": "a change",
        "state": pr["state"],
        "isDraft": pr["draft"],
        "merged": pr["state"] == "MERGED",
        "headRefName": pr["head"],
        "baseRefName": pr["base"],
        "headRefOid": pr["sha"],
        "mergeable": pr["mergeable"],
        "mergeStateStatus": pr["merge_status"],
        "statusCheckRollup": rollup,
        "commits": lambda args, path: {"__typename": "PullRequestCommitConnection", "nodes": [wrapped]},
    }


def root(executor):
    served = HOME / "served.json"
    seen = json.loads(served.read_text()) if served.exists() else {}
    this_call = {}

    def repository(args, path):
        owner, name = args.get("owner"), args.get("name")
        if not isinstance(owner, str) or not isinstance(name, str):
            raise Refused("repository needs a string owner and name")
        if name == "secret":
            executor.fail("FORBIDDEN", path, scenario.get("secret_message", "Resource not accessible"))
            return None
        if not any(key.startswith(f"{owner}/{name}#") for key in scenario["prs"]):
            executor.fail("NOT_FOUND", path, f"Could not resolve to a Repository with the name '{owner}/{name}'.")
            return None

        def pull_request(args, path):
            number = args.get("number")
            if type(number) is not int:
                raise Refused("pullRequest needs an integer number")
            key = f"{owner}/{name}#{number}"
            if key not in this_call:
                reads = scenario["prs"].get(key)
                if reads is None:
                    executor.fail("NOT_FOUND", path, f"Could not resolve to a PullRequest with the number of {number}.")
                    return None
                index = seen.get(key, 0)
                this_call[key] = reads[min(index, len(reads) - 1)]
                seen[key] = index + 1
                served.write_text(json.dumps(seen))
                executor.read.append(key)
            url = f"https://github.com/{owner}/{name}/pull/{number}"
            return pr_node(url, number, this_call[key], executor.fail)

        return {
            "__typename": "Repository",
            "name": name,
            "nameWithOwner": f"{owner}/{name}",
            "owner": {"__typename": "User", "login": owner},
            "pullRequest": pull_request,
        }

    def rate_limit(args, path):
        limits = scenario["limits"]
        asked = int((HOME / "limit_queries.count").read_text())
        limit = limits[asked - 1] if asked <= len(limits) else scenario["limit"]
        reset = time.time() + limit["reset_in"]
        stamp = datetime.fromtimestamp(reset, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        record("reset", reset=int(reset))
        return {
            "__typename": "RateLimit",
            "limit": 5000,
            "cost": 1,
            "used": 5000 - limit["remaining"],
            "remaining": limit["remaining"],
            "resetAt": stamp,
            "nodeCount": 0,
        }

    return {"__typename": "Query", "repository": repository, "rateLimit": rate_limit}


def next_outcome(key):
    """The scripted outcome of this request, then `ok` or the scenario's `always`."""
    position = HOME / f"{key}.count"
    index = int(position.read_text()) if position.exists() else 0
    position.write_text(str(index + 1))
    script = scenario[key]
    return script[index] if index < len(script) else scenario.get(f"{key}_always", "ok")


REFUSALS = {
    "limit": {
        "type": "RATE_LIMIT",
        "code": "graphql_rate_limit",
        "message": "API rate limit already exceeded for user ID 1.",
    },
    "limited": {"type": "RATE_LIMITED", "message": "API rate limit exceeded."},
    "limit-untyped": {"message": "API rate limit already exceeded for user ID 1."},
    "secondary": {"message": "You have exceeded a secondary rate limit. Please wait."},
    "secondary-typed": {"type": "RATE_LIMITED", "message": "You have exceeded a secondary rate limit."},
    "forbidden": {"type": "FORBIDDEN", "message": "Resource \x1b[31mnot\x9b accessible"},
}


def main():
    args = sys.argv[1:]
    if args[:2] == ["api", "rate_limit"]:
        record("rate_limit")
        answer({"resources": {"graphql": {"limit": 5000, "remaining": 4999, "reset": 0}}})
    if args[:2] != ["api", "graphql"]:
        record("other", args=args)
        print("fake gh: only `gh api graphql` is faked", file=sys.stderr)
        sys.exit(1)
    try:
        for arg in args:
            if SPECIAL & set(arg):
                raise Refused(f"cmd.exe would mangle the argument {arg[:40]!r}")
        query, variables = request(args[2:])
        parser = Parser(query)
        if parser.operation != "query":
            record("other", args=[parser.operation])
            raise Refused("only queries are faked")
        check_types(parser, variables)
        names = {item[2] for item in parser.selections if item[0] == "field"}
        limit_query = names == {"rateLimit"}
        if limit_query:
            dry = [item[3].get("dryRun") for item in parser.selections if item[0] == "field"]
            outcome = next_outcome("limit_queries")
            record("limit", outcome=outcome)
            if outcome == "ok" and dry != [True]:
                outcome = "limit"
        else:
            outcome = next_outcome("reads")
        if outcome == "hang":
            record("read", outcome=outcome, prs=[])
            sys.exit(124)
        if outcome == "garbage":
            record("read", outcome=outcome, prs=[])
            print("gh: HTTP 502: Bad Gateway", file=sys.stderr)
            sys.exit(1)
        if outcome != "ok":
            if not limit_query:
                record("read", outcome=outcome, prs=[])
            answer({"errors": [REFUSALS[outcome]]}, REFUSALS[outcome]["message"])
        executor = Executor(parser, variables)
        data = executor.run(root(executor), parser.selections, [], {})
    except Refused as refused:
        record("rejected", message=str(refused))
        answer({"errors": [{"message": str(refused)}]}, str(refused))
    if not limit_query:
        record("read", outcome="ok", prs=executor.read)
    if executor.errors:
        answer({"data": data, "errors": executor.errors}, executor.errors[0]["message"])
    answer({"data": data})


main()
'''


def run_check(name, conclusion="SUCCESS", status="COMPLETED"):
    return {"run": name, "status": status, "conclusion": conclusion if status == "COMPLETED" else None}


def status_check(context, state):
    return {"context": context, "state": state}


def pr(rollup="SUCCESS", checks=None, **more):
    """One read of a PR; `rollup=None` is a head with no checks."""
    if checks is None:
        checks = [] if rollup is None else [run_check("build-ok")]
    return {
        "state": "OPEN",
        "draft": False,
        "head": "feat-head",
        "base": "main",
        "sha": SHA,
        "mergeable": "MERGEABLE",
        "merge_status": "CLEAN",
        "rollup": rollup,
        "checks": checks,
        **more,
    }


def pending(name="slow-job"):
    return pr("PENDING", [run_check(name, status="IN_PROGRESS")], merge_status="BLOCKED")


def url(number, repo="widgets", owner="acme"):
    return f"https://github.com/{owner}/{repo}/pull/{number}"


class PrStatusCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        write_fake(self.bin, "gh", FAKE_GH)
        self.clock = self.tmp / "clock"
        self.clock.mkdir()
        (self.clock / "sitecustomize.py").write_text(CLOCK, encoding="utf-8")

    def github(self, prs, *, reads=(), limit_queries=(), reset_in=600, remaining=0, **always):
        """What GitHub answers: `prs` maps `owner/repo#n` to that PR's successive reads; the last one repeats."""
        scenario = {
            "prs": {key: value if isinstance(value, list) else [value] for key, value in prs.items()},
            "reads": list(reads),
            "limit_queries": list(limit_queries),
            "limit": {"reset_in": reset_in, "remaining": remaining},
            "limits": [],
            **always,
        }
        (self.tmp / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")

    def status(self, *args, interval="0"):
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "PYTHONPATH": str(self.clock),
            "PYTHONDONTWRITEBYTECODE": "1",
            "FAKE_CLOCK": str(self.tmp / "slept"),
            "FAKE_GH_HOME": str(self.tmp),
        }
        env.pop("PR_STATUS_INTERVAL", None)
        if interval is not None:
            env["PR_STATUS_INTERVAL"] = interval
        done = run_script(SCRIPT, *args, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        # Holds for every run: nothing but GraphQL reads reach GitHub.
        for call in self.calls():
            self.assertNotIn(call["kind"], ("other", "rate_limit", "rejected"), call)
        return done

    def calls(self, kind=None):
        log = self.tmp / "calls.jsonl"
        if not log.exists():
            return []
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return [c for c in calls if kind is None or c["kind"] == kind]

    def slept(self):
        log = self.tmp / "slept"
        return sum(float(line) for line in log.read_text().splitlines()) if log.exists() else 0.0

    def assertExit(self, done, code):
        self.assertEqual(done.returncode, code, f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}")

    def line(self, done, pr_url):
        """The last line printed for `pr_url`."""
        found = [line for line in done.stdout.splitlines() if pr_url in line.split() or f"{pr_url}:" in line.split()]
        self.assertTrue(found, f"no line for {pr_url} in:\n{done.stdout}\nstderr:\n{done.stderr}")
        return found[-1]

    def assertHas(self, text, *tokens):
        for token in tokens:
            self.assertIn(token.lower(), text.lower())

    def assertLacks(self, text, *tokens):
        for token in tokens:
            self.assertNotIn(token.lower(), text.lower())


class ReadTest(PrStatusCase):
    def test_each_pr_gets_one_line_with_its_state_and_checks(self):
        red = pr(
            "FAILURE",
            [run_check("lint-job", "FAILURE"), run_check("e2e-job", status="QUEUED"), run_check("build-ok")],
            base="release-base",
            mergeable="CONFLICTING",
            merge_status="DIRTY",
        )
        self.github({"acme/widgets#1": red, "acme/gadgets#2": pr(head="other-head")})

        done = self.status(url(1), url(2, "gadgets"))

        self.assertExit(done, 0)
        self.assertEqual(len(done.stdout.splitlines()), 2)
        line = self.line(done, url(1))
        self.assertHas(line, "OPEN", "feat-head", "release-base", SHA[:7], "CONFLICTING", "DIRTY", "FAILURE")
        _, _, names = line.partition("failing:")
        failing, _, waiting = names.partition("pending:")
        self.assertHas(failing, "lint-job")
        self.assertHas(waiting, "e2e-job")
        self.assertLacks(failing, "e2e-job")
        self.assertLacks(waiting, "lint-job")
        self.assertLacks(line, SHA, "build-ok", "other-head", "cut")
        self.assertHas(self.line(done, url(2, "gadgets")), "other-head", "main", "MERGEABLE", "CLEAN", "SUCCESS")
        self.assertEqual(len(self.calls("read")), 1)

    def test_a_draft_is_marked(self):
        self.github({"acme/widgets#1": pr(draft=True), "acme/widgets#2": pr()})

        done = self.status(url(1), url(2))

        self.assertExit(done, 0)
        draft, ready = self.line(done, url(1)), self.line(done, url(2))
        self.assertHas(draft, "draft")
        self.assertNotEqual(draft.replace(url(1), ""), ready.replace(url(2), ""))

    def test_thirty_prs_are_one_request_and_thirty_one_are_two(self):
        self.github({f"acme/widgets#{n}": pr(head=f"topic{n:02d}") for n in range(1, 32)})

        for count, requests in ((30, 1), (31, 2)):
            before = len(self.calls("read"))
            done = self.status(*(url(n) for n in range(1, count + 1)))

            self.assertExit(done, 0)
            self.assertEqual(len(self.calls("read")) - before, requests)
            self.assertEqual(len(done.stdout.splitlines()), count)
            for n in range(1, count + 1):
                self.assertHas(self.line(done, url(n)), f"topic{n:02d}")

    def test_an_all_digit_owner_and_repo_are_read(self):
        self.github({"123/456#7": pr()})

        done = self.status(url(7, "456", "123"))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(7, "456", "123")), "feat-head")

    def test_a_missing_pr_or_repo_is_not_found_beside_the_others(self):
        self.github({"acme/widgets#1": pr()})

        done = self.status(url(1), url(99), url(3, "nowhere"))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "feat-head")
        self.assertHas(self.line(done, url(99)), "not found")
        self.assertHas(self.line(done, url(3, "nowhere")), "not found")

    def test_a_pr_that_cannot_be_read_fails_the_run(self):
        self.github({"acme/widgets#1": pr()})

        done = self.status(url(1), url(2, "secret"))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "feat-head")
        self.assertIn(url(2, "secret"), done.stdout + done.stderr)

    def test_an_error_with_no_message_is_still_an_error(self):
        self.github({"acme/widgets#1": pr()}, secret_message="")

        done = self.status(url(1), url(2, "secret"))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(2, "secret")), "not read", "no reason")

    def test_checks_github_hides_are_not_read_as_no_checks(self):
        self.github({"acme/widgets#1": pr(hidden_checks=True)})

        done = self.status(url(1))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "not read", "not accessible")

    def test_checks_of_an_older_commit_are_pending(self):
        self.github({"acme/widgets#1": pr(commit="f" * 40)})

        done = self.status(url(1))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "PENDING")
        self.assertLacks(self.line(done, url(1)), "SUCCESS")

    def test_every_finished_check_that_is_not_green_is_named_with_its_conclusion(self):
        checks = [
            run_check("rerun-job", "FAILURE"),
            run_check("rerun-job", "SUCCESS"),
            run_check("stopped-job", "CANCELLED"),
            run_check("late-job", "TIMED_OUT"),
            run_check("neutral-ok", "NEUTRAL"),
            run_check("skipped-ok", "SKIPPED"),
            status_check("legacy-ci", "ERROR"),
        ]
        self.github({"acme/widgets#1": pr("FAILURE", checks)})

        done = self.status(url(1))

        line = self.line(done, url(1))
        self.assertHas(line, "rerun-job", "stopped-job", "CANCELLED", "late-job", "TIMED_OUT", "legacy-ci")
        self.assertLacks(line, "neutral-ok", "skipped-ok")

    def test_more_than_100_checks_says_the_names_are_cut(self):
        many = [run_check(f"shard-{n}") for n in range(101)]
        self.github({"acme/widgets#1": pr(checks=many), "acme/widgets#2": pr(checks=many[:100])})

        done = self.status(url(1), url(2))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "cut")
        self.assertLacks(self.line(done, url(2)), "cut")

    def test_cut_names_come_with_how_many_checks_are_pending(self):
        green = [run_check(f"shard-{n}") for n in range(100)]
        tail = [run_check("tail", status="QUEUED"), status_check("legacy-ci", "PENDING")]
        self.github({"acme/widgets#1": pr("PENDING", [*green, *tail])})

        done = self.status(url(1))

        self.assertHas(self.line(done, url(1)), "2 pending")

    def test_another_refusal_fails_at_once(self):
        for refusal in ("forbidden", "secondary", "secondary-typed"):
            with self.subTest(refusal):
                self.github({"acme/widgets#1": pr()}, reads_always=refusal)
                before = len(self.calls("read"))

                done = self.status(url(1), interval="30")

                self.assertExit(done, 1)
                self.assertTrue(done.stderr.strip())
                self.assertEqual(len(self.calls("read")) - before, 1)
        self.assertEqual(self.calls("limit"), [])
        self.assertEqual(self.slept(), 0)


class WatchTest(PrStatusCase):
    def test_pending_checks_are_watched_until_they_pass(self):
        self.github({"acme/widgets#1": pr(), "acme/widgets#2": [pending(), pending(), pr(head="done-head")]})

        done = self.status("--watch", url(1), url(2))

        self.assertExit(done, 0)
        final = "\n".join(done.stdout.splitlines()[-2:])
        self.assertIn(url(1), final)
        self.assertIn(url(2), final)
        self.assertLacks(final, "slow-job")
        self.assertEqual(final.upper().count("SUCCESS"), 2)
        self.assertEqual(len(self.calls("read")), 3)

    def test_only_changes_are_printed(self):
        outputs = []
        for waits in (2, 6):
            (self.tmp / "served.json").unlink(missing_ok=True)
            reads = [pending("first-job")] + [pending("second-job")] * waits + [pr()]
            self.github({"acme/widgets#1": reads, "acme/widgets#2": pr()})

            done = self.status("--watch", url(1), url(2))

            self.assertExit(done, 0)
            outputs.append(done.stdout)
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("second-job", outputs[0])

    def test_the_interval_is_60_seconds_by_default(self):
        self.github({"acme/widgets#1": [pending(), pr()]})

        done = self.status("--watch", url(1), interval=None)

        self.assertExit(done, 0)
        self.assertAlmostEqual(self.slept(), 60, delta=1)

    def test_a_failure_waits_for_the_checks_still_pending(self):
        early = pr("FAILURE", [run_check("lint-job", "FAILURE"), run_check("e2e-job", status="IN_PROGRESS")])
        late = pr("FAILURE", [run_check("lint-job", "FAILURE"), run_check("e2e-job", "SUCCESS")])
        self.github({"acme/widgets#1": [early, late], "acme/widgets#2": pr()})

        done = self.status("--watch", url(1), url(2))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "lint-job")
        self.assertLacks(self.line(done, url(1)), "e2e-job")
        self.assertEqual(len(self.calls("read")), 2)

    def test_a_pending_commit_status_is_watched(self):
        waiting = pr("PENDING", [status_check("legacy-ci", "PENDING")])
        self.github({"acme/widgets#1": [waiting, pr("ERROR", [status_check("legacy-ci", "ERROR")])]})

        done = self.status("--watch", url(1))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "legacy-ci", "ERROR")

    def test_githubs_rollup_decides_and_completed_checks_are_finished(self):
        cases = {
            "cancelled": ("SUCCESS", "CANCELLED", 0),
            "stale": ("FAILURE", "STALE", 1),
            "startup": ("FAILURE", "STARTUP_FAILURE", 1),
        }
        for name, (rollup, conclusion, code) in cases.items():
            with self.subTest(name):
                (self.tmp / "served.json").unlink(missing_ok=True)
                self.github({"acme/widgets#1": pr(rollup, [run_check("odd-job", conclusion)])})
                before = len(self.calls("read"))

                done = self.status("--watch", url(1))

                self.assertExit(done, code)
                self.assertHas(self.line(done, url(1)), "odd-job", conclusion)
                self.assertEqual(len(self.calls("read")) - before, 1)

    def test_a_pending_check_past_the_100th_keeps_the_watch_going(self):
        green = [run_check(f"shard-{n}") for n in range(100)]
        for extra in (run_check("tail", status="IN_PROGRESS"), status_check("tail", "PENDING")):
            with self.subTest(extra):
                (self.tmp / "served.json").unlink(missing_ok=True)
                early = pr("FAILURE", [*green, extra])
                late = pr("FAILURE", [*green, run_check("tail", "FAILURE")])
                self.github({"acme/widgets#1": [early, late]})
                before = len(self.calls("read"))

                done = self.status("--watch", url(1))

                self.assertExit(done, 1)
                self.assertHas(self.line(done, url(1)), "cut")
                self.assertEqual(len(self.calls("read")) - before, 2)

    def test_checks_of_an_older_commit_keep_the_watch_going(self):
        self.github({"acme/widgets#1": [pr(commit="f" * 40), pr()]})

        done = self.status("--watch", url(1))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "SUCCESS")
        self.assertEqual(len(self.calls("read")), 2)

    def test_a_pending_rollup_with_no_pending_check_keeps_the_watch_going(self):
        for rollup in ("PENDING", "EXPECTED"):
            with self.subTest(rollup):
                (self.tmp / "served.json").unlink(missing_ok=True)
                self.github({"acme/widgets#1": [pr(rollup), pr()]})
                before = len(self.calls("read"))

                done = self.status("--watch", url(1))

                self.assertExit(done, 0)
                self.assertHas(self.line(done, url(1)), "SUCCESS")
                self.assertEqual(len(self.calls("read")) - before, 2)

    def test_a_pr_with_no_checks_is_read_twice_more(self):
        self.github({"acme/widgets#1": pr(None)})

        done = self.status("--watch", url(1))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "feat-head")
        self.assertEqual(len(self.calls("read")), 3)

    def test_checks_that_appear_after_a_push_are_watched(self):
        failed = pr("FAILURE", [run_check("lint-job", "FAILURE")])
        self.github({"acme/widgets#1": [pr(None), pr(None), pending("lint-job"), failed]})

        done = self.status("--watch", url(1))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(1)), "lint-job")
        self.assertEqual(len(self.calls("read")), 4)

    def test_merged_and_closed_prs_are_finished_at_once(self):
        merged = pr("PENDING", [run_check("slow-job", status="IN_PROGRESS")], state="MERGED")
        closed = pr("FAILURE", [run_check("lint-job", "FAILURE")], state="CLOSED")
        self.github({"acme/widgets#1": merged, "acme/widgets#2": closed, "acme/widgets#3": pr()})

        done = self.status("--watch", url(1), url(2), url(3))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "MERGED")
        self.assertHas(self.line(done, url(2)), "CLOSED")
        self.assertEqual(len(self.calls("read")), 1)

    def test_a_pr_not_found_fails_the_watch_after_the_others_finish(self):
        self.github({"acme/widgets#1": [pending(), pr()]})

        done = self.status("--watch", url(1), url(99))

        self.assertExit(done, 1)
        self.assertHas(self.line(done, url(99)), "not found")
        self.assertHas(self.line(done, url(1)), "SUCCESS")

    def test_two_failed_reads_in_a_row_are_retried(self):
        reads = ["garbage", "forbidden", "ok", "secondary", "garbage", "ok"]
        self.github({"acme/widgets#1": [pending(), pr()]}, reads=reads)

        done = self.status("--watch", url(1))

        self.assertExit(done, 0)
        self.assertTrue(done.stderr.strip())
        self.assertHas(self.line(done, url(1)), "SUCCESS")
        self.assertEqual(len(self.calls("read")), 6)
        self.assertEqual(self.calls("limit"), [])

    def test_a_hung_read_is_given_up_after_a_minute_and_retried(self):
        self.github({"acme/widgets#1": pr()}, reads=["hang"])

        done = self.status("--watch", url(1))

        self.assertExit(done, 0)
        self.assertTrue(done.stderr.strip())
        self.assertHas(self.line(done, url(1)), "SUCCESS")
        self.assertEqual(len(self.calls("read")), 2)
        self.assertAlmostEqual(self.slept(), 60, delta=1)

    def test_the_third_failed_read_in_a_row_ends_the_watch(self):
        self.github({"acme/widgets#1": pr()}, reads_always="garbage")

        done = self.status("--watch", url(1))

        self.assertExit(done, 1)
        self.assertTrue(done.stderr.strip())
        self.assertEqual(len(self.calls("read")), 3)


class LimitTest(PrStatusCase):
    def test_the_hourly_limit_is_waited_out_until_reset(self):
        for refusal in ("limit", "limited", "limit-untyped"):
            with self.subTest(refusal):
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                (self.tmp / "reads.count").unlink(missing_ok=True)
                self.github({"acme/widgets#1": pr()}, reads=[refusal], reset_in=600)

                done = self.status(url(1), interval="30")

                self.assertExit(done, 0)
                self.assertHas(self.line(done, url(1)), "feat-head")
                first, second = self.calls("read")
                self.assertGreaterEqual(second["at"], self.calls("reset")[0]["reset"] - 1)
                self.assertLess(second["at"] - first["at"], 700)
                self.assertEqual(len(self.calls("limit")), 1)

    def test_the_wait_is_announced_once(self):
        self.github({"acme/widgets#1": [pending(), pr()]}, reads=["limit", "limit", "ok"])

        done = self.status("--watch", url(1), interval="30")

        self.assertExit(done, 0)
        self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)

    def test_it_waits_at_least_one_interval(self):
        for reset_in, remaining in ((-100, 0), (-100, 4000)):
            with self.subTest(remaining=remaining):
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                (self.tmp / "reads.count").unlink(missing_ok=True)
                self.github({"acme/widgets#1": pr()}, reads=["limit"], reset_in=reset_in, remaining=remaining)

                done = self.status(url(1), interval="30")

                self.assertExit(done, 0)
                first, second = self.calls("read")
                self.assertGreaterEqual(second["at"] - first["at"], 30)
                self.assertLess(second["at"] - first["at"], 90)

    def test_a_refusal_with_budget_left_waits_an_interval_not_for_the_reset(self):
        limits = [{"reset_in": 60, "remaining": 0}, {"reset_in": 3600, "remaining": 4000}]
        self.github({"acme/widgets#1": pr()}, reads=["limit", "limit"], limits=limits)

        done = self.status(url(1), interval="30")

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "feat-head")
        self.assertEqual(len(self.calls("read")), 3)
        self.assertAlmostEqual(self.slept(), 60 + 30, delta=5)

    def test_a_refused_limit_query_waits_an_interval(self):
        self.github({"acme/widgets#1": pr()}, reads=["limit"], limit_queries=["limit"])

        done = self.status(url(1), interval="30")

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "feat-head")
        first, second = self.calls("read")
        self.assertGreaterEqual(second["at"] - first["at"], 30)

    def test_it_gives_up_after_65_minutes_of_refusals(self):
        for name, limit_queries in (("limit query answered", "ok"), ("limit query refused", "limit")):
            with self.subTest(name):
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                self.github(
                    {"acme/widgets#1": pr()},
                    reads_always="limit",
                    limit_queries_always=limit_queries,
                    reset_in=-100,
                )

                done = self.status(url(1), interval="120")

                self.assertExit(done, 1)
                self.assertTrue(done.stderr.strip())
                reads = self.calls("read")
                self.assertGreaterEqual(reads[-1]["at"] - reads[0]["at"], CAP - 250)
                self.assertLess(reads[-1]["at"] - reads[0]["at"], CAP + 250)

    def test_the_65_minutes_start_over_after_a_good_read(self):
        reads = ["limit", "ok", "limit", "limit", "ok"]
        self.github({"acme/widgets#1": [pending(), pr()]}, reads=reads, reset_in=2400)

        done = self.status("--watch", url(1), interval="30")

        self.assertExit(done, 0)
        self.assertEqual(len(self.calls("read")), 5)

    def test_nothing_read_before_a_limit_wait_is_printed(self):
        prs = {f"acme/widgets#{n}": pr() for n in range(2, 32)}
        prs["acme/widgets#1"] = [pr(head="old-head"), pr(head="new-head")]
        self.github(prs, reads=["ok", "limit"])

        done = self.status(*(url(n) for n in range(1, 32)), interval="30")

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "new-head")
        self.assertEqual(len(self.calls("read")), 4)

    def test_a_good_batch_does_not_restart_the_65_minutes(self):
        prs = {f"acme/widgets#{n}": pr() for n in range(1, 32)}
        self.github(prs, reads=["ok", "limit"] * 40, reset_in=-100)

        done = self.status(*(url(n) for n in range(1, 32)), interval="120")

        self.assertExit(done, 1)
        self.assertGreater(self.slept(), CAP - 250)
        self.assertLess(self.slept(), CAP + 250)


class SafetyTest(PrStatusCase):
    def test_bad_usage_and_bad_urls_exit_5_without_calling_github(self):
        self.github({"acme/widgets#1": pr()})
        cases = {
            "no URL": [],
            "only --watch": ["--watch"],
            "another host": [url(1), "https://example.com/acme/widgets/pull/1"],
            "trailing newline": [url(1) + "\n"],
            "trailing query text": [url(1), url(1) + '") { x }'],
        }
        for name, args in cases.items():
            with self.subTest(name):
                done = self.status(*args)

                self.assertExit(done, 5)
                self.assertTrue(done.stderr.strip() or done.stdout.strip())
                self.assertEqual(self.calls(), [])

    def assertPrintable(self, text):
        self.assertEqual(sorted(repr(c) for c in set(text) & CONTROL), [], text)

    def test_control_characters_from_github_are_not_printed(self):
        nasty = pr("FAILURE", [run_check("bad\x1b[31m\njob\r\x07\x9b", "FAILURE")], head="head\x1b]0;x\x07")
        self.github({"acme/widgets#1": nasty})

        done = self.status(url(1))

        self.assertExit(done, 0)
        self.assertHas(self.line(done, url(1)), "bad")
        self.assertEqual(len(done.stdout.splitlines()), 1, done.stdout)
        self.assertPrintable(done.stdout)

    def test_control_characters_in_a_refusal_are_not_printed(self):
        self.github({"acme/widgets#1": pr()}, reads_always="forbidden")

        done = self.status(url(1))

        self.assertExit(done, 1)
        self.assertHas(done.stderr, "accessible")
        self.assertPrintable(done.stderr)


if __name__ == "__main__":
    unittest.main()
