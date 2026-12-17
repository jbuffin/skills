"""The report of a boat that can't write its own: when it got its current job, and saving its answer to that job."""

import json
import time
from pathlib import Path

from admiral_lib import NAME_RE, epoch, replace_file


def tasking_path(team, name):
    return team.dir / f"admiral-{name}"


def start_job(team, name, harness, since=None):
    replace_file(tasking_path(team, name), f"{harness} {time.time() if since is None else since}\n")


def read_job(team, name):
    """(harness, since) of a boat whose report the driver saves, else None."""
    if not NAME_RE.fullmatch(name):
        return None
    try:
        harness, since = tasking_path(team, name).read_text(encoding="utf-8").split()
        return harness, float(since)
    except (OSError, ValueError):
        return None


def restart_job(team, name):
    job = read_job(team, name)
    if job:
        start_job(team, name, job[0])


def forget_job(team, name):
    tasking_path(team, name).unlink(missing_ok=True)


def given(harness, entry, body):
    """Whether a transcript line records a message given to the session: what it writes afterwards answers it."""
    if harness == "codex":
        item = body.get("item")
        return body.get("type") == "item_completed" and isinstance(item, dict) and item.get("type") == "UserMessage"
    # Copilot writes messages of its own under this type too: a sub-agent's prompt, or one with a source
    return entry.get("type") == "user.message" and not entry.get("agentId") and not body.get("source")


def closing_text(harness, entry, body):
    """The text of a transcript line that closes a turn, else None."""
    if harness == "codex":
        done = entry.get("type") == "event_msg" and body.get("type") == "task_complete"
        return body.get("last_agent_message") if done else None
    if entry.get("type") != "assistant.message" or body.get("toolRequests") or entry.get("agentId"):
        return None
    return None if body.get("agentId") else body.get("content")


def answer(harness, transcript, since):
    """The last closing message after the first message given at or after `since`, else ""."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return ""
    asked, message = False, ""
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        body = entry.get("payload" if harness == "codex" else "data") if isinstance(entry, dict) else None
        if not isinstance(body, dict):
            continue
        if asked:
            text = closing_text(harness, entry, body)
            message = text if isinstance(text, str) and text else message
        elif given(harness, entry, body):
            at = epoch(str(entry.get("timestamp")))
            asked = at is not None and at >= int(since * 1000) / 1000
    return message


def save_report(team, name, boat):
    """A read-only Codex or Copilot boat can't write, so its closing message becomes its report."""
    job = read_job(team, name)
    if not job:
        return
    harness, since = job
    # an idle Codex boat can read as underway again; a Copilot message doesn't say its turn is over, so that one waits
    if harness != "codex" and boat.get("state") != "idle":
        return
    message = answer(harness, str(boat.get("transcript") or ""), since)
    if not message:
        return
    text = message.rstrip("\n") + "\n"
    reports = team.dir / "reports"
    report, marker = reports / f"{name}.md", reports / f"{name}.done"
    try:
        saved = marker.is_file() and marker.stat().st_mtime >= since
        if saved and report.read_bytes() == text.encode("utf-8"):
            return
        reports.mkdir(exist_ok=True)
        replace_file(report, text)
        replace_file(marker, "")
    except OSError:
        return
