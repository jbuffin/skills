#!/usr/bin/env python3
"""usage: supervisor.py <job-object-name> <command> [args...]"""

import ctypes
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from team_env import Refusal, main, usage

# os.name, not sys.platform: tests fake sys.platform to check Copilot's Windows tool list on POSIX
WINDOWS = os.name == "nt"
NAME = re.compile(r"agent-teammates-[A-Za-z0-9._-]+")
# the script an npm .cmd shim hands to node, relative to the shim's folder
SHIM_SCRIPT = re.compile(r'"%(?:~dp0|dp0%)\\?([^"%]+\.[cm]?js)"', re.IGNORECASE)
NO_BG = 2
# seconds, each overridden by its SUPERVISOR_ environment variable
START_WAIT = 30
CLOSE_WAIT = 10
POLL = 0.05
# the supervisor's side of stop; '+' is outside NAME, so no Job Object can take an event's name
EVENTS = ("+stop", "+stopped", "+survived")
END_PASSES = 3
PATHEXT = os.pathsep.join([".COM", ".EXE", ".BAT", ".CMD"])

JOB_OBJECT_QUERY = 0x0004
JOB_OBJECT_TERMINATE = 0x0008
KILL_ON_JOB_CLOSE = 0x2000
BASIC_ACCOUNTING = 1
BASIC_PROCESS_ID_LIST = 3
EXTENDED_LIMITS = 9
ALREADY_EXISTS = 183
ACCESS_DENIED = 5
MORE_DATA = 234
SNAP_PROCESSES = 0x0002
INVALID_HANDLE = ctypes.c_void_p(-1).value
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY = 0x1000
PROCESS_SET_QUOTA = 0x0100
SYNCHRONIZE = 0x00100000
CREATE_SUSPENDED = 0x0004
STARTF_USESTDHANDLES = 0x0100
HANDLE_FLAG_INHERIT = 1
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102
INFINITE = 0xFFFFFFFF
FAILED = 0xFFFFFFFF

# fixed-width types, so the layouts are the Windows ones wherever this is imported
BOOL, DWORD, WORD, HANDLE, LPCWSTR = ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint16, ctypes.c_void_p, ctypes.c_wchar_p


class BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", DWORD),
        ("SchedulingClass", DWORD),
    ]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", BasicLimits),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class Accounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", DWORD),
        ("TotalProcesses", DWORD),
        ("ActiveProcesses", DWORD),
        ("TotalTerminatedProcesses", DWORD),
    ]


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("lpReserved", LPCWSTR),
        ("lpDesktop", LPCWSTR),
        ("lpTitle", LPCWSTR),
        ("dwX", DWORD),
        ("dwY", DWORD),
        ("dwXSize", DWORD),
        ("dwYSize", DWORD),
        ("dwXCountChars", DWORD),
        ("dwYCountChars", DWORD),
        ("dwFillAttribute", DWORD),
        ("dwFlags", DWORD),
        ("wShowWindow", WORD),
        ("cbReserved2", WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE),
        ("hStdError", HANDLE),
    ]


class ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("cntUsage", DWORD),
        ("th32ProcessID", DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", DWORD),
        ("cntThreads", DWORD),
        ("th32ParentProcessID", DWORD),
        ("pcPriClassBase", ctypes.c_int32),
        ("dwFlags", DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def process_id_list(size):
    class ProcessIdList(ctypes.Structure):
        _fields_ = [("assigned", DWORD), ("listed", DWORD), ("pids", ctypes.c_size_t * size)]

    return ProcessIdList()


class NoBreakaway(Refusal):
    def __init__(self):
        super().__init__(
            "NO_BG: this shell's sandbox won't let a teammate outlive it; run the launch outside the sandbox,"
            " through the harness's own approval",
            NO_BG,
        )


def kernel32():
    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    for name, restype, argtypes in (
        ("CreateJobObjectW", HANDLE, [pointer, LPCWSTR]),
        ("OpenJobObjectW", HANDLE, [DWORD, BOOL, LPCWSTR]),
        ("SetInformationJobObject", BOOL, [HANDLE, ctypes.c_int, pointer, DWORD]),
        ("QueryInformationJobObject", BOOL, [HANDLE, ctypes.c_int, pointer, DWORD, pointer]),
        ("AssignProcessToJobObject", BOOL, [HANDLE, HANDLE]),
        ("TerminateJobObject", BOOL, [HANDLE, DWORD]),
        (
            "CreateProcessW",
            BOOL,
            [LPCWSTR, pointer, pointer, pointer, BOOL, DWORD, pointer, LPCWSTR, pointer, pointer],
        ),
        ("ResumeThread", DWORD, [HANDLE]),
        ("TerminateProcess", BOOL, [HANDLE, DWORD]),
        ("WaitForSingleObject", DWORD, [HANDLE, DWORD]),
        ("GetExitCodeProcess", BOOL, [HANDLE, pointer]),
        ("GetStdHandle", HANDLE, [DWORD]),
        ("SetHandleInformation", BOOL, [HANDLE, DWORD, DWORD]),
        ("CreateEventW", HANDLE, [pointer, BOOL, BOOL, LPCWSTR]),
        ("OpenEventW", HANDLE, [DWORD, BOOL, LPCWSTR]),
        ("SetEvent", BOOL, [HANDLE]),
        ("CloseHandle", BOOL, [HANDLE]),
        ("IsProcessInJob", BOOL, [HANDLE, HANDLE, pointer]),
        ("OpenProcess", HANDLE, [DWORD, BOOL, DWORD]),
        ("GetProcessTimes", BOOL, [HANDLE, pointer, pointer, pointer, pointer]),
        ("GetSystemTimeAsFileTime", None, [pointer]),
        ("CreateToolhelp32Snapshot", HANDLE, [DWORD, DWORD]),
        ("Process32FirstW", BOOL, [HANDLE, pointer]),
        ("Process32NextW", BOOL, [HANDLE, pointer]),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = restype, argtypes
    return lib


def last_error():
    return ctypes.WinError(ctypes.get_last_error())


def job_name(suffix):
    return f"agent-teammates-{suffix}"


def seconds(key, default):
    value = os.environ.get(key, "")
    return float(value) if re.fullmatch(r"[0-9]+(\.[0-9]+)?", value) else default


def find_program(name, path, pathext):
    """name under path's absolute entries only: Windows' own search tries the current directory first."""
    for entry in path.split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not folder.is_absolute():
            continue
        for extension in pathext.split(os.pathsep):
            found = folder / f"{name}{extension.lower()}"
            try:
                if extension and found.is_file():
                    return str(found)
            except OSError:
                # Windows refuses to look through some junctions; shutil.which passes over them too
                continue
    return None


def inside(path, folder):
    path, folder = (os.path.normcase(os.path.realpath(p)) for p in (path, folder))
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:
        return False


def resolve_shim(shim):
    """An npm .cmd shim as [node, script], so no argument goes through cmd.exe; None when either is missing."""
    folder = Path(shim).parent
    try:
        found = SHIM_SCRIPT.search(Path(shim).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    if not found:
        return None
    script = folder.joinpath(*found.group(1).split("\\"))
    beside = folder / "node.exe"
    node = str(beside) if beside.is_file() else find_program("node", os.environ.get("PATH", ""), ".exe")
    return [node, str(script)] if node and script.is_file() else None


def command(argv, workdir=None):
    """argv as CreateProcessW can run it on Windows, a bare name looked up on PATH; unchanged elsewhere."""
    if not WINDOWS:
        return argv
    bare = not os.path.isabs(argv[0])
    found = argv[0]
    if bare:
        found = find_program(argv[0], os.environ.get("PATH", ""), os.environ.get("PATHEXT") or PATHEXT)
    if not found:
        raise OSError(f"{argv[0]} is not on PATH")
    program = [found]
    if found.lower().endswith((".cmd", ".bat")):
        program = resolve_shim(found)
        if not program:
            raise OSError(f"{found} is a batch file with no node script that can be run in its place")
    # a teammate that can write its workdir could plant a harness there
    if bare and workdir and any(inside(part, workdir) for part in [found, *program]):
        raise OSError(f"{found} runs from inside the working directory {workdir}, so it isn't run")
    return [*program, *argv[1:]]


def active_processes(name):
    """The named Job Object's active process count, or None when no Job Object has that name."""
    if not NAME.fullmatch(name):
        return None
    k32 = kernel32()
    job = k32.OpenJobObjectW(JOB_OBJECT_QUERY, False, name)
    if not job:
        return None
    try:
        info = Accounting()
        ok = k32.QueryInformationJobObject(job, BASIC_ACCOUNTING, ctypes.byref(info), ctypes.sizeof(info), None)
        return info.ActiveProcesses if ok else None
    finally:
        k32.CloseHandle(job)


def wait_closed(name):
    """A finished turn's supervisor holds the name for a moment longer."""
    end = time.time() + seconds("SUPERVISOR_CLOSE_WAIT", CLOSE_WAIT)
    while active_processes(name) is not None and time.time() < end:
        time.sleep(seconds("SUPERVISOR_POLL", POLL))


def spawn(argv, name, cwd, **popen):
    """Starts a supervisor process that runs argv in the named Job Object; returns its Popen once argv runs."""
    # never the caller's pipes: a caller reading them would wait for the whole turn
    popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, **popen}
    if not NAME.fullmatch(name):
        raise OSError(f"bad Job Object name {name!r}")
    wait_closed(name)
    k32 = kernel32()
    ready = new_event(k32, f"{name}+ready")
    try:
        try:
            proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), name, *argv],
                cwd=cwd,
                creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NO_WINDOW,
                **popen,
            )
        except PermissionError as refused:
            if refused.winerror == ACCESS_DENIED:
                raise NoBreakaway from refused
            raise
        end = time.time() + seconds("SUPERVISOR_START_WAIT", START_WAIT)
        while time.time() < end:
            exited = proc.poll() is not None
            # read the event after the exit, so a turn that already ended still counts as started
            if k32.WaitForSingleObject(ready, int(seconds("SUPERVISOR_POLL", POLL) * 1000)) == WAIT_OBJECT_0:
                return proc
            if exited:
                break
        proc.kill()
        proc.wait()
        raise OSError(f"the turn's supervisor didn't start {argv[0]}")
    finally:
        k32.CloseHandle(ready)


def start(argv, name, cwd):
    """Starts a turn with no input or output; returns a JSON-able record for alive() and stop()."""
    return {"name": name, "pid": spawn(argv, name, cwd).pid}


def alive(record):
    return bool(active_processes(record["name"]))


def descendants(table, members):
    """The pids of (pid, parent pid, created) rows whose parent chain reaches members, without the members."""
    created = {pid: at for pid, _, at in table if at is not None}
    found = set(members)
    while True:
        # a child older than its parent belongs to an earlier process that had the parent's pid
        more = {
            pid
            for pid, parent, _ in table
            if pid not in found
            and parent in found
            and pid in created
            and parent in created
            and created[pid] >= created[parent]
        }
        if not more:
            return found - set(members)
        found |= more


def escaped(table, members, adopted):
    """{pid: created} of the descendants of members and adopted that are in neither."""
    # an adopted process that exited has no row left, so its recorded time stands in for one
    rows = [*table, *((pid, None, at) for pid, at in adopted.items())]
    created = {pid: at for pid, _, at in rows}
    return {pid: created[pid] for pid in descendants(rows, members | adopted.keys())}


def job_pids(k32, job):
    size = 64
    while True:
        info = process_id_list(size)
        if k32.QueryInformationJobObject(job, BASIC_PROCESS_ID_LIST, ctypes.byref(info), ctypes.sizeof(info), None):
            return set(info.pids[: info.listed])
        if ctypes.get_last_error() != MORE_DATA:
            return set()
        size = max(info.assigned, size * 2)


def parent_pids(k32):
    """Every process's parent pid."""
    snapshot = k32.CreateToolhelp32Snapshot(SNAP_PROCESSES, 0)
    if snapshot == INVALID_HANDLE:
        return {}
    try:
        entry = ProcessEntry(dwSize=ctypes.sizeof(ProcessEntry))
        found = {}
        more = k32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.th32ProcessID] = entry.th32ParentProcessID
            more = k32.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        k32.CloseHandle(snapshot)


def creation_time(k32, handle):
    times = [ctypes.c_uint64() for _ in range(4)]
    if not k32.GetProcessTimes(handle, *map(ctypes.byref, times)):
        return None
    return times[0].value


def open_descendants(k32, job, adopted, accesses, every_member=False):
    """Handles, (pid, parent, created) rows and members of the job's and adopted's descendants by parent pid."""
    # a process created after this took over the pid of one in the snapshot
    now = ctypes.c_uint64()
    k32.GetSystemTimeAsFileTime(ctypes.byref(now))
    parents = parent_pids(k32)
    listed = job_pids(k32, job)
    pid_only = [(pid, parent, 0) for pid, parent in parents.items()]
    found = escaped(pid_only, listed, dict.fromkeys(adopted, 0)).keys()
    handles, table, members = {}, [], set()
    # with nothing to trace, the members are opened only for a caller that wants to hold them
    if not found and not every_member:
        return handles, table, members
    for pid in (found | (listed - adopted.keys())) & parents.keys():
        attempts = (k32.OpenProcess(access, False, pid) for access in (*accesses, PROCESS_QUERY | SYNCHRONIZE))
        handle = next(filter(None, attempts), None)
        if not handle:
            continue
        # held by the caller, so the pid can't pass to another process
        handles[pid] = handle
        created = creation_time(k32, handle)
        table.append((pid, parents[pid], created if created is not None and created <= now.value else None))
        inside_job = BOOL()
        if k32.IsProcessInJob(handle, job, ctypes.byref(inside_job)) and inside_job.value:
            members.add(pid)
    return handles, table, members


def end_outside(k32, job):
    """Ends the job's descendants that are outside it, as a Store pwsh.exe is; False when one still runs."""
    # nothing was adopted here, so a descendant whose parent already exited can't be traced and is left running
    handles, table, members = open_descendants(k32, job, {}, [PROCESS_TERMINATE | PROCESS_QUERY | SYNCHRONIZE])
    try:
        ended = True
        for pid in descendants(table, members):
            if not k32.TerminateProcess(handles[pid], 1):
                ended = k32.WaitForSingleObject(handles[pid], 0) == WAIT_OBJECT_0 and ended
        return ended
    finally:
        for handle in handles.values():
            k32.CloseHandle(handle)


def adopt(k32, job, adopted, hold_members=False):
    """Adds the newly escaped processes to adopted, {pid: (handle, created)}; True when there were any."""
    # a process whose parent starts it and exits between two calls can't be traced
    ending = PROCESS_TERMINATE | PROCESS_QUERY | SYNCHRONIZE
    times = {pid: created for pid, (_, created) in adopted.items()}
    # a process may refuse the right to be assigned and still grant the right to be ended
    handles, table, members = open_descendants(k32, job, times, [ending | PROCESS_SET_QUOTA, ending], hold_members)
    new = escaped(table, members, times)
    created = {pid: at for pid, _, at in table}
    for pid, handle in handles.items():
        if pid in new:
            # the job owns it if this works; the handle is kept either way, so the pid isn't reused
            k32.AssignProcessToJobObject(job, handle)
            adopted[pid] = handle, new[pid]
        # a held member keeps what it started traceable after it ends
        elif hold_members and pid in members and created[pid] is not None:
            adopted[pid] = handle, created[pid]
        else:
            k32.CloseHandle(handle)
    return bool(new)


def end_adopted(k32, adopted, end):
    """Ends the adopted processes; False when one still runs at the time end."""
    for handle, _ in adopted.values():
        k32.TerminateProcess(handle, 1)
    ended = True
    for handle, _ in adopted.values():
        left = int(max(end - time.time(), 0) * 1000)
        ended = k32.WaitForSingleObject(handle, left) == WAIT_OBJECT_0 and ended
    return ended


def ask_supervisor(k32, name):
    """Asks the supervisor to end the turn: (whether it answered, whether nothing it adopted still runs)."""
    # all opened before the request, because the supervisor exits as soon as it has answered
    events = [k32.OpenEventW(EVENT_MODIFY_STATE | SYNCHRONIZE, False, f"{name}{suffix}") for suffix in EVENTS]
    try:
        if not all(events):
            return False, True
        asked, stopped, survived = events
        k32.SetEvent(asked)
        wait = int(seconds("SUPERVISOR_CLOSE_WAIT", CLOSE_WAIT) * 1000)
        if k32.WaitForSingleObject(stopped, wait) != WAIT_OBJECT_0:
            # what it adopted may still run, and can't be seen from here
            return False, False
        return True, k32.WaitForSingleObject(survived, 0) != WAIT_OBJECT_0
    finally:
        for event in filter(None, events):
            k32.CloseHandle(event)


def stop(record):
    """Ends the turn's processes and waits for its Job Object's name to go; False when any may still run."""
    name = record["name"]
    if not NAME.fullmatch(name):
        return False
    k32 = kernel32()
    job = k32.OpenJobObjectW(JOB_OBJECT_QUERY | JOB_OBJECT_TERMINATE, False, name)
    if not job:
        return False
    try:
        answered, ended = ask_supervisor(k32, name)
        if not answered:
            ended = end_outside(k32, job) and ended
        stopped = bool(k32.TerminateJobObject(job, 1)) and ended
    finally:
        k32.CloseHandle(job)
    wait_closed(name)
    return stopped


def create_job(k32, name):
    ctypes.set_last_error(0)
    job = k32.CreateJobObjectW(None, name)
    if not job:
        raise last_error()
    if ctypes.get_last_error() == ALREADY_EXISTS:
        raise OSError(f"a turn already holds the Job Object {name}")
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise last_error()
    return job


def new_event(k32, name):
    """A new unsignaled manual-reset event; OSError when the name is taken."""
    ctypes.set_last_error(0)
    event = k32.CreateEventW(None, True, False, name)
    if not event:
        raise last_error()
    if ctypes.get_last_error() == ALREADY_EXISTS:
        # this opened the other holder's event, which a long-lived caller would otherwise keep alive
        k32.CloseHandle(event)
        raise OSError(f"the event {name} already exists")
    return event


def std_handles(k32):
    """This process's stdin, stdout and stderr, made inheritable."""
    handles = [k32.GetStdHandle(DWORD(number).value) for number in (-10, -11, -12)]
    for handle in handles:
        k32.SetHandleInformation(handle, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT)
    return handles


def run_in_job(name, argv):
    """Runs argv in a new Job Object to its end: its exit code. This process's exit closes the job."""
    argv = command(argv, os.getcwd())
    k32 = kernel32()
    asked, stopped, survived = (new_event(k32, f"{name}{suffix}") for suffix in EVENTS)
    job = create_job(k32, name)
    startup = StartupInfo(cb=ctypes.sizeof(StartupInfo), dwFlags=STARTF_USESTDHANDLES)
    startup.hStdInput, startup.hStdOutput, startup.hStdError = std_handles(k32)
    info = ProcessInformation()
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
    if not k32.CreateProcessW(
        argv[0],
        line,
        None,
        None,
        True,
        CREATE_SUSPENDED,
        None,
        None,
        ctypes.byref(startup),
        ctypes.byref(info),
    ):
        raise last_error()
    if not k32.AssignProcessToJobObject(job, info.hProcess) or k32.ResumeThread(info.hThread) == FAILED:
        problem = last_error()
        k32.TerminateProcess(info.hProcess, 1)
        raise problem
    k32.CloseHandle(info.hThread)
    ready = k32.OpenEventW(EVENT_MODIFY_STATE, False, f"{name}+ready")
    if ready:
        k32.SetEvent(ready)
        k32.CloseHandle(ready)
    adopted = {}
    tick = int(seconds("SUPERVISOR_POLL", POLL) * 1000)
    asked_to_stop = False
    while not asked_to_stop and k32.WaitForSingleObject(info.hProcess, tick) == WAIT_TIMEOUT:
        adopt(k32, job, adopted)
        asked_to_stop = k32.WaitForSingleObject(asked, 0) == WAIT_OBJECT_0
    # once more with the members held, then end the job so they start nothing else
    adopt(k32, job, adopted, hold_members=True)
    k32.TerminateJobObject(job, 1)
    k32.WaitForSingleObject(info.hProcess, INFINITE)
    # half of stop's wait, so a survivor is reported before stop gives up
    end = time.time() + seconds("SUPERVISOR_CLOSE_WAIT", CLOSE_WAIT) / 2
    for _ in range(END_PASSES):
        ended = end_adopted(k32, adopted, end)
        if not adopt(k32, job, adopted):
            break
    else:
        # still finding processes: end the last ones found, and report that more may run
        end_adopted(k32, adopted, end)
        ended = False
    if not ended:
        k32.SetEvent(survived)
    k32.SetEvent(stopped)
    code = DWORD()
    k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    k32.CloseHandle(info.hProcess)
    return ctypes.c_int32(code.value).value


def run(argv):
    if len(argv) < 2 or not WINDOWS or not NAME.fullmatch(argv[0]):  # noqa: PLR2004
        return usage(__doc__)
    try:
        return run_in_job(argv[0], argv[1:])
    except OSError as problem:
        print(problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    main(run)
