#!/usr/bin/env python3
"""usage: watch-ci.py <run-dir> <branch> [workflow]     (run in the background)
Waits for the CI run of <workflow> (default $CI_WORKFLOW) on <branch>'s local head, then prints
"<conclusion> | <job>: <conclusion> ; ...". Exits 0 on success, 1 on failure or no run within 10 minutes. A failed
run's log goes to <run-dir>/ci-<branch>-<sha7>.log; it prints that path and up to 20 failing lines.
Optional environment: WATCH_CI_INTERVAL, seconds between polls (default 20).
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent.parent.parent / "agent-teammates" / "scripts"))

from host_os import exe, utf8_stdio
from team_env import read_env_file

USAGE = 5
MIN_ARGS = 2
WORKFLOW_ARG = 3
TRIES = 30
DEFAULT_INTERVAL = 20
SHOWN = 20
WIDTH = 200
# cmd.exe reads `&` or `|` in an argument of a `.cmd` shim as its own
BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
FAILING = re.compile(r"fail|error|panic|exception|assert", re.IGNORECASE)
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?")


def interval():
    try:
        return max(0.0, float(os.environ.get("WATCH_CI_INTERVAL", DEFAULT_INTERVAL)))
    except ValueError:
        return float(DEFAULT_INTERVAL)


def find_run(repo, branch, workflow, sha):
    """(run id or "", the last line gh failed with) after up to TRIES polls of `gh run list`."""
    error = ""
    gh = exe("gh")
    for attempt in range(TRIES):
        listed = subprocess.run(
            [gh, "run", "list", "--branch", branch, "--workflow", workflow, "--json", "databaseId,headSha"],
            cwd=repo,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if listed.returncode == 0:
            error = ""
            try:
                runs = json.loads(listed.stdout)
            except ValueError:
                runs = []
            for entry in runs if isinstance(runs, list) else []:
                if isinstance(entry, dict) and entry.get("headSha") == sha and entry.get("databaseId") is not None:
                    return str(entry["databaseId"]), error
        else:
            lines = listed.stderr.strip().splitlines()
            error = lines[-1] if lines else ""
        if attempt < TRIES - 1:
            time.sleep(interval())
    return "", error


def summary(repo, run_id):
    """`<conclusion> | <job>: <conclusion> ; ...`, or "" when gh can't say."""
    done = subprocess.run(
        [exe("gh"), "run", "view", run_id, "--json", "conclusion,jobs"],
        cwd=repo,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    try:
        data = json.loads(done.stdout)
        jobs = " ; ".join(f"{job['name']}: {job.get('conclusion') or ''}" for job in data.get("jobs") or [])
        return f"{data.get('conclusion') or ''} | {jobs}"
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


def cut_text(line):
    """What `cut -f3-` leaves of a `--log-failed` line, then without its leading timestamp."""
    text = "\t".join(line.split("\t")[2:]) if "\t" in line else line
    return TIMESTAMP.sub("", text, count=1) if TIMESTAMP.match(text) else text


def keep_log(repo, run_dir, branch, sha, run_id):
    log = run_dir / f"ci-{re.sub('[^A-Za-z0-9._-]', '-', branch)}-{sha[:7]}.log"
    with open(log, "wb") as out:
        done = subprocess.run(
            [exe("gh"), "run", "view", run_id, "--log-failed"],
            cwd=repo,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=False,
        )
        if done.returncode != 0:
            out.write(b"(gh run view --log-failed failed; the lines above are its error)\n")
    print(f"failed log: {log}")
    text = [cut_text(line) for line in log.read_text(encoding="utf-8", errors="replace").splitlines()]
    shown = [line for line in text if FAILING.search(line)][:SHOWN] or text[-SHOWN:]
    print("\n".join(line[:WIDTH] for line in shown))


def run(argv):
    if len(argv) < MIN_ARGS or not argv[0] or not BRANCH.fullmatch(argv[1]) or not Path(argv[0], "team.env").is_file():
        print(__doc__.strip())
        return USAGE
    run_dir, branch = Path(os.path.realpath(argv[0])), argv[1]
    values = read_env_file(run_dir / "team.env")

    def setting(key):
        return values[key] if key in values else os.environ.get(key, "")

    workflow = (argv[2] if len(argv) >= WORKFLOW_ARG else "") or setting("CI_WORKFLOW")
    repo = setting("REPO") or setting("WORKTREE")
    done = subprocess.run(
        [exe("git"), "-C", repo, "rev-parse", "--verify", "-q", branch],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    sha = done.stdout.strip()
    if done.returncode != 0 or not sha:
        print(f"branch {branch} not found in {repo}")
        return 1
    if not Path(repo).is_dir():
        print(f"can't cd to {repo}")
        return 1
    run_id, error = find_run(repo, branch, workflow, sha)
    if not run_id:
        print(f"no {workflow} run found for {branch} at {sha}" + (f"; gh failed: {error}" if error else ""))
        return 1
    watched = subprocess.run(
        [exe("gh"), "run", "watch", run_id, "--exit-status", "--interval", "60"],
        cwd=repo,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    text = summary(repo, run_id)
    if text:
        print(text)
    if watched.returncode == 0:
        return 0
    keep_log(repo, run_dir, branch, sha, run_id)
    return 1


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
