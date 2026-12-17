"""Run a driver operation: <driver>/<op>.py with this interpreter."""

import os
import subprocess
import sys
from pathlib import Path

# No operation uses 9 as its own exit code, so it always means the operation is missing.
MISSING = 9


def command(driver, op):
    """The argv that runs operation `op` of `driver`, or None when it has no such operation."""
    script = Path(driver) / f"{op}.py"
    return [sys.executable, str(script)] if script.is_file() else None


def run(driver, harness, op, args, capture=False):
    """Run `op` with TEAMMATE_HARNESS=harness; returns (exit code, stdout or None). A missing op returns 9."""
    argv = command(driver, op)
    if argv is None:
        print(f"harness {harness} has no {op} operation ({driver})", file=sys.stderr, flush=True)
        return MISSING, ("" if capture else None)
    child = dict(os.environ, TEAMMATE_HARNESS=harness)
    sys.stdout.flush()
    done = subprocess.run(
        [*argv, *map(str, args)],
        env=child,
        stdout=subprocess.PIPE if capture else None,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return done.returncode, done.stdout
