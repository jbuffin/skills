"""Usage: py -3 secret_sessions.py run <tag>
       py -3 secret_sessions.py clean
"""

import ctypes
import ctypes.wintypes as wt
import json
import os
import pathlib
import platform
import sys

advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
secur32 = ctypes.WinDLL("secur32", use_last_error=True)

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
TOKEN_QUERY = 0x0008
TOKEN_STATISTICS = 10
TARGET_PREFIX = "wayfinder-probe/"
BLOB_DIR = pathlib.Path(os.environ.get("USERPROFILE", "~")).expanduser() / ".secret-probe"
LOGON_TYPES = {
    2: "Interactive",
    3: "Network",
    4: "Batch",
    5: "Service",
    7: "Unlock",
    8: "NetworkCleartext",
    9: "NewCredentials",
    10: "RemoteInteractive",
    11: "CachedInteractive",
}


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wt.DWORD),
        ("Type", wt.DWORD),
        ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR),
        ("LastWritten", wt.FILETIME),
        ("CredentialBlobSize", wt.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wt.DWORD),
        ("AttributeCount", wt.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wt.LPWSTR),
        ("UserName", wt.LPWSTR),
    ]


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]


class TOKEN_STATISTICS_T(ctypes.Structure):
    _fields_ = [
        ("TokenId", LUID),
        ("AuthenticationId", LUID),
        ("ExpirationTime", ctypes.c_longlong),
        ("TokenType", wt.DWORD),
        ("ImpersonationLevel", wt.DWORD),
        ("DynamicCharged", wt.DWORD),
        ("DynamicAvailable", wt.DWORD),
        ("GroupCount", wt.DWORD),
        ("PrivilegeCount", wt.DWORD),
        ("ModifiedId", LUID),
    ]


class LSA_UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wt.USHORT), ("MaximumLength", wt.USHORT), ("Buffer", wt.LPWSTR)]


class SECURITY_LOGON_SESSION_DATA(ctypes.Structure):
    _fields_ = [
        ("Size", wt.ULONG),
        ("LogonId", LUID),
        ("UserName", LSA_UNICODE_STRING),
        ("LogonDomain", LSA_UNICODE_STRING),
        ("AuthenticationPackage", LSA_UNICODE_STRING),
        ("LogonType", wt.ULONG),
        ("Session", wt.ULONG),
    ]


advapi32.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wt.DWORD]
advapi32.CredWriteW.restype = wt.BOOL
advapi32.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
advapi32.CredReadW.restype = wt.BOOL
advapi32.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
advapi32.CredDeleteW.restype = wt.BOOL
advapi32.CredFree.argtypes = [ctypes.c_void_p]
advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
advapi32.OpenProcessToken.restype = wt.BOOL
advapi32.GetTokenInformation.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
advapi32.GetTokenInformation.restype = wt.BOOL
crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(DATA_BLOB), wt.LPCWSTR, ctypes.POINTER(DATA_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(DATA_BLOB),
]
crypt32.CryptProtectData.restype = wt.BOOL
crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(DATA_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(DATA_BLOB),
]
crypt32.CryptUnprotectData.restype = wt.BOOL
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.LocalFree.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
secur32.LsaGetLogonSessionData.argtypes = [
    ctypes.POINTER(LUID), ctypes.POINTER(ctypes.POINTER(SECURITY_LOGON_SESSION_DATA)),
]
secur32.LsaGetLogonSessionData.restype = wt.LONG
secur32.LsaFreeReturnBuffer.argtypes = [ctypes.c_void_p]
advapi32.LsaNtStatusToWinError.argtypes = [wt.LONG]
advapi32.LsaNtStatusToWinError.restype = wt.ULONG


def fail(code=None):
    code = ctypes.get_last_error() if code is None else code
    return {"ok": False, "error": code, "message": ctypes.FormatError(code).strip()}


def session_info():
    info = {
        "SESSIONNAME": os.environ.get("SESSIONNAME"),
        "SSH_CONNECTION": bool(os.environ.get("SSH_CONNECTION")),
        "python": platform.python_version(),
        "windows": platform.version(),
        "machine": platform.machine(),
    }
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        info["logon"] = fail()
        return info
    try:
        stats = TOKEN_STATISTICS_T()
        size = wt.DWORD()
        ok = advapi32.GetTokenInformation(
            token, TOKEN_STATISTICS, ctypes.byref(stats), ctypes.sizeof(stats), ctypes.byref(size)
        )
        if not ok:
            info["logon"] = fail()
            return info
    finally:
        kernel32.CloseHandle(token)
    data = ctypes.POINTER(SECURITY_LOGON_SESSION_DATA)()
    status = secur32.LsaGetLogonSessionData(ctypes.byref(stats.AuthenticationId), ctypes.byref(data))
    if status != 0:
        info["logon"] = fail(advapi32.LsaNtStatusToWinError(status))
        return info
    try:
        d = data.contents
        info["logon"] = {
            "type": LOGON_TYPES.get(d.LogonType, d.LogonType),
            "package": d.AuthenticationPackage.Buffer,
            "user": f"{d.LogonDomain.Buffer}\\{d.UserName.Buffer}",
            "session": d.Session,
        }
    finally:
        secur32.LsaFreeReturnBuffer(data)
    return info


def cred_write(tag, secret):
    blob = secret.encode("utf-16-le")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    cred = CREDENTIALW()
    cred.Type = CRED_TYPE_GENERIC
    cred.TargetName = TARGET_PREFIX + tag
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = buf
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE
    cred.UserName = "probe"
    if not advapi32.CredWriteW(ctypes.byref(cred), 0):
        return fail()
    return {"ok": True}


def cred_read(tag):
    pcred = ctypes.POINTER(CREDENTIALW)()
    if not advapi32.CredReadW(TARGET_PREFIX + tag, CRED_TYPE_GENERIC, 0, ctypes.byref(pcred)):
        return fail()
    try:
        c = pcred.contents
        value = bytes(c.CredentialBlob[: c.CredentialBlobSize]).decode("utf-16-le")
    finally:
        advapi32.CredFree(pcred)
    return {"ok": True, "value": value}


def dpapi_protect(tag, secret):
    data = secret.encode("utf-8")
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    blob_in = DATA_BLOB(len(data), buf)
    blob_out = DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(blob_in), "probe", None, None, None, 0, ctypes.byref(blob_out)):
        return fail()
    try:
        (BLOB_DIR / f"{tag}.bin").write_bytes(bytes(blob_out.pbData[: blob_out.cbData]))
    finally:
        kernel32.LocalFree(blob_out.pbData)
    return {"ok": True}


def dpapi_unprotect(tag):
    path = BLOB_DIR / f"{tag}.bin"
    if not path.exists():
        return {"ok": False, "error": "missing", "message": str(path)}
    data = path.read_bytes()
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    blob_in = DATA_BLOB(len(data), buf)
    blob_out = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        return fail()
    try:
        value = bytes(blob_out.pbData[: blob_out.cbData]).decode("utf-8")
    finally:
        kernel32.LocalFree(blob_out.pbData)
    return {"ok": True, "value": value}


def known_tags():
    return sorted(p.stem for p in BLOB_DIR.glob("*.tag")) if BLOB_DIR.exists() else []


def run(tag):
    secret = f"secret-from-{tag}"
    BLOB_DIR.mkdir(exist_ok=True)
    (BLOB_DIR / f"{tag}.tag").touch()
    report = {
        "tag": tag,
        "session": session_info(),
        "write": {"wincred": cred_write(tag, secret), "dpapi": dpapi_protect(tag, secret)},
        "read": {},
    }
    for other in known_tags():
        report["read"][other] = {"wincred": cred_read(other), "dpapi": dpapi_unprotect(other)}
    print(json.dumps(report, indent=2))


def clean():
    for tag in known_tags():
        advapi32.CredDeleteW(TARGET_PREFIX + tag, CRED_TYPE_GENERIC, 0)
        for suffix in (".bin", ".tag"):
            (BLOB_DIR / f"{tag}{suffix}").unlink(missing_ok=True)
    print("cleaned")


def main(argv):
    args = argv[1:]
    if args[:1] == ["run"] and args[1:2] and not args[2:]:
        run(args[1])
    elif args == ["clean"]:
        clean()
    else:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
