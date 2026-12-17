"""Finding CLIs, opening and replacing files, in the ways Windows needs."""

import errno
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
    """The CLI's absolute path, so that a `.cmd` shim starts on Windows, or None."""
    # an empty or relative entry means the current folder, where a checkout can plant a program
    folders = [f for f in os.environ.get("PATH", os.defpath).split(os.pathsep) if os.path.isabs(f)]
    if sys.platform != "win32":
        return shutil.which(name, path=os.pathsep.join(folders))
    # not shutil.which: on Windows it searches the current folder first
    for folder in folders:
        for suffix in os.environ.get("PATHEXT", "").lower().split(";"):
            path = os.path.join(folder, name + suffix)
            if os.path.isfile(path):
                return path
    return None


def exe(name):
    """`which`, or FileNotFoundError: given a bare name, Windows runs a program from the current folder."""
    path = which(name)
    if path is None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), name)
    return path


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
