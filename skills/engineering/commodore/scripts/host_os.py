"""Finding CLIs, opening and replacing files, in the ways Windows needs."""

import os
import shutil
import sys
import time

# Windows has neither of the first two; without O_BINARY it translates line ends on an os.open descriptor
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
NONBLOCK = getattr(os, "O_NONBLOCK", 0)
BINARY = getattr(os, "O_BINARY", 0)
REPLACE_TRIES = 20
REPLACE_WAIT = 0.05


def which(name):
    """The CLI's path, so that a `.cmd` shim starts on Windows, or None."""
    if sys.platform != "win32":
        return shutil.which(name)
    # not shutil.which: it searches the current folder first, where a checkout can plant a `.cmd`
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        for suffix in os.environ.get("PATHEXT", "").lower().split(";"):
            path = os.path.join(folder, name + suffix)
            # an empty or relative entry means the current folder
            if os.path.isabs(path) and os.path.isfile(path):
                return path
    return None


def utf8_stdio():
    """Windows gives a pipe the ANSI code page, which cannot encode a member file's text."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and not stream.closed:
            stream.reconfigure(encoding="utf-8", errors=stream.errors)


def replace(source, target):
    """os.replace, retried on Windows, where it fails while another process has `target` open."""
    for attempt in range(1, REPLACE_TRIES + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == REPLACE_TRIES:
                raise
            time.sleep(REPLACE_WAIT)
