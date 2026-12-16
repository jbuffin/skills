#!/usr/bin/env python3
"""usage: secret-run.py <service> <ENV_VAR> -- <command> [args...]
Runs <command> with a stored secret in <ENV_VAR>. The value is never printed; the command must not echo it either.
"""

import errno
import importlib.util
import os
import signal
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().with_name("secret-backend.py")
MIN_ARGS = 3
WINDOWS_SUFFIXES = (".exe", ".com")


def load_backend():
    spec = importlib.util.spec_from_file_location("secret_backend", BACKEND)
    module = importlib.util.module_from_spec(spec)
    # Keeps __pycache__ out of the installed skill directory.
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def windows_program(name: str, search_path: str) -> str:
    """Return the file to run for `name`, or raise FileNotFoundError."""
    if "/" in name or "\\" in name:
        return name
    # CreateProcess would search the working directory before PATH, and so would shutil.which.
    files = [name] if name.lower().endswith(WINDOWS_SUFFIXES) else [name + suffix for suffix in WINDOWS_SUFFIXES]
    for folder in search_path.split(os.pathsep):
        for file in files:
            path = os.path.join(folder, file)
            # An empty or relative entry means the working directory.
            if os.path.isabs(path) and os.path.isfile(path):
                return path
    raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT))


def main() -> int:
    args = sys.argv[1:]
    if args[2:3] == ["--"]:
        del args[2]
    if len(args) < MIN_ARGS or not args[0] or not args[1] or "=" in args[1]:
        print(__doc__, end="", file=sys.stderr)
        return 5
    service, var, *command = args
    backend = load_backend()
    try:
        value = backend.item_read(backend.choose(), service)
    except backend.SecretError as error:
        print(error.message, file=sys.stderr)
        return error.code
    # fsdecode takes any bytes on POSIX only; on Windows the backend has to hand back text.
    env = backend.child_env(**{var: os.fsdecode(value)})
    try:
        # An exec on Windows ends this process before the command does, which loses the exit code.
        if sys.platform == "win32":
            program = windows_program(command[0], env.get("PATH", ""))
            return subprocess.run([program, *command[1:]], env=env, check=False).returncode
        # Python ignores SIGPIPE and exec would pass that on to the command.
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        os.execvpe(command[0], command, env)
    except OSError as error:
        print(f"{command[0]}: {error.strerror}", file=sys.stderr)
        return 127 if isinstance(error, FileNotFoundError) else 126


if __name__ == "__main__":
    sys.exit(main())
