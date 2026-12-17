#!/usr/bin/env python3
"""usage: state-set.py <run> mode <key> <value>
       state-set.py <run> mode --set <key>=<value> [<key>=<value> ...]
       state-set.py <run> <units|trace|findings> <row-key> <column> <value>
       state-set.py <run> <units|trace|findings> --set <row-key> <column>=<value> ... [--set <row-key> ...]
       state-set.py <run> <units|trace|findings> --add <row-key> [<column>=<value> ...]
       state-set.py <run> <units|trace|findings> --drop <row-key>
Edits <run>/state.md in place and prints nothing. A row is addressed by its first column, a column by its header
without the part in brackets. Statuses: units planned|building|review|shipping|closed, trace open|partial|done|blocked,
findings open|fixed|human; --add starts at the first. A value can't hold a newline; a `|` is escaped. --set applies
all its fields in order, or none. A section in an older format is refused: edit it by hand.
Exits 1 on a refusal, with one line on stderr, and 5 on bad usage.
"""

import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from host_os import replace, utf8_stdio

USAGE = 5
PAIR_MIN = 2
MODE_ARGS = 2
SET_ARGS = 3
RUN_ARGS = 3
ADD_MIN = 2
REFUSED = 1
MODE_KEY = re.compile(r"[a-z][a-z0-9 _-]*")
RULE = re.compile(r"[ \t]*\|[ \t:|-]*-[ \t:|-]*")
TABLE_ROW = re.compile(r"[ \t]*\|")
SECTIONS = {
    "units": ("## Units", ["planned", "building", "review", "shipping", "closed"]),
    "trace": ("## Acceptance trace", ["open", "partial", "done", "blocked"]),
    "findings": ("## Non-blocking findings", ["open", "fixed", "human"]),
}
MODE_HEAD = "## Mode, phase, current unit"
NEWLINES = "\n\r"


class Usage(Exception):
    pass


class Refusal(Exception):
    pass


def trim(text):
    return text.strip(" \t")


def norm(header):
    return trim(re.sub(r"[ \t]*\(.*\)$", "", header, count=1)).lower()


def cells(line):
    line = line.replace("\\|", "\001")
    line = re.sub(r"^[ \t]*\|", "", line, count=1)
    line = re.sub(r"\|[ \t]*$", "", line, count=1)
    if line == "":
        return []
    return [trim(c).replace("\001", "\\|") for c in line.split("|")]


def render(parts):
    return "|" + "".join(f" {c} |" for c in parts)


def has_newline(text):
    return any(c in text for c in NEWLINES)


def pair(arg):
    """(key, value) of a `key=value` argument, split at the first `=`; anything else is bad usage."""
    if len(arg) < PAIR_MIN or "=" not in arg[1:]:
        raise Usage
    key, _, value = arg.partition("=")
    return key, value


def parse_batch(args, mode):
    """One (row, column, value) per field from key=value pairs (mode) or --set groups (tables)."""
    if not args:
        raise Usage
    if mode:
        return [("", *pair(a)) for a in args]
    fields = []
    rest = list(args)
    while rest:
        row = rest.pop(0)
        if row == "--set" or not rest or rest[0] == "--set":
            raise Usage
        while rest and rest[0] != "--set":
            fields.append((row, *pair(rest.pop(0))))
        if rest:
            rest.pop(0)
            if not rest:
                raise Usage
    return fields


def escape(text):
    return text.replace("|", "\\|")


@dataclass
class Plan:
    """What to do to state.md: the section, the operation and its fields."""

    table: str
    op: str
    head: str
    fields: list = field(default_factory=list)
    key: str = ""
    add: list = field(default_factory=list)
    batch: bool = False

    @property
    def statuses(self):
        return SECTIONS[self.table][1] if self.table in SECTIONS else []


def mode_plan(args, batch):
    if batch:
        fields = parse_batch(args, True)
        for _, column, value in fields:
            if has_newline(column + value):
                raise Refusal(
                    f"mode key {column.replace(chr(10), ' ').replace(chr(13), ' ')}: a value can't hold a newline"
                )
            if not MODE_KEY.fullmatch(column):
                raise Refusal(f"mode key {column}: invalid; use lowercase letters, digits, spaces, _ or -")
    else:
        if len(args) != MODE_ARGS:
            raise Usage
        if not MODE_KEY.fullmatch(args[0]):
            raise Refusal(f"invalid mode key '{args[0]}': use lowercase letters, digits, spaces, _ or -")
        fields = [("", args[0], args[1])]
    return Plan("mode", "mode", MODE_HEAD, fields=fields, batch=batch)


def table_plan(table, args, batch):
    head = SECTIONS[table][0]
    if batch:
        fields = []
        for row, column, value in parse_batch(args, False):
            if has_newline(row + column + value):
                where = f"{table} row {row.replace(chr(10), ' ').replace(chr(13), ' ')} column"
                raise Refusal(
                    f"{where} {column.replace(chr(10), ' ').replace(chr(13), ' ')}: a value can't hold a newline"
                )
            fields.append((escape(row), column, escape(value)))
        return Plan(table, "set", head, fields=fields, batch=True)
    flag = args[0]
    if flag == "--add":
        if len(args) < ADD_MIN or not args[1]:
            raise Usage
        add = [(c, escape(v)) for c, v in map(pair, args[2:])]
        return Plan(table, "add", head, key=escape(args[1]), add=add)
    if flag == "--drop":
        if len(args) != ADD_MIN:
            raise Usage
        return Plan(table, "drop", head, key=escape(args[1]))
    if len(args) != SET_ARGS:
        raise Usage
    return Plan(table, "set", head, fields=[(escape(args[0]), args[1], escape(args[2]))])


def build_plan(table, args):
    batch = bool(args) and args[0] == "--set"
    if batch:
        args = args[1:]
    elif any(has_newline(a) for a in args):
        raise Refusal("a value can't hold a newline")
    if table == "mode":
        return mode_plan(args, batch)
    if table in SECTIONS:
        return table_plan(table, args, batch)
    raise Usage


class Editor:
    """state.md as 1-indexed lines, edited by one Plan; any refusal leaves the file as it was."""

    def __init__(self, text, plan):
        self.eol = "\r\n" if "\r\n" in text else "\n"
        text = text.replace("\r\n", "\n")
        self.lines = [None, *text.split("\n")[: -1 if text.endswith("\n") else None]]
        self.plan = plan
        self.prefix = ""

    def fail(self, message):
        raise Refusal(self.prefix + message)

    @property
    def count(self):
        return len(self.lines) - 1

    def insert_after(self, at, text):
        self.lines.insert(at + 1, text)
        self.end += 1

    def mode_set(self, key, value):
        top = self.start
        for i in range(self.start + 1, self.end):
            if self.lines[i].startswith(key + ":"):
                self.lines[i] = f"{key}: {value}"
                return
            if re.search(r"[^ \t]", self.lines[i]):
                top = i
        if top == self.start:
            self.insert_after(self.start, "")
            self.insert_after(self.start + 1, f"{key}: {value}")
        else:
            self.insert_after(top, f"{key}: {value}")

    def column(self, name):
        wanted = norm(name)
        for i, header in enumerate(self.norms, 1):
            if header == wanted:
                return i
        self.fail(f"unknown column `{name}` in {self.plan.table}; columns: {', '.join(self.headers)}")

    def check_status(self, value):
        if value not in self.plan.statuses:
            self.fail(f"invalid status `{value}` for {self.plan.table}; use one of: {' '.join(self.plan.statuses)}")

    def set_cell(self, row, name, value):
        col = self.column(name)
        if col == 1:
            self.fail("the key column can't be set; --drop the row and --add it")
        parts = cells(self.lines[row])
        parts += [""] * (self.width - len(parts))
        parts[col - 1] = value
        if col == self.status:
            self.check_status(value)
        self.lines[row] = render(parts)

    def locate(self):
        head = self.plan.head
        self.start = next((i for i in range(1, self.count + 1) if self.lines[i].startswith(head)), 0)
        if not self.start:
            self.fail(f"state.md has no `{head}` section")
        self.end = next(
            (e for e in range(self.start + 1, self.count + 1) if self.lines[e].startswith("## ")), self.count + 1
        )

    def read_table(self):
        head = self.plan.head
        h = next((i for i in range(self.start + 1, self.end) if TABLE_ROW.match(self.lines[i])), self.end)
        if h >= self.end or h + 1 > self.count or not RULE.fullmatch(self.lines[h + 1]):
            self.fail(f"section `{head}` isn't in table format; edit it by hand")
        self.headers = cells(self.lines[h])
        self.norms = [norm(x) for x in self.headers]
        self.width = len(self.headers)
        self.keys, self.rows, self.last = [], {}, h + 1
        for i in range(h + 2, self.end):
            if not TABLE_ROW.match(self.lines[i]):
                break
            self.last = i
            parts = cells(self.lines[i])
            key = parts[0] if parts else ""
            self.keys.append(key)
            self.rows[key] = i
        self.status = next((i for i, n in enumerate(self.norms, 1) if n == "status"), 0)

    def no_row(self, key):
        self.fail(f"no row `{key}` in {self.plan.table}; rows: {', '.join(self.keys) or '(none)'}")

    def apply(self):
        plan = self.plan
        self.locate()
        if plan.op == "mode":
            for _, key, value in plan.fields:
                self.mode_set(key, value)
            return
        self.read_table()
        if plan.op == "add":
            self.add_row()
        elif plan.op == "drop":
            if plan.key not in self.rows:
                self.no_row(plan.key)
            del self.lines[self.rows[plan.key]]
        else:
            for row, column, value in plan.fields:
                if plan.batch:
                    self.prefix = f"{plan.table} row {row} column {column}: "
                if row not in self.rows:
                    self.no_row(row)
                self.set_cell(self.rows[row], column, value)

    def add_row(self):
        plan = self.plan
        if plan.key in self.rows:
            self.fail(f"row `{plan.key}` is already in {plan.table}")
        parts = [plan.key] + [""] * (self.width - 1)
        if self.status:
            parts[self.status - 1] = plan.statuses[0]
        for name, value in plan.add:
            col = self.column(name)
            if col == 1:
                self.fail("the key column is set by the row key")
            parts[col - 1] = value
            if col == self.status:
                self.check_status(value)
        self.lines.insert(self.last + 1, render(parts))

    def text(self):
        return "".join(line + self.eol for line in self.lines[1:])


def run(argv):
    if len(argv) < RUN_ARGS or not argv[0] or not argv[1] or not argv[2]:
        raise Usage
    directory = Path(argv[0])
    if not (directory / "team.env").is_file() or not (directory / "state.md").is_file():
        raise Usage
    path = Path(os.path.realpath(directory)) / "state.md"
    plan = build_plan(argv[1], argv[2:])
    text = path.read_bytes().decode("utf-8", errors="surrogateescape")
    editor = Editor(text, plan)
    editor.apply()
    fd, tmp = tempfile.mkstemp(prefix=".state.md.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(editor.text().encode("utf-8", errors="surrogateescape"))
        replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main():
    try:
        run(sys.argv[1:])
    except Usage:
        print(__doc__.strip(), file=sys.stderr)
        return USAGE
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return REFUSED
    return 0


if __name__ == "__main__":
    utf8_stdio()
    sys.exit(main())
