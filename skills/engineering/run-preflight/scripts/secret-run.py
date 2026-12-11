#!/usr/bin/env python3
"""usage: secret-run.py <service> <ENV_VAR> -- <command> [args...]
Runs <command> with a stored secret in <ENV_VAR>. The value is never printed; the command must not echo it either.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().with_name("secret-backend.py")
MIN_ARGS = 3  # service, variable, command


def main() -> int:
    args = sys.argv[1:]
    if args[2:3] == ["--"]:
        del args[2]
    if len(args) < MIN_ARGS or not args[0] or not args[1] or "=" in args[1]:
        print(__doc__, end="", file=sys.stderr)
        return 5
    service, var, *command = args
    if subprocess.run([sys.executable, str(BACKEND)], stdout=subprocess.DEVNULL, check=False).returncode:
        return 4
    try:
        read = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        read = None
    if read is None or read.returncode:
        print(f"no Keychain item for service {service}", file=sys.stderr)
        return 3
    if os.name != "posix":
        print("secret-run.py can't run a command on this platform", file=sys.stderr)
        return 1
    # Python ignores SIGPIPE and exec would pass that on to the command.
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    # fsdecode round-trips any bytes, so a value that isn't text can't end up in a decoding error.
    env = {**os.environ, var: os.fsdecode(read.stdout.rstrip(b"\n"))}
    try:
        os.execvpe(command[0], command, env)
    except OSError as error:
        print(f"{command[0]}: {error.strerror}", file=sys.stderr)
        return 127 if isinstance(error, FileNotFoundError) else 126


if __name__ == "__main__":
    sys.exit(main())
