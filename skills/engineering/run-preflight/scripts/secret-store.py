#!/usr/bin/env python3
"""usage: secret-store.py <service>
Stores a secret, one line of printable ASCII (no tab or carriage return), typed without echo at a terminal or else
read from stdin. An existing item for the service is replaced and keeps its account.
"""

from __future__ import annotations

import getpass
import os
import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().with_name("secret-backend.py")
# `security -i` splits its command line on these.
SPLITS_A_LINE = re.compile(r"[\s\"'\\]")
ACCOUNT = re.compile(rb'^    "acct"<blob>="(.*)"$', re.M)
# `find-generic-password -w` prints anything else as hex.
PRINTABLE = re.compile(rb"[ -~]+")
# A longer line risks being cut short, and -U would store the stump over a good item.
MAX_LINE = 4095


def read_value() -> bytes:
    if sys.stdin.isatty():
        return os.fsencode(getpass.getpass("secret: "))
    data = sys.stdin.buffer.read()
    return data[:-1] if data.endswith(b"\n") else data


def existing_account(service: str) -> str | None:
    """Return the account of the item `security` reads for the service, or the user's name when there's none."""
    found = subprocess.run(["security", "find-generic-password", "-s", service], capture_output=True, check=False)
    if found.returncode:
        return getpass.getuser()
    match = ACCOUNT.search(found.stdout)
    return os.fsdecode(match[1]) if match else None


def read_back_error(service: str, account: str, value: bytes) -> str:
    """Return why the value just stored can't be used, or an empty string."""
    find = ["security", "find-generic-password", "-s", service]
    written = subprocess.run([*find, "-a", account, "-w"], capture_output=True, check=False)
    if written.returncode or written.stdout.rstrip(b"\n") != value:
        return f"{service} does not read back as typed, so don't use it"
    # secret-run.py looks up by service only, which can land on another item.
    served = subprocess.run([*find, "-w"], capture_output=True, check=False)
    if served.returncode or served.stdout.rstrip(b"\n") != value:
        return f"{service} has more than one item; delete the extra ones, then store again"
    return ""


def store(service: str, value: bytes) -> int:
    try:
        account = existing_account(service)
        # Adding under any other account would leave the old item in place for reads to find.
        if not account or SPLITS_A_LINE.search(account):
            print(f"can't reuse the account of the item {service}; delete it, then store again", file=sys.stderr)
            return 1
        line = os.fsencode(f"add-generic-password -U -s {service} -a {account} -X {value.hex()}\n")
        if len(line) > MAX_LINE:
            print("the secret is too long to store; nothing was stored", file=sys.stderr)
            return 5
        # On stdin the value stays off argv, and unlike the -w prompt it isn't cut at 128 characters.
        added = subprocess.run(["security", "-i"], input=line, capture_output=True, check=False)
        if added.returncode:
            print(f"security could not store {service} (exit {added.returncode})", file=sys.stderr)
            return 1
        problem = read_back_error(service, account, value)
    except OSError as error:
        print(f"could not run security: {error.strerror}", file=sys.stderr)
        return 1
    if problem:
        print(problem, file=sys.stderr)
        return 1
    return 0


def main() -> int:
    args = sys.argv[1:]
    if len(args) != 1 or not args[0]:
        print(__doc__, end="", file=sys.stderr)
        return 5
    if SPLITS_A_LINE.search(args[0]):
        print("a service name can't hold whitespace, quotes or backslashes", file=sys.stderr)
        return 5
    if subprocess.run([sys.executable, str(BACKEND)], stdout=subprocess.DEVNULL, check=False).returncode:
        return 4
    value = read_value()
    if not value or b"\n" in value:
        print("the secret must be one line and not empty; nothing was stored", file=sys.stderr)
        return 5
    if not PRINTABLE.fullmatch(value):
        print("the Keychain reads all but printable ASCII back as hex; nothing was stored", file=sys.stderr)
        return 5
    return store(args[0], value)


if __name__ == "__main__":
    sys.exit(main())
