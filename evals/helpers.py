"""Helpers the script tests share across `evals/`; import them from the repo root."""

import subprocess
import sys
import unittest


def run_script(script, *args, check=False, **kwargs):
    """Run a Python script under this interpreter, since Windows ignores shebang lines."""
    return subprocess.run([sys.executable, str(script), *args], check=check, **kwargs)


def write_fake(bin_dir, name, source):
    """Put a fake CLI called `name` in `bin_dir`; `source` is the Python it runs."""
    # A subdirectory, so a PATH lookup for `name` sees only the two launchers.
    body = bin_dir / "fake-src" / f"{name}.py"
    body.parent.mkdir(exist_ok=True)
    body.write_text(source, encoding="utf-8")
    launcher = bin_dir / name
    launcher.write_bytes(f'#!/bin/sh\nexec "{sys.executable}" "{body}" "$@"\n'.encode())
    launcher.chmod(0o755)
    # Without the @, cmd echoes the command line into the fake's stdout.
    (bin_dir / f"{name}.cmd").write_bytes(f'@"{sys.executable}" "{body}" %*\r\n'.encode())


def skip_on_windows(reason):
    """Skip the calling test, or the whole module at import time, when the tests run on Windows."""
    if sys.platform == "win32":
        raise unittest.SkipTest(reason)
