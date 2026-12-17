#!/usr/bin/env python3
"""usage: sandbox_level.py <caller-user>"""

import contextlib
import ctypes
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from team_env import utf8_stdio

ARGS = 2
TOKEN_QUERY = 0x0008
TOKEN_IS_APP_CONTAINER = 29
USER_NAME_CHARS = 257
# the Win32 types, spelled as ctypes types so this module imports on every OS
BOOL, DWORD, HANDLE, LPWSTR = ctypes.c_int32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_wchar_p


def classify(app_container, restricted, user, caller):
    """The Windows sandbox level these facts show; None when a fact the answer turns on couldn't be read (None)."""
    if app_container is None:
        return None
    if app_container:
        return "mxc"
    if not user or not caller:
        return None
    if user.casefold() != caller.casefold():
        return "elevated"
    if restricted is None:
        return None
    return "unelevated" if restricted else "none"


def library(name):
    return ctypes.WinDLL(name, use_last_error=True)


def user_name():
    """This process's user, or None when Windows won't say."""
    if os.name != "nt":
        return None
    get = library("advapi32").GetUserNameW
    get.restype, get.argtypes = BOOL, [LPWSTR, ctypes.POINTER(DWORD)]
    size = DWORD(USER_NAME_CHARS)
    name = ctypes.create_unicode_buffer(USER_NAME_CHARS)
    return name.value if get(name, ctypes.byref(size)) else None


def token_facts():
    """(is an AppContainer, is restricted) of this process's token; None for one that couldn't be read."""
    if os.name != "nt":
        return None, None
    advapi32, kernel32 = library("advapi32"), library("kernel32")
    pointer = ctypes.c_void_p
    for lib, name, restype, argtypes in (
        (kernel32, "GetCurrentProcess", HANDLE, []),
        (kernel32, "CloseHandle", BOOL, [HANDLE]),
        (advapi32, "OpenProcessToken", BOOL, [HANDLE, DWORD, ctypes.POINTER(HANDLE)]),
        (advapi32, "GetTokenInformation", BOOL, [HANDLE, ctypes.c_int, pointer, DWORD, ctypes.POINTER(DWORD)]),
        (advapi32, "IsTokenRestricted", BOOL, [HANDLE]),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = restype, argtypes
    token = HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        return None, None
    try:
        value, size = DWORD(), DWORD()
        read = advapi32.GetTokenInformation(
            token, TOKEN_IS_APP_CONTAINER, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
        )
        app_container = bool(value.value) if read else None
        # FALSE means both "not restricted" and "failed", so only the last error tells them apart
        ctypes.set_last_error(0)
        restricted = bool(advapi32.IsTokenRestricted(token))
        if not restricted and ctypes.get_last_error():
            restricted = None
        return app_container, restricted
    finally:
        kernel32.CloseHandle(token)


def main(argv):
    utf8_stdio()
    if len(argv) != ARGS:
        print(__doc__)
        return 5
    level = None
    with contextlib.suppress(OSError, AttributeError):
        app_container, restricted = token_facts()
        level = classify(app_container=app_container, restricted=restricted, user=user_name(), caller=argv[1])
    if level is None:
        print("the Windows sandbox level couldn't be read", file=sys.stderr)
        return 1
    print(level)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
