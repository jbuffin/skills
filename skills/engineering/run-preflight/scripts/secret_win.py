#!/usr/bin/env python3
"""usage: secret_win.py probe
secret_win.py read|store|present wincred|dpapi <service>
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import sys
import types
from ctypes import wintypes
from pathlib import Path

BACKENDS = ("wincred", "dpapi")
ITEM_COMMANDS = ("read", "store", "present")
SENTINEL = "agent-team/detect-probe"
# A test registers a fake adapter under this name.
ADAPTER_MODULE = "secret_win_adapter"
CRED_TYPE_GENERIC = 1
# Local machine, so a run's secrets don't roam with a domain profile.
CRED_PERSIST_LOCAL_MACHINE = 2
# No one is there to answer a DPAPI prompt in an unattended run.
CRYPTPROTECT_UI_FORBIDDEN = 1
ERROR_NO_SUCH_LOGON_SESSION = 1312
ERROR_NOT_FOUND = 1168
# CRED_MAX_CREDENTIAL_BLOB_SIZE
MAX_WINCRED_BYTES = 2560
ARGS = 3
# What secret-store.py stores; anything else can't be passed on, and a decoding error would show part of it.
PRINTABLE = re.compile(rb"[ -~]+")
# A colon names a drive or a data stream, and Windows drops a trailing dot.
UNSAFE_FILE_NAME = re.compile(r'[:<>|?*"]|\.\Z|(?:\A|/)\.+(?:/|\Z)')


class WinSecretError(Exception):
    """A failure to report as `message` and exit with `code`."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def ctypes_adapter() -> types.SimpleNamespace:
    """Return the Win32 calls; each gives a GetLastError code, 0 on success."""

    class Credential(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    class DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    credential_pointer = ctypes.POINTER(Credential)
    blob_pointer = ctypes.POINTER(DataBlob)

    advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(credential_pointer),
    ]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredWriteW.argtypes = [credential_pointer, wintypes.DWORD]
    advapi32.CredWriteW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None
    # The description, entropy, reserved and prompt arguments are always null here.
    crypt32.CryptProtectData.argtypes = [
        blob_pointer,
        wintypes.LPCWSTR,
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        blob_pointer,
        ctypes.c_void_p,
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    def byte_pointer(data: bytes):
        # The cast pointer keeps the copied array alive.
        return ctypes.cast((ctypes.c_ubyte * len(data)).from_buffer_copy(data), ctypes.POINTER(ctypes.c_ubyte))

    def copied(pointer, size: int) -> bytes:
        return ctypes.string_at(pointer, size) if size else b""

    def cred_read(target: str, cred_type: int) -> tuple[int, bytes]:
        found = credential_pointer()
        if not advapi32.CredReadW(target, cred_type, 0, ctypes.byref(found)):
            return ctypes.get_last_error(), b""
        try:
            return 0, copied(found.contents.CredentialBlob, found.contents.CredentialBlobSize)
        finally:
            advapi32.CredFree(found)

    def cred_write(target: str, cred_type: int, persist: int, blob: bytes) -> int:
        credential = Credential(
            Type=cred_type,
            TargetName=target,
            CredentialBlobSize=len(blob),
            CredentialBlob=byte_pointer(blob),
            Persist=persist,
        )
        return 0 if advapi32.CredWriteW(ctypes.byref(credential), 0) else ctypes.get_last_error()

    def crypt(function, data: bytes) -> tuple[int, bytes]:
        given = DataBlob(len(data), byte_pointer(data))
        result = DataBlob()
        flags = CRYPTPROTECT_UI_FORBIDDEN
        if not function(ctypes.byref(given), None, None, None, None, flags, ctypes.byref(result)):
            return ctypes.get_last_error(), b""
        try:
            return 0, copied(result.pbData, result.cbData)
        finally:
            kernel32.LocalFree(result.pbData)

    return types.SimpleNamespace(
        cred_read=cred_read,
        cred_write=cred_write,
        protect=lambda data: crypt(crypt32.CryptProtectData, data),
        unprotect=lambda blob: crypt(crypt32.CryptUnprotectData, blob),
    )


def adapter(backend: str):
    fake = sys.modules.get(ADAPTER_MODULE)
    if fake:
        return fake
    if sys.platform != "win32":
        raise WinSecretError(1, f"the {backend} secret backend needs Windows")
    return ctypes_adapter()


def probe() -> str:
    """Return the secret backend this logon session can use."""
    error, _ = adapter("wincred").cred_read(SENTINEL, CRED_TYPE_GENERIC)
    if error in (0, ERROR_NOT_FOUND):
        return "wincred"
    if error == ERROR_NO_SUCH_LOGON_SESSION:
        return "dpapi"
    raise WinSecretError(
        4,
        f"no secret backend: the Credential Manager probe failed with Windows error {error}; "
        "name one with AGENT_SECRET_BACKEND",
    )


def missing(backend: str, service: str) -> WinSecretError:
    return WinSecretError(3, f"no item for service {service} in the {backend} secret backend")


def wincred_error(service: str, error: int) -> WinSecretError:
    if error == ERROR_NO_SUCH_LOGON_SESSION:
        return WinSecretError(
            1,
            f"this session can't reach Credential Manager (Windows error {error}); "
            f"store {service} again with AGENT_SECRET_BACKEND=dpapi",
        )
    return WinSecretError(1, f"wincred secret backend failed (Windows error {error})")


def wincred_read(service: str) -> bytes:
    error, value = adapter("wincred").cred_read(service, CRED_TYPE_GENERIC)
    if error == ERROR_NOT_FOUND:
        raise missing("wincred", service)
    if error:
        raise wincred_error(service, error)
    if not PRINTABLE.fullmatch(value):
        raise WinSecretError(1, f"the value of {service} is not printable ASCII; store it again with secret-store.py")
    return value


def wincred_store(service: str, value: bytes) -> None:
    win32 = adapter("wincred")
    if len(value) > MAX_WINCRED_BYTES:
        raise WinSecretError(
            5,
            f"the secret is over {MAX_WINCRED_BYTES} bytes, too long for wincred; nothing was stored. "
            "Use AGENT_SECRET_BACKEND=dpapi",
        )
    error = win32.cred_write(service, CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE, value)
    if error:
        raise wincred_error(service, error)


def dpapi_path(service: str) -> Path:
    if UNSAFE_FILE_NAME.search(service):
        rule = 'no : < > | ? * ", final dot or dot-only part'
        raise WinSecretError(5, f"the dpapi secret backend can't use {service} as a file name: {rule}")
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise WinSecretError(1, "the dpapi secret backend needs LOCALAPPDATA, which is not set")
    return Path(base) / "agent-team" / "creds" / service.replace("/", "_")


def dpapi_item(service: str) -> Path:
    path = dpapi_path(service)
    if not path.is_file():
        raise missing("dpapi", service)
    return path


def dpapi_read(service: str) -> bytes:
    win32 = adapter("dpapi")
    path = dpapi_item(service)
    try:
        blob = path.read_bytes()
    except OSError as error:
        raise WinSecretError(1, f"could not read {path}: {error.strerror}") from None
    error, value = win32.unprotect(blob)
    if error:
        raise WinSecretError(1, f"dpapi secret backend could not decrypt {service} (Windows error {error})")
    return value


def dpapi_store(service: str, value: bytes) -> None:
    win32 = adapter("dpapi")
    path = dpapi_path(service)
    error, blob = win32.protect(value)
    if error:
        raise WinSecretError(1, f"dpapi secret backend could not encrypt {service} (Windows error {error})")
    # Writing beside the old file and renaming keeps the old item until the new one is whole.
    staged = path.with_name(f".{path.name}.{os.getpid()}.new")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(blob)
        staged.replace(path)
    except OSError as failure:
        raise WinSecretError(1, f"could not store {service} under {path.parent}: {failure.strerror}") from None
    finally:
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)


def read(backend: str, service: str) -> bytes:
    return wincred_read(service) if backend == "wincred" else dpapi_read(service)


def store(backend: str, service: str, value: bytes) -> None:
    write = wincred_store if backend == "wincred" else dpapi_store
    write(service, value)


def present(backend: str, service: str) -> None:
    if backend == "wincred":
        wincred_read(service)
    else:
        adapter(backend)
        dpapi_item(service)


def main() -> int:
    args = sys.argv[1:]
    item = len(args) == ARGS and args[0] in ITEM_COMMANDS and args[1] in BACKENDS and bool(args[2])
    if args != ["probe"] and not item:
        print(__doc__, end="", file=sys.stderr)
        return 5
    try:
        if not item:
            print(probe())
        elif args[0] == "read":
            sys.stdout.buffer.write(read(args[1], args[2]))
        elif args[0] == "store":
            store(args[1], args[2], sys.stdin.buffer.read())
        else:
            present(args[1], args[2])
    except WinSecretError as error:
        print(error.message, file=sys.stderr)
        return error.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
