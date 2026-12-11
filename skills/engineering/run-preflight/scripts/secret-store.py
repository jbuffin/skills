#!/usr/bin/env python3
"""usage: secret-store.py <service>
Stores a secret, one line of printable ASCII (no tab or carriage return), typed without echo at a terminal or else
read from stdin. An existing item for the service is replaced and keeps its account.
"""

from __future__ import annotations

import getpass
import importlib.util
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().with_name("secret-backend.py")
# `find-generic-password -w` prints anything else as hex.
PRINTABLE = re.compile(rb"[ -~]+")


def load_backend():
    spec = importlib.util.spec_from_file_location("secret_backend", BACKEND)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def read_value() -> bytes:
    if sys.stdin.isatty():
        return os.fsencode(getpass.getpass("secret: "))
    data = sys.stdin.buffer.read()
    return data[:-1] if data.endswith(b"\n") else data


def store_from_input(backend, service: str) -> None:
    if backend.SPLITS_A_LINE.search(service):
        raise backend.SecretError(5, "a service name can't hold whitespace, quotes or backslashes")
    name = backend.choose()
    value = read_value()
    if not value or b"\n" in value:
        raise backend.SecretError(5, "the secret must be one line and not empty; nothing was stored")
    if not PRINTABLE.fullmatch(value):
        raise backend.SecretError(5, "only printable ASCII can be stored; nothing was stored")
    backend.store(name, service, value)


def main() -> int:
    args = sys.argv[1:]
    if len(args) != 1 or not args[0]:
        print(__doc__, end="", file=sys.stderr)
        return 5
    backend = load_backend()
    try:
        store_from_input(backend, args[0])
    except backend.SecretError as error:
        print(error.message, file=sys.stderr)
        return error.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
