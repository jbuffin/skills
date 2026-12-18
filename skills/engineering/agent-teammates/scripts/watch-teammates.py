#!/usr/bin/env python3
"""usage: watch-teammates.py <team-dir>
       watch-teammates.py --until-event <max-min> <team-dir>
       watch-teammates.py --stream <team-dir>
With no flag it is one bounded call: it exits after the first event, or after 30 polls.
--until-event <max-min> sets that poll cap. --stream never exits; use it only under the Monitor tool.
Polls every 60 s, from the driver's session status and the team's .done markers. Emits one line per event:
  DONE <name>              reports/<name>.done appeared or was touched
  BLOCKED <name> <id>      its turn ended (or it's waiting on a prompt) with no new .done; twice running
  STALL <name> <id> <min>  working, but its transcript hasn't changed for <min> (>= STALL_MIN) minutes
  STALE <name> <id> <min>  still working 45, 90, ... minutes after being (re-)tasked, with no new .done
  GONE <name> <id> <state> its session stopped, failed, was retired by the daemon or vanished without being closed,
                           even after a fresh .done
BLOCKED, STALL and GONE each repeat at most every 10 minutes per teammate. A re-task starts the BLOCKED and STALL
limit and the BLOCKED count over. STALL_MIN comes from team.env (default 10).
A bounded call polls once a minute and exits 0 right after the poll that printed an event, or after <max-min> polls
(30 without the flag) with none, printing `WATCH timeout <max-min>`. Run it again to keep waiting.
The BLOCKED counts, alert times and tasked-at times persist in <team-dir>/.watch-state, so a rerun neither repeats a
DONE nor resets the two-polls-in-a-row and 10-minute rules. --stream writes no .watch-state.
"""

import os
import re
import sys
import time

import drv
from team_env import Refusal, Team, column, main, usage

POLL = 60
REPEAT = 600
STALE_EVERY = 2700
GONE_STATES = ("stopped", "failed", "missing", "retired")
BLOCKED_POLLS = 2
BOUND_ARGS = 2
DEFAULT_BOUND = 30
STATE_KEY = re.compile(r"[A-Za-z0-9._:-]+")


def number(text, default=0):
    try:
        return int(text)
    except ValueError:
        return default


def mtime(path):
    return str(int(path.stat().st_mtime))


class Watch:
    def __init__(self, team, bound):
        self.team, self.bound = team, bound
        self.reports = team.dir / "reports"
        self.events = 0
        self.blocked, self.lastalert, self.turn = {}, {}, {}
        # Reported marker mtimes persist across re-arms, so a marker touched between two watcher runs still emits DONE.
        self.seen_file = team.dir / ".watch-seen"
        self.seen_file.touch()
        self.seen = {}
        for line in self.seen_file.read_text(encoding="utf-8", errors="replace").splitlines():
            path, _, stamp = line.strip().rpartition(" ")
            if path:
                self.seen[path] = stamp.strip()
        # keep one line per marker so the file doesn't grow with every touch
        self.seen_file.write_text("".join(f"{p} {m}\n" for p, m in self.seen.items()), encoding="utf-8")
        self.state_file = team.dir / ".watch-state"
        if bound and self.state_file.is_file():
            self.load_state()

    def load_state(self):
        for line in self.state_file.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split()
            kind, key, value = [*fields, "", "", ""][:3]
            if not STATE_KEY.fullmatch(key) or not (value.isascii() and value.isdigit()):
                continue
            if kind == "blocked":
                self.blocked[key] = int(value)
            elif kind == "alert":
                self.lastalert[key] = int(value)
            elif kind == "turn":
                self.turn[key] = int(value)

    def save_state(self):
        lines = [f"blocked {k} {v}" for k, v in self.blocked.items()]
        lines += [f"alert {k} {v}" for k, v in self.lastalert.items()]
        lines += [f"turn {k} {v}" for k, v in self.turn.items()]
        self.state_file.write_text("".join(line + "\n" for line in lines), encoding="utf-8")

    def emit(self, line):
        print(line, flush=True)
        self.events += 1

    def markers(self):
        for marker in sorted(self.reports.glob("*.done")):
            stamp = mtime(marker)
            if self.seen.get(str(marker)) != stamp:
                self.seen[str(marker)] = stamp
                with open(self.seen_file, "a", encoding="utf-8") as seen:
                    seen.write(f"{marker} {stamp}\n")
                self.emit(f"DONE {marker.name[: -len('.done')]}")

    def open_rows(self):
        """The latest registry row per teammate; a "closed" row ends the watch for that name."""
        last = {}
        for fields in self.team.rows():
            if fields:
                last[fields[0]] = fields
        return [f for f in last.values() if column(f, 3) != "closed"]

    def statuses(self, rows):
        """{teammate: driver path} and {driver path: status lines}, one status call per driver in use."""
        team, chosen, groups = self.team, {}, {}
        for fields in rows:
            try:
                driver = team.select(column(fields, 6) or team.harness)
            except Refusal:
                continue
            chosen[fields[0]] = driver.path
            groups.setdefault(driver.path, driver)
        if not groups:
            # no open teammate: still ask the run's driver
            driver = team.select(team.harness)
            groups[driver.path] = driver
        states = {}
        for path, driver in groups.items():
            rc, out = team.drv(driver, "status", team.dir, capture=True)
            if rc == drv.MISSING:
                # the driver can't report status at all: say so and stop, rather than skip every poll silently
                raise Refusal(f"WATCH the {driver.th} driver has no status operation; the watchdog can't run")
            # a failed or unreadable listing says nothing about that group's teammates; skip their session checks
            if rc == 0:
                states[path] = [line.split() for line in out.splitlines()]
        return chosen, states

    def alert(self, name, event, now, started=0):
        key = f"{name}:{event.split(' ', 1)[0]}"
        # an alert from before the latest tasking belongs to the previous turn
        last = self.lastalert.get(key, 0)
        if last <= started:
            last = 0
        if now - last >= REPEAT:
            self.emit(event)
            self.lastalert[key] = now

    def check(self, fields, chosen, states, now):
        name, session_id, started = fields[0], column(fields, 2), number(column(fields, 3))
        if chosen[name] not in states:
            return
        marker = self.reports / f"{name}.done"
        if self.turn.get(name) != started:
            self.turn[name] = started
            self.blocked[name] = 0
        row = next((r for r in states[chosen[name]] if r and r[0] == session_id), [])
        state = column(row, 3) or "missing"
        if marker.is_file() and int(mtime(marker)) >= started:
            self.blocked[name] = 0
            # a report doesn't bring a gone session back; only BLOCKED, STALL and STALE end with it
            if state in GONE_STATES:
                self.alert(name, f"GONE {name} {session_id} {state}", now)
            return
        self.blocked[name] = self.blocked.get(name, 0) + 1 if state in ("blocked", "done") else 0
        last_activity = column(row, 4)
        quiet = 0
        if last_activity and last_activity != "-":
            quiet = int((now - number(last_activity)) / 60)
        event = ""
        if state in GONE_STATES:
            event = f"GONE {name} {session_id} {state}"
        elif self.blocked[name] >= BLOCKED_POLLS:
            event = f"BLOCKED {name} {session_id}"
        elif state == "working" and quiet >= self.team.number("STALL_MIN"):
            event = f"STALL {name} {session_id} {quiet}"
        if event:
            self.alert(name, event, now, 0 if state in GONE_STATES else started)
        # STALE fires once per 45 minutes since tasking, whatever else fired
        last = self.lastalert.get(f"{name}:STALE", started)
        age = now - started
        if age >= STALE_EVERY and age // STALE_EVERY > (last - started) // STALE_EVERY:
            self.emit(f"STALE {name} {session_id} {age // 60}")
            self.lastalert[f"{name}:STALE"] = now

    def poll(self):
        self.markers()
        now = int(time.time())
        rows = self.open_rows()
        chosen, states = self.statuses(rows)
        for fields in rows:
            if fields[0] in chosen:
                self.check(fields, chosen, states, now)
            elif now - self.lastalert.get(f"{fields[0]}:BADH", 0) >= REPEAT:
                self.emit(f"WATCH {fields[0]} has a bad harness in the registry; skipped")
                self.lastalert[f"{fields[0]}:BADH"] = now


def run(argv):
    bound, stream = 0, False
    while argv[:1] in (["--stream"], ["--until-event"]):
        if argv[0] == "--stream":
            stream, argv = True, argv[1:]
            continue
        if len(argv) < BOUND_ARGS or not (argv[1].isascii() and argv[1].isdigit()) or int(argv[1]) < 1:
            return usage(__doc__)
        bound, argv = int(argv[1]), argv[2:]
    if (stream and bound) or len(argv) != 1 or not os.path.isdir(argv[0]):
        return usage(__doc__)
    if not stream:
        bound = bound or DEFAULT_BOUND
    watch = Watch(Team(argv[0]), bound)
    polls = 0
    while True:
        watch.poll()
        if bound:
            watch.save_state()
            if watch.events:
                return 0
            polls += 1
            if polls >= bound:
                print(f"WATCH timeout {bound}")
                return 0
        sys.stdout.flush()
        time.sleep(POLL)


if __name__ == "__main__":
    main(run)
