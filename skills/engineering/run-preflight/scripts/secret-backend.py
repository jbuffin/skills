#!/usr/bin/env python3
"""usage: secret-backend.py
Prints the name of the secret backend. AGENT_SECRET_BACKEND overrides the platform's own; exits 4 when there is none.
"""

import os
import sys

BACKENDS = ("keychain",)


def main() -> int:
    if len(sys.argv) > 1:
        print(__doc__, end="", file=sys.stderr)
        return 5
    name = os.environ.get("AGENT_SECRET_BACKEND") or ("keychain" if sys.platform == "darwin" else "")
    if name not in BACKENDS:
        reason = f"unknown backend {name!r} in AGENT_SECRET_BACKEND" if name else f"none for {sys.platform}"
        print(f"no secret backend: {reason}", file=sys.stderr)
        return 4
    print(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
