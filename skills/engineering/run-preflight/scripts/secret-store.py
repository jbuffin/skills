#!/usr/bin/env python3
"""usage: secret-store.py <service>
Stores a secret, typed without echo at a terminal or else read from stdin. An existing item is replaced.
"""

import getpass
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().with_name("secret-backend.py")


def read_value() -> bytes:
    if sys.stdin.isatty():
        return os.fsencode(getpass.getpass("secret: "))
    data = sys.stdin.buffer.read()
    return data[:-1] if data.endswith(b"\n") else data


def store(service: str, value: bytes) -> int:
    try:
        added = subprocess.run(
            ["security", "add-generic-password", "-U", "-s", service, "-a", getpass.getuser(), "-w"],
            input=value + b"\n" + value + b"\n",  # security asks for the value twice
            capture_output=True,
            # Without a controlling terminal security reads stdin; with one it prompts on /dev/tty instead.
            start_new_session=True,
            check=False,
        )
        if added.returncode:
            print(f"security could not store {service} (exit {added.returncode})", file=sys.stderr)
            return 1
        read = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"], capture_output=True, check=False
        )
    except OSError as error:
        print(f"could not run security: {error.strerror}", file=sys.stderr)
        return 1
    if read.returncode or read.stdout.rstrip(b"\n") != value:
        print(f"{service} does not read back as typed, so don't use it", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    args = sys.argv[1:]
    if len(args) != 1 or not args[0]:
        print(__doc__, end="", file=sys.stderr)
        return 5
    if subprocess.run([sys.executable, str(BACKEND)], stdout=subprocess.DEVNULL, check=False).returncode:
        return 4
    value = read_value()
    if not value or b"\n" in value:
        print("the secret must be one line and not empty; nothing was stored", file=sys.stderr)
        return 5
    return store(args[0], value)


if __name__ == "__main__":
    sys.exit(main())
