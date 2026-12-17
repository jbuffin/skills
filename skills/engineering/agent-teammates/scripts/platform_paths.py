"""Finding CLIs, and comparing paths that may be in Windows form, on any platform."""

import os
import re
import shutil
import sys

# a drive letter or a UNC prefix
WINDOWS_PATH = re.compile(r"[A-Za-z]:[\\/]|\\\\|//")


def exe(name):
    """`name` as Windows needs it to start a `.cmd` shim; unresolved, so a missing CLI still raises OSError."""
    if sys.platform != "win32":
        return shutil.which(name) or name
    # not shutil.which: it searches the current folder first, where a checkout can plant a `.cmd`
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        for suffix in os.environ.get("PATHEXT", "").lower().split(";"):
            path = os.path.join(folder, name + suffix)
            # an empty or relative entry means the current folder
            if os.path.isabs(path) and os.path.isfile(path):
                return path
    return name


def is_windows_path(path):
    return bool(WINDOWS_PATH.match(path))


def slashed(path):
    """A Windows-form path with forward slashes and a lowercase drive letter."""
    path = path.replace("\\", "/")
    # the long-path prefix, which is not a share unless UNC follows it
    if path.startswith("//?/") and not path[4:].upper().startswith("UNC/"):
        path = path[4:]
    return path[0].lower() + path[1:] if path[1:2] == ":" else path


def real(path):
    """realpath, except for a Windows-form path on POSIX, which it would take as relative to the current folder."""
    if is_windows_path(path) and sys.platform != "win32":
        return path
    try:
        return os.path.realpath(path)
    except OSError:
        # ntpath.realpath on Python 3.9 raises for a share it cannot reach
        return os.path.abspath(path)


def covers(folder, path):
    """Is `path` the folder `folder` or inside it?"""
    folder, path = (slashed(p).rstrip("/") if is_windows_path(p) else p for p in (folder, path))
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def edit_deny_root(workdir):
    """`workdir` as the root of a Claude Code `Edit(...)` rule, or None for a UNC path, which has no such form."""
    if not is_windows_path(workdir):
        return f"/{workdir}"
    path = slashed(workdir)
    if path.startswith("//"):
        return None
    return f"//{path[0]}{path[2:]}".rstrip("/")
