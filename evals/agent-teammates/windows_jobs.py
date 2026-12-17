"""Job Object and process probes for the Windows tests; run as a script, it runs argv inside a no-breakaway job."""

import ctypes
import subprocess
import sys
from ctypes import wintypes

JOB_OBJECT_QUERY = 0x0004
BASIC_ACCOUNTING = 1
SYNCHRONIZE = 0x00100000
PROCESS_TERMINATE = 0x0001
PROCESS_SUSPEND_RESUME = 0x0800
WAIT_OBJECT_0 = 0


class BasicAccounting(ctypes.Structure):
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


def kernel32():
    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, boolean = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    for name, restype, argtypes in (
        ("CreateJobObjectW", handle, [ctypes.c_void_p, wintypes.LPCWSTR]),
        ("OpenJobObjectW", handle, [dword, boolean, wintypes.LPCWSTR]),
        ("AssignProcessToJobObject", boolean, [handle, handle]),
        ("QueryInformationJobObject", boolean, [handle, ctypes.c_int, ctypes.c_void_p, dword, ctypes.c_void_p]),
        ("GetCurrentProcess", handle, []),
        ("OpenProcess", handle, [dword, boolean, dword]),
        ("TerminateProcess", boolean, [handle, wintypes.UINT]),
        ("WaitForSingleObject", dword, [handle, dword]),
        ("CloseHandle", boolean, [handle]),
        ("CreateEventW", handle, [ctypes.c_void_p, boolean, boolean, wintypes.LPCWSTR]),
        ("OpenEventW", handle, [dword, boolean, wintypes.LPCWSTR]),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = restype, argtypes
    return lib


def active_processes(name):
    """The named Job Object's active process count, or None when no Job Object has that name."""
    k32 = kernel32()
    job = k32.OpenJobObjectW(JOB_OBJECT_QUERY, False, name)
    if not job:
        return None
    try:
        info = BasicAccounting()
        if not k32.QueryInformationJobObject(job, BASIC_ACCOUNTING, ctypes.byref(info), ctypes.sizeof(info), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return info.ActiveProcesses
    finally:
        k32.CloseHandle(job)


def create_event(name):
    """A new unsignaled manual-reset event; returns its handle, for close_handle."""
    event = kernel32().CreateEventW(None, True, False, name)
    if not event:
        raise ctypes.WinError(ctypes.get_last_error())
    return event


def close_handle(handle):
    kernel32().CloseHandle(handle)


def event_is_set(name):
    """Whether the named event is signaled, or None when no event has that name."""
    k32 = kernel32()
    event = k32.OpenEventW(SYNCHRONIZE, False, name)
    if not event:
        return None
    try:
        return k32.WaitForSingleObject(event, 0) == WAIT_OBJECT_0
    finally:
        k32.CloseHandle(event)


def set_suspended(pid, suspended):
    """Freezes or thaws every thread of a process."""
    k32 = kernel32()
    process = k32.OpenProcess(PROCESS_SUSPEND_RESUME, False, pid)
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ntdll = ctypes.WinDLL("ntdll")
        call = ntdll.NtSuspendProcess if suspended else ntdll.NtResumeProcess
        call.restype, call.argtypes = ctypes.c_long, [wintypes.HANDLE]
        status = call(process)
        if status < 0:
            raise OSError(f"could not change the suspension of {pid}: {status:#x}")
    finally:
        k32.CloseHandle(process)


class Process:
    """A handle on a running process, so a reused pid can't stand in for it."""

    def __init__(self, pid):
        self.k32 = kernel32()
        self.handle = self.k32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def exited(self):
        return self.k32.WaitForSingleObject(self.handle, 0) == WAIT_OBJECT_0

    def kill(self):
        self.k32.TerminateProcess(self.handle, 1)

    def close(self):
        self.kill()
        self.k32.CloseHandle(self.handle)


def main(argv):
    k32 = kernel32()
    # no limit flags, so breakaway is refused; children inherit the membership
    job = k32.CreateJobObjectW(None, None)
    if not job or not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())
    return subprocess.call(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
