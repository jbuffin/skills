#!/usr/bin/env python3
"""Probe teammate process control on Windows.

usage: teammates.py info
       teammates.py launch <tag>
       teammates.py check <tag>
       teammates.py supervise <tag> -- <command>...
       teammates.py kill <tag>
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

HB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hb")
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)

CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000
CREATE_SUSPENDED = 0x00000004
LIMIT_FLAGS = {
    0x8: "ACTIVE_PROCESS",
    0x400: "DIE_ON_UNHANDLED_EXCEPTION",
    0x800: "BREAKAWAY_OK",
    0x1000: "SILENT_BREAKAWAY_OK",
    0x2000: "KILL_ON_JOB_CLOSE",
}


class BASIC_LIMIT(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]


class EXT_LIMIT(ctypes.Structure):
    _fields_ = [
        ("Basic", BASIC_LIMIT),
        ("Io", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class BASIC_ACCOUNTING(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


def err(code=None):
    code = ctypes.get_last_error() if code is None else code
    return {"code": code, "message": ctypes.FormatError(code).strip()}


def job_info(handle=None):
    in_job = wintypes.BOOL()
    k32.IsProcessInJob(wintypes.HANDLE(-1), handle, ctypes.byref(in_job))
    out = {"in_job": bool(in_job.value)}
    if not in_job.value and handle is None:
        return out
    ext = EXT_LIMIT()
    if k32.QueryInformationJobObject(handle, 9, ctypes.byref(ext), ctypes.sizeof(ext), None):
        flags = ext.Basic.LimitFlags
        out["limit_flags"] = hex(flags)
        out["limits"] = [n for b, n in LIMIT_FLAGS.items() if flags & b]
    else:
        out["limit_error"] = err()
    acct = BASIC_ACCOUNTING()
    if k32.QueryInformationJobObject(handle, 1, ctypes.byref(acct), ctypes.sizeof(acct), None):
        out["active_processes"] = acct.ActiveProcesses
    return out


def token_info():
    tok = wintypes.HANDLE()
    adv.OpenProcessToken(wintypes.HANDLE(-1), 0x0008, ctypes.byref(tok))
    out = {}
    buf = ctypes.create_string_buffer(256)
    n = wintypes.DWORD()
    if adv.GetTokenInformation(tok, 25, buf, 256, ctypes.byref(n)):
        sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        cnt = adv.GetSidSubAuthorityCount
        cnt.restype = ctypes.POINTER(ctypes.c_ubyte)
        sub = adv.GetSidSubAuthority
        sub.restype = ctypes.POINTER(wintypes.DWORD)
        rid = sub(ctypes.c_void_p(sid), cnt(ctypes.c_void_p(sid))[0] - 1)[0]
        out["integrity_rid"] = hex(rid)
    app = wintypes.DWORD()
    if adv.GetTokenInformation(tok, 29, ctypes.byref(app), 4, ctypes.byref(n)):
        out["app_container"] = bool(app.value)
    out["restricted"] = bool(adv.IsTokenRestricted(tok))
    name = ctypes.create_unicode_buffer(256)
    size = wintypes.DWORD(256)
    adv.GetUserNameW(name, ctypes.byref(size))
    out["user"] = name.value
    return out


def env_info():
    keep = ("CODEX", "COPILOT", "SANDBOX", "CLAUDE", "MXC", "GH_", "GITHUB")
    out = {}
    for k, v in sorted(os.environ.items()):
        if any(s in k.upper() for s in keep):
            secret = any(s in k.upper() for s in ("TOKEN", "KEY", "SECRET", "PASSWORD"))
            out[k] = "<redacted>" if secret else v
    return out


def info():
    return {"pid": os.getpid(), "ppid": os.getppid(), "job": job_info(),
            "token": token_info(), "env": env_info()}


def beat_path(tag):
    return os.path.join(HB, tag + ".json")


def sleeper(tag):
    start = time.time()
    me = info()
    while time.time() - start < 180:
        try:
            with open(beat_path(tag) + ".tmp", "w") as f:
                json.dump({"started": start, "beat": time.time(), "info": me}, f)
            os.replace(beat_path(tag) + ".tmp", beat_path(tag))
        except OSError:
            pass
        time.sleep(1)


def spawn(tag, flags):
    try:
        errf = open(beat_path(tag) + ".err", "w")
    except OSError:
        errf = subprocess.DEVNULL
    try:
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "sleeper", tag],
                             creationflags=flags, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=errf)
        return {"started": True, "pid": p.pid}
    except OSError as e:
        return {"started": False, "error": err(getattr(e, "winerror", 0) or 0), "repr": repr(e)}


def launch(tag):
    os.makedirs(HB, exist_ok=True)
    for suffix in ("breakaway", "plain"):
        p = beat_path(tag + "-" + suffix)
        try:
            os.remove(p)
        except OSError:
            pass
    print(json.dumps({
        "launcher": info(),
        "breakaway": spawn(tag + "-breakaway", CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW),
        "plain": spawn(tag + "-plain", CREATE_NO_WINDOW),
    }, indent=1))


def check(tag):
    out = {}
    for suffix in ("breakaway", "plain"):
        p = beat_path(tag + "-" + suffix)
        if not os.path.exists(p):
            out[suffix] = "never started"
            continue
        with open(p) as f:
            hb = json.load(f)
        age = time.time() - hb["beat"]
        out[suffix] = {"alive": age < 3, "beat_age_s": round(age, 1),
                       "ran_s": round(hb["beat"] - hb["started"], 1), "job": hb["info"]["job"]}
    print(json.dumps(out, indent=1))


def supervise(tag, cmd):
    """Run cmd in a named kill-on-close job, as the planned supervisor does, and wait."""
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    job = k32.CreateJobObjectW(None, "agent-teammates-probe-" + tag)
    ext = EXT_LIMIT()
    ext.Basic.LimitFlags = 0x2000
    k32.SetInformationJobObject(job, 9, ctypes.byref(ext), ctypes.sizeof(ext))
    p = subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW)
    if not k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(p._handle))):
        print(json.dumps({"assign_error": err()}), file=sys.stderr)
    sys.exit(p.wait())


def kill(tag):
    k32.OpenJobObjectW.restype = wintypes.HANDLE
    job = k32.OpenJobObjectW(0x0008 | 0x0004, False, "agent-teammates-probe-" + tag)
    if not job:
        print(json.dumps({"open_error": err()}))
        return
    acct = BASIC_ACCOUNTING()
    k32.QueryInformationJobObject(job, 1, ctypes.byref(acct), ctypes.sizeof(acct), None)
    ok = k32.TerminateJobObject(job, 1)
    print(json.dumps({"active_before": acct.ActiveProcesses, "terminated": bool(ok)}))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "info":
        print(json.dumps(info(), indent=1))
    elif cmd == "launch":
        launch(rest[0])
    elif cmd == "sleeper":
        sleeper(rest[0])
    elif cmd == "check":
        check(rest[0])
    elif cmd == "supervise":
        supervise(rest[0], rest[2:])
    elif cmd == "kill":
        kill(rest[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
