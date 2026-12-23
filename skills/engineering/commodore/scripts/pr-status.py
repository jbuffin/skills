#!/usr/bin/env python3
"""usage: pr-status.py [--watch] <PR URL>...     (run in the background)
Reads every PR in one GraphQL query per 30 and prints one line per PR: URL, state, draft, head -> base, short head,
mergeable, merge state, check rollup, then `failing:` and `pending:` check names.
With --watch it rereads them until no check is pending, printing the lines that change and then the final ones.
On GitHub's hourly GraphQL limit, with or without --watch, it waits and reads again, for up to 65 minutes.
Exit 0: every PR was read; with --watch, every PR ended with green or no checks, or is merged or closed.
Exit 1: a PR was not found or not read; with --watch, or a check rollup that failed. Exit 5: bad usage.
Optional environment: PR_STATUS_INTERVAL, seconds between reads with --watch (default 60).
"""

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

from host_os import exe, utf8_stdio

USAGE = 5
BATCH = 30
DEFAULT_INTERVAL = 60
GIVE_UP = 65 * 60
TRIES = 3
GH_TIMEOUT = 60
PR_URL = re.compile(r"https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/pull/([0-9]+)")
PASSED = ("SUCCESS", "NEUTRAL", "SKIPPED")
WAITING = ("EXPECTED", "IN_PROGRESS", "PENDING", "QUEUED", "REQUESTED", "WAITING")
LIMIT_QUERY = "{ rateLimit(dryRun: true) { remaining resetAt } }"
FIELDS = """fragment F on PullRequest {
  state isDraft headRefName baseRefName headRefOid mergeable mergeStateStatus
  commits(last: 1) { nodes { commit { oid statusCheckRollup { state contexts(first: 100) {
    totalCount
    checkRunCountsByState { state count }
    statusContextCountsByState { state count }
    nodes { __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state } }
  } } } } }
}"""


class Failed(Exception):
    pass


class Limited(Exception):
    pass


class GaveUp(Exception):
    pass


def clean(text):
    """GitHub's text on one line with nothing a terminal would act on."""
    return "".join(c if c.isprintable() else "?" for c in text)


def say(text, stream=None):
    print(clean(text), file=stream or sys.stdout, flush=True)


def interval():
    try:
        return max(0.0, float(os.environ.get("PR_STATUS_INTERVAL", DEFAULT_INTERVAL)))
    except ValueError:
        return float(DEFAULT_INTERVAL)


def hourly(error):
    message = str(error.get("message") or "")
    if "secondary rate limit" in message.lower():
        return False
    if error.get("type"):
        return error["type"] in ("RATE_LIMIT", "RATE_LIMITED")
    return "API rate limit" in message


def graphql(query, variables):
    """(data, errors) of one request. gh exits 1 on any error, even beside good data, so stdout is read first."""
    try:
        done = subprocess.run(
            [exe("gh"), "api", "graphql", "--hostname", "github.com", "--input", "-"],
            input=json.dumps({"query": query, "variables": variables}),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=GH_TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        raise Failed(f"gh gave no answer in {GH_TIMEOUT} seconds") from error
    except OSError as error:
        raise Failed(f"gh did not start: {error}") from error
    try:
        body = json.loads(done.stdout)
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    data, errors = body.get("data"), body.get("errors")
    if not errors and (done.returncode != 0 or not isinstance(data, dict)):
        errors = [{"message": body.get("message") or done.stderr.strip() or "gh gave no answer"}]
    errors = errors or []
    if any(hourly(e) for e in errors):
        raise Limited
    return data, errors


def read_batch(prs):
    """(node, errors) for each (url, owner, name, number), from one aliased query."""
    declared, selected, variables = [], [], {}
    for i, (_, owner, name, number) in enumerate(prs):
        declared.append(f"$o{i}: String!, $n{i}: String!, $p{i}: Int!")
        selected.append(f"pr{i}: repository(owner: $o{i}, name: $n{i}) {{ pullRequest(number: $p{i}) {{ ...F }} }}")
        variables.update({f"o{i}": owner, f"n{i}": name, f"p{i}": number})
    query = f"query({', '.join(declared)}) {{ {' '.join(selected)} }}\n{FIELDS}"
    data, errors = graphql(query, variables)
    own = {f"pr{i}": [] for i in range(len(prs))}
    for error in errors:
        path = error.get("path")
        if not isinstance(data, dict) or not path or path[0] not in own:
            raise Failed(error.get("message") or "GitHub refused the query")
        own[path[0]].append(error)
    return [(((data.get(alias) or {}).get("pullRequest")), found) for alias, found in own.items()]


def reset_time():
    """When the hourly limit resets, or None when GitHub won't say or shows budget left."""
    try:
        data, errors = graphql(LIMIT_QUERY, {})
        # One account has two counters with separate resets, so budget left means this reset isn't the refusal's.
        if errors or data["rateLimit"]["remaining"] > 0:
            return None
        stamp = datetime.strptime(data["rateLimit"]["resetAt"], "%Y-%m-%dT%H:%M:%SZ")
    except (Failed, Limited, KeyError, TypeError, ValueError):
        return None
    return stamp.replace(tzinfo=timezone.utc).timestamp()


def read(prs, pause):
    """read_batch over every PR, waiting out the hourly limit."""
    start = time.monotonic()
    announced = False
    while True:
        answers = []
        try:
            while len(answers) < len(prs):
                answers += read_batch(prs[len(answers) : len(answers) + BATCH])
            return answers
        except Limited:
            elapsed = time.monotonic() - start
            if elapsed >= GIVE_UP:
                raise GaveUp("GitHub refused every read for 65 minutes (hourly GraphQL limit)") from None
            reset = reset_time()
            if not announced:
                until = "" if reset is None else f" until {datetime.fromtimestamp(reset, timezone.utc):%H:%M:%SZ}"
                say(f"pr-status.py: hourly GraphQL limit reached; waiting{until}", sys.stderr)
                announced = True
            wait = pause if reset is None else min(reset - time.time(), GIVE_UP - elapsed)
            time.sleep(max(pause, wait))


def checks(rollup):
    """The words for a head's checks, and whether any is still pending."""
    contexts = rollup["contexts"]
    failing, pending = [], []
    for node in contexts["nodes"]:
        if node["__typename"] == "CheckRun":
            name, result = node["name"], node["conclusion"]
            if node["status"] != "COMPLETED":
                result = "PENDING"
        else:
            name, result = node["context"], node["state"]
        if result in WAITING:
            pending.append(name)
        elif result not in PASSED:
            failing.append(f"{name} ({result})")
    words = [rollup["state"]]
    # Never greener than GitHub: its verdict can wait on a check it has not named yet.
    waiting = bool(pending) or rollup["state"] in ("EXPECTED", "PENDING")
    total, shown = contexts["totalCount"], len(contexts["nodes"])
    if total > shown:
        counted = (contexts["checkRunCountsByState"] or []) + (contexts["statusContextCountsByState"] or [])
        left = sum(c["count"] for c in counted if c["state"] in WAITING)
        waiting = waiting or left > 0
        words.append(f"(names cut at {shown} of {total} checks; {left} pending in all)")
    if failing:
        words.append(f"failing: {', '.join(failing)}")
    if pending:
        words.append(f"pending: {', '.join(pending)}")
    return words, waiting


def judge(url, node, errors):
    """(line, verdict, head): verdict is green, failed, pending, none, closed, missing or unread."""
    if errors:
        if any(e.get("type") == "NOT_FOUND" and e["path"][1:] in ([], ["pullRequest"]) for e in errors):
            return f"{url} not found", "missing", None
        return f"{url} not read: {errors[0].get('message') or 'GitHub gave no reason'}", "unread", None
    if not node:
        return f"{url} not read: GitHub gave no answer for it", "unread", None
    head = node["headRefOid"]
    commits = node["commits"]["nodes"]
    commit = commits[-1]["commit"] if commits else None
    rollup = commit["statusCheckRollup"] if commit else None
    if commit and commit["oid"] != head:
        words, verdict = ["PENDING (no checks read for this head yet)"], "pending"
    elif rollup is None:
        words, verdict = ["no checks"], "none"
    else:
        words, waiting = checks(rollup)
        verdict = "pending" if waiting else "green" if rollup["state"] == "SUCCESS" else "failed"
    if node["state"] != "OPEN":
        verdict = "closed"
    line = [url, node["state"], *(["draft"] if node["isDraft"] else []), node["headRefName"], "->", node["baseRefName"]]
    line += [head[:7], node["mergeable"], node["mergeStateStatus"], *words]
    return " ".join(line), verdict, head


def report(prs, pause):
    return [judge(pr[0], *answer) for pr, answer in zip(prs, read(prs, pause))]


def once(prs, pause):
    results = report(prs, pause)
    for line, _, _ in results:
        say(line)
    return 1 if any(verdict in ("missing", "unread") for _, verdict, _ in results) else 0


def watch(prs, pause):
    shown = [None] * len(prs)
    # Per PR: what its last reads agreed on (no checks, or unreadable) and how many of them did.
    repeats = [(None, 0)] * len(prs)
    failures = 0
    while True:
        try:
            results = report(prs, pause)
        except Failed as failure:
            failures += 1
            say(f"pr-status.py: read failed: {failure}", sys.stderr)
            if failures == TRIES:
                return 1
            time.sleep(pause)
            continue
        failures = 0
        done = True
        for i, (_, verdict, head) in enumerate(results):
            seen, count = repeats[i]
            count = count + 1 if seen == (verdict, head) else 1
            repeats[i] = ((verdict, head), count)
            if verdict == "pending" or (verdict in ("none", "unread") and count < TRIES):
                done = False
        for i, (line, _, _) in enumerate(results):
            if done or line != shown[i]:
                say(line)
                shown[i] = line
        if done:
            return 1 if any(verdict in ("failed", "missing", "unread") for _, verdict, _ in results) else 0
        time.sleep(pause)


def run(argv):
    watching = argv[:1] == ["--watch"]
    urls = argv[1:] if watching else argv
    matches = [PR_URL.fullmatch(url) for url in urls]
    if not urls or not all(matches):
        print(__doc__.strip(), file=sys.stderr)
        return USAGE
    prs = [(m[0], m[1], m[2], int(m[3])) for m in matches]
    try:
        return (watch if watching else once)(prs, interval())
    except (Failed, GaveUp) as failure:
        say(f"pr-status.py: {failure}", sys.stderr)
        return 1


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
