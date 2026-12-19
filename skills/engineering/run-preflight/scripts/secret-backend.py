#!/usr/bin/env python3
"""usage: secret-backend.py
       secret-backend.py present <service>
Prints the name of the secret backend; exits 4 when there is none. AGENT_SECRET_BACKEND, then
AGENT_TEAM_SECRET_BACKEND, overrides detection. `present` exits 0 when the service has an item, 3 when it has none
and 1 when the secret backend failed.
"""

from __future__ import annotations

import contextlib
import errno
import getpass
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BACKENDS = ("keychain", "secret-service", "keyctl", "systemd-creds", "op", "pass", "bw", "wincred", "dpapi")
WINDOWS_BACKENDS = ("wincred", "dpapi")
WINDOWS_HELPER = Path(__file__).resolve().with_name("secret_win.py")
PATHEXT = ".COM;.EXE;.BAT;.CMD"
# The script an npm .cmd shim hands to node, relative to the shim's folder.
SHIM_SCRIPT = re.compile(r'"%(?:~dp0|dp0%)\\?([^"%]+\.[cm]?js)"', re.IGNORECASE)
# `security -i` splits its command line on these.
SPLITS_A_LINE = re.compile(r"[\s\"'\\]")
ACCOUNT = re.compile(rb'^    "acct"<blob>="(.*)"$', re.M)
# A longer line risks being cut short, and -U would store the stump over a good item.
MAX_LINE = 4095
DEFAULT_TIMEOUT = 60
PRESENT_ARGS = 2
PROBE = "agent-team/detect-probe"
SYSTEMD_USER_CREDS = 256
# The CLI's own words for an absent item; 1Password's can't be matched, so every `op` failure is exit 1.
MISSING_EXIT = 3
NOT_FOUND = {"pass": b"is not in the password store", "bw": b"Not found."}
NO_BACKEND = (
    "no secret backend: install libsecret-tools (secret-tool) or keyutils (keyctl), "
    "or systemd 256 or later (systemd-creds), or name one with AGENT_SECRET_BACKEND"
)


class SecretError(Exception):
    """A failure a helper reports as `message` and exits with `code`."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def timeout() -> float:
    try:
        seconds = float(os.environ.get("AGENT_SECRET_TIMEOUT", ""))
    except ValueError:
        return DEFAULT_TIMEOUT
    return seconds if seconds > 0 else DEFAULT_TIMEOUT


def child_env(**extra: str) -> dict[str, str]:
    # libsecret reads SECRET_BACKEND as its own setting, and secret-tool hangs on a name it doesn't know.
    return {**{name: value for name, value in os.environ.items() if name != "SECRET_BACKEND"}, **extra}


def find_program(name: str, pathext: str) -> str | None:
    """`name` in PATH's absolute folders only: Windows' own search tries the current folder first."""
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not folder.is_absolute():
            continue
        for extension in filter(None, pathext.split(";")):
            found = folder / f"{name}{extension.lower()}"
            with contextlib.suppress(OSError):
                if found.is_file():
                    return str(found)
    return None


def windows_argv(argv: list[str]) -> list[str]:
    """argv with its program found on PATH, and an npm .cmd shim run as node and its script, never through cmd.exe."""
    found = find_program(argv[0], os.environ.get("PATHEXT") or PATHEXT)
    if not found:
        raise OSError(errno.ENOENT, "not on PATH")
    if not found.lower().endswith((".cmd", ".bat")):
        return [found, *argv[1:]]
    # cmd.exe re-parses every argument, so a service name could run commands in it.
    folder = Path(found).parent
    match = SHIM_SCRIPT.search(Path(found).read_text(encoding="utf-8", errors="replace"))
    script = folder.joinpath(*match[1].split("\\")) if match else None
    beside = folder / "node.exe"
    node = str(beside) if beside.is_file() else find_program("node", ".EXE")
    if not (script and script.is_file() and node):
        raise OSError(errno.ENOEXEC, f"{found} is a batch file with no node script to run in its place")
    return [node, str(script), *argv[1:]]


def run(backend: str, argv: list[str], data: bytes | None = None) -> subprocess.CompletedProcess:
    try:
        # Only secret-tool can wait on a prompt to unlock the collection.
        wait = timeout() if argv[0] == "secret-tool" else None
        # keyctl's "no such key" is matched by its English text.
        env = child_env(LC_ALL="C") if argv[0] == "keyctl" else child_env()
        if sys.platform == "win32":
            argv = windows_argv(argv)
        return subprocess.run(argv, input=data, capture_output=True, timeout=wait, env=env, check=False)
    except subprocess.TimeoutExpired:
        raise SecretError(
            1, f"{backend} secret backend timed out; unlock the collection or switch with AGENT_SECRET_BACKEND=keyctl"
        ) from None
    except OSError as error:
        raise SecretError(1, f"could not run {argv[0]}: {error.strerror}") from None


def failed(backend: str, done: subprocess.CompletedProcess) -> SecretError:
    return SecretError(1, f"{backend} secret backend failed (exit {done.returncode})")


def missing(backend: str, service: str) -> SecretError:
    return SecretError(MISSING_EXIT, f"no item for service {service} in the {backend} secret backend")


def windows(call: str, *args):
    """Call a function of secret_win.py, so the value stays in this process and off argv."""
    spec = importlib.util.spec_from_file_location("secret_win", WINDOWS_HELPER)
    module = importlib.util.module_from_spec(spec)
    # Keeps __pycache__ out of the installed skill directory.
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    try:
        return getattr(module, call)(*args)
    except module.WinSecretError as error:
        raise SecretError(error.code, error.message) from None


def reachable_secret_service() -> bool:
    try:
        done = run("secret-service", ["secret-tool", "lookup", "service", PROBE])
    except SecretError:
        return False
    return done.returncode == 0 or (done.returncode == 1 and not done.stderr)


def reachable_keyctl() -> bool:
    try:
        return run("keyctl", ["keyctl", "rlist", "@u"]).returncode == 0
    except SecretError:
        return False


def has_user_credentials() -> bool:
    try:
        done = run("systemd-creds", ["systemd-creds", "--version"])
        match = re.match(rb"systemd (\d+)", done.stdout)
        if done.returncode or not match or int(match[1]) < SYSTEMD_USER_CREDS:
            return False
        # Encrypting nothing to stdout reaches io.systemd.Credentials, which a host without systemd as init lacks.
        probe = ["systemd-creds", "--user", "encrypt", "--name=detect-probe", "-", "-"]
        return run("systemd-creds", probe, b"").returncode == 0
    except SecretError:
        return False


def detect() -> str:
    if sys.platform == "win32":
        return windows("probe")
    if sys.platform == "darwin" and shutil.which("security"):
        return "keychain"
    if shutil.which("secret-tool") and reachable_secret_service():
        return "secret-service"
    if shutil.which("keyctl") and reachable_keyctl():
        return "keyctl"
    if shutil.which("systemd-creds") and has_user_credentials():
        return "systemd-creds"
    raise SecretError(4, NO_BACKEND)


def choose() -> str:
    for variable in ("AGENT_SECRET_BACKEND", "AGENT_TEAM_SECRET_BACKEND"):
        name = os.environ.get(variable)
        if name:
            if name not in BACKENDS:
                raise SecretError(4, f"no secret backend: unknown secret backend {name!r} in {variable}")
            return name
    return detect()


def creds_path(service: str) -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "agent-team" / "creds" / service.replace("/", "_")


def keyctl_id(service: str) -> str:
    done = run("keyctl", ["keyctl", "search", "@u", "user", service])
    if done.returncode == 0:
        return done.stdout.decode().strip()
    if b"Required key not available" in done.stderr:
        raise missing("keyctl", service)
    raise failed("keyctl", done)


def validate_service(service: str) -> None:
    if SPLITS_A_LINE.search(service):
        raise SecretError(5, "a service name can't hold whitespace, quotes or backslashes")
    # A CLI would read a leading dash as an option.
    if service.startswith("-"):
        raise SecretError(5, "a service name can't start with a dash")


def read_cli(backend: str, service: str, argv: list[str]) -> bytes:
    """Run a CLI and return its output; the CLI's own not-found exit 1 is a missing item and anything else a failure."""
    try:
        done = run(backend, argv)
    except SecretError:
        # `security` has no not-found text to tell apart, so any failure to read counts as missing.
        if backend == "keychain":
            raise missing(backend, service) from None
        raise
    if not done.returncode:
        return done.stdout
    text = NOT_FOUND.get(backend)
    if backend == "keychain" or (done.returncode == 1 and text and text in done.stderr + done.stdout):
        raise missing(backend, service)
    raise failed(backend, done)


def read_secret_service(service: str) -> bytes:
    done = run("secret-service", ["secret-tool", "lookup", "service", service])
    if done.returncode == 1 and not done.stderr:
        raise missing("secret-service", service)
    if done.returncode:
        raise failed("secret-service", done)
    return done.stdout


def read_keyctl(service: str) -> bytes:
    done = run("keyctl", ["keyctl", "pipe", keyctl_id(service)])
    if done.returncode:
        raise failed("keyctl", done)
    return done.stdout


def read_systemd_creds(service: str) -> bytes:
    path = creds_path(service)
    if not path.is_file():
        raise missing("systemd-creds", service)
    done = run("systemd-creds", ["systemd-creds", "--user", "decrypt", f"--name={path.name}", str(path), "-"])
    if done.returncode:
        raise failed("systemd-creds", done)
    return done.stdout


def item_read(backend: str, service: str) -> bytes:
    """Return the item's value, raising a SecretError with exit 3 when the service has none."""
    validate_service(service)
    if backend in WINDOWS_BACKENDS:
        return windows("read", backend, service)
    if backend == "secret-service":
        return read_secret_service(service).rstrip(b"\n")
    if backend == "keyctl":
        return read_keyctl(service).rstrip(b"\n")
    if backend == "systemd-creds":
        return read_systemd_creds(service).rstrip(b"\n")
    argv = {
        "keychain": ["security", "find-generic-password", "-s", service, "-w"],
        "pass": ["pass", "show", service],
        "op": ["op", "item", "get", service, "--fields", "password", "--reveal"],
        "bw": ["bw", "get", "password", service],
    }[backend]
    out = read_cli(backend, service, argv)
    return out.split(b"\n")[0] if backend == "pass" else out.rstrip(b"\n")


def present(backend: str, service: str) -> None:
    """Return when the service has an item; only keychain, keyctl and systemd-creds check without reading its value."""
    validate_service(service)
    if backend == "keychain":
        if run(backend, ["security", "find-generic-password", "-s", service]).returncode:
            raise missing(backend, service)
    elif backend == "keyctl":
        keyctl_id(service)
    elif backend == "systemd-creds":
        if not creds_path(service).is_file():
            raise missing(backend, service)
    elif backend in WINDOWS_BACKENDS:
        windows("present", backend, service)
    else:
        item_read(backend, service)


def keychain_account(service: str) -> str | None:
    """Return the account of the item `security` reads for the service, or the user's name when there's none."""
    find = ["security", "find-generic-password", "-s", service]
    found = subprocess.run(find, capture_output=True, env=child_env(), check=False)
    if found.returncode:
        return getpass.getuser()
    match = ACCOUNT.search(found.stdout)
    return os.fsdecode(match[1]) if match else None


def keychain_read_back_error(service: str, account: str, value: bytes) -> str:
    """Return why the value just stored can't be used, or an empty string."""
    find = ["security", "find-generic-password", "-s", service]
    written = subprocess.run([*find, "-a", account, "-w"], capture_output=True, env=child_env(), check=False)
    if written.returncode or written.stdout.rstrip(b"\n") != value:
        return f"{service} does not read back as typed, so don't use it"
    # secret-run.py looks up by service only, which can land on another item.
    served = subprocess.run([*find, "-w"], capture_output=True, env=child_env(), check=False)
    if served.returncode or served.stdout.rstrip(b"\n") != value:
        return f"{service} has more than one item; delete the extra ones, then store again"
    return ""


def keychain_store(service: str, value: bytes) -> None:
    try:
        account = keychain_account(service)
        # Adding under any other account would leave the old item in place for reads to find.
        if not account or SPLITS_A_LINE.search(account):
            raise SecretError(1, f"can't reuse the account of the item {service}; delete it, then store again")
        line = os.fsencode(f"add-generic-password -U -s {service} -a {account} -X {value.hex()}\n")
        if len(line) > MAX_LINE:
            raise SecretError(5, "the secret is too long to store; nothing was stored")
        # On stdin the value stays off argv, and unlike the -w prompt it isn't cut at 128 characters.
        added = subprocess.run(["security", "-i"], input=line, capture_output=True, env=child_env(), check=False)
        if added.returncode:
            raise SecretError(1, f"security could not store {service} (exit {added.returncode})")
        problem = keychain_read_back_error(service, account, value)
    except OSError as error:
        raise SecretError(1, f"could not run security: {error.strerror}") from None
    if problem:
        raise SecretError(1, problem)


def systemd_creds_store(service: str, value: bytes) -> None:
    path = creds_path(service)
    # Encrypting beside the old credential and renaming keeps the old one until the new one is whole.
    staged = path.with_name(f".{path.name}.{os.getpid()}.new")
    mask = os.umask(0o077)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.parent.chmod(0o700)
        staged.unlink(missing_ok=True)
        argv = ["systemd-creds", "--user", "encrypt", f"--name={path.name}", "-", str(staged)]
        done = run("systemd-creds", argv, value)
        if done.returncode:
            raise failed("systemd-creds", done)
        staged.chmod(0o600)
        staged.replace(path)
    except OSError as error:
        raise SecretError(1, f"could not store {service} under {path.parent}: {error.strerror}") from None
    finally:
        os.umask(mask)
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)


def store(backend: str, service: str, value: bytes) -> None:
    """Write the value, then read it back through the same backend and fail when it differs."""
    validate_service(service)
    if backend in ("op", "bw"):
        raise SecretError(1, f"the {backend} secret backend can't store here; store it with {backend} yourself")
    if backend == "keychain":
        keychain_store(service, value)
        return
    if backend == "systemd-creds":
        systemd_creds_store(service, value)
    elif backend in WINDOWS_BACKENDS:
        windows("store", backend, service, value)
    else:
        argv = {
            "secret-service": ["secret-tool", "store", f"--label={service}", "service", service],
            "keyctl": ["keyctl", "padd", "user", service, "@u"],
            "pass": ["pass", "insert", "--multiline", "--force", service],
        }[backend]
        done = run(backend, argv, value)
        if done.returncode:
            raise failed(backend, done)
    try:
        written = item_read(backend, service)
    except SecretError as error:
        if error.code != MISSING_EXIT:
            raise
        written = None
    if written != value:
        raise SecretError(1, f"{service} does not read back as typed, so don't use it")


def main() -> int:
    args = sys.argv[1:]
    if args and (args[0] != "present" or len(args) != PRESENT_ARGS or not args[1]):
        print(__doc__, end="", file=sys.stderr)
        return 5
    try:
        backend = choose()
        if args:
            present(backend, args[1])
        else:
            print(backend)
    except SecretError as error:
        print(error.message, file=sys.stderr)
        return error.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
