#!/usr/bin/env python3
"""usage: admiral-io.py item <draft.json>          publish an inbox item to $ADMIRAL_INBOX/<id>.json
       admiral-io.py report <draft.json>        publish the Admiral report to $ADMIRAL_REPORT
       admiral-io.py answer <inbox-dir> <id>    print <inbox-dir>/<id>.answer.json to stdout
       admiral-io.py answer-write <inbox-dir> <id> <draft.json>
                                                write the answer to question item <id> as <inbox-dir>/<id>.answer.json
       admiral-io.py advise <draft.json>        print one {"stakes","reason","cost"} line for the call in the draft
Write the draft with a file tool. item, report, answer-write and advise check it against
references/admiral-*.schema.json.
With ADMIRAL_INBOX (item) or ADMIRAL_REPORT (report) unset they do nothing and exit 0. Items and answers are never
overwritten; a report is replaced. Exits 2 on an invalid draft or id, an existing item or (answer-write) no such
question; 3 when the answer isn't there yet; 4 when (answer-write) an answer exists; 5 on usage. advise exits 2 only on
an invalid draft and otherwise prints "high" with a reason, so a failed judge never stops the run.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from host_os import utf8_stdio, which

HERE = Path(os.path.realpath(__file__)).parent
REFS = HERE.parent / "references"
CHECK = HERE / "schema-check.py"
# The item schema's "id" pattern; keep the two in step.
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
USAGE = 5
ARGS = {"item": 1, "report": 1, "answer": 2, "answer-write": 3, "advise": 1}


def py(script, *args, **kw):
    return subprocess.run([sys.executable, str(script), *args], check=False, **kw)


def schema_check(schema, *args, **kw):
    return py(CHECK, str(REFS / schema), *args, **kw).returncode


def valid_answer(text):
    fd, tmp = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        return (
            schema_check(
                "admiral-advise-answer.schema.json", tmp, capture_output=True, encoding="utf-8", errors="replace"
            )
            == 0
        )
    finally:
        os.unlink(tmp)


def err(message):
    print(message, file=sys.stderr)


def item(draft):
    inbox = os.environ.get("ADMIRAL_INBOX", "")
    if not inbox:
        err("ADMIRAL_INBOX isn't set; no inbox item written")
        return 0
    inbox = inbox[:-1] if inbox.endswith("/") else inbox
    if inbox == "":
        err("ADMIRAL_INBOX is the root directory")
        return 2
    # --into never replaces an existing entry (file, directory or symlink): Admiral never edits an item.
    return 0 if schema_check("admiral-inbox-item.schema.json", draft, "--into", inbox) == 0 else 2


def report(draft):
    target = os.environ.get("ADMIRAL_REPORT", "")
    if not target:
        err("ADMIRAL_REPORT isn't set; no report written")
        return 0
    return 0 if schema_check("admiral-report.schema.json", draft, "--to", target) == 0 else 2


def answer(inbox, item_id):
    if not ID.fullmatch(item_id):
        err(f"invalid item id '{item_id}'")
        return 2
    path = Path(inbox, f"{item_id}.answer.json")
    if not path.is_file():
        return 3
    try:
        text = path.read_text(encoding="utf-8", errors="replace").rstrip("\n")
    except OSError:
        return 3
    try:
        json.loads(text)
    except ValueError:
        err(f"{path} isn't valid JSON yet; treating {item_id} as not answered")
        return 3
    print(text)
    return 0


class Done(Exception):
    """End the script with this exit code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def bail(code, message=""):
    if message:
        err(message)
    raise Done(code)


def answer_write(inbox, item_id, draft):
    if not ID.fullmatch(item_id):
        bail(2, f"invalid item id '{item_id}'")
    question, answered = Path(inbox, f"{item_id}.json"), Path(inbox, f"{item_id}.answer.json")
    if not question.is_file() or question.is_symlink():
        bail(2, f"no item {question} to answer")
    if os.path.lexists(answered):
        bail(4, f"{answered} already exists; left as it is")
    if schema_check("admiral-answer.schema.json", draft) != 0:
        bail(2)
    if py(HERE / "answer-check.py", str(question), draft).returncode != 0:
        bail(2)
    # --new links the file into place, so an answer Admiral wrote meanwhile is never replaced.
    if schema_check("admiral-answer.schema.json", draft, "--new", str(answered)) != 0:
        if os.path.lexists(answered):
            bail(4, f"{answered} was written meanwhile; left as it is")
        bail(2)
    return 0


def high(reason):
    print(json.dumps({"stakes": "high", "reason": reason, "cost": None}))
    raise Done(0)


def judge(draft):
    """admiral advise's one-line answer for the draft; it has its own one-minute timeout and answers high."""
    try:
        with open(draft, "rb") as stdin:
            done = subprocess.run(
                [which("admiral") or "admiral", "advise"], stdin=stdin, capture_output=True, check=False
            )
    except OSError:
        high("admiral advise exited 127")
    if done.returncode != 0:
        high(f"admiral advise exited {done.returncode}")
    out = done.stdout.decode("utf-8", errors="replace").rstrip("\n")
    if not out or "\n" in out:
        high("admiral advise gave an unusable answer")
    return out


def advise(draft):
    if schema_check("admiral-advise-draft.schema.json", draft) != 0:
        bail(2)
    if py(HERE / "advise-check.py", draft).returncode != 0:
        bail(2)
    if not os.environ.get("ADMIRAL_SHIP"):
        high("ADMIRAL_SHIP is unset, so there is no judge")
    if not which("admiral"):
        high("no admiral on PATH")
    out = judge(draft)
    if not valid_answer(out):
        high("admiral advise gave an unusable answer")
    print(out)
    return 0


def run(argv):
    if not argv or ARGS.get(argv[0]) != len(argv) - 1:
        print(__doc__.strip())
        return USAGE
    handler = {"item": item, "report": report, "answer": answer, "answer-write": answer_write, "advise": advise}
    try:
        return handler[argv[0]](*argv[1:])
    except Done as end:
        return end.code


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(run(sys.argv[1:]))
