# Secret backends

The helpers (`secret-store.py`, `secret-run.py`, `secret-backend.py`, and `preflight.py`'s checks) reach the secret store through one secret backend. `secret-backend.py` prints its name. `<service>` is the name the engineer stores a secret under, such as `agent-team/<project>/stage-test-pass`.

| Backend | CLI | Install | Detected when | `<service>` maps to | Store, read, present | Limits |
| --- | --- | --- | --- | --- | --- | --- |
| `keychain` | `security` | macOS has it | macOS with `security` on PATH | the item's service (`-s`) | `security -i add-generic-password -U -s <service> …`, `find-generic-password -s <service> -w`, `find-generic-password -s <service>` | The first read from a new process can show an "allow access" dialog. A service with more than one item fails the store. |
| `secret-service` | `secret-tool` | `libsecret-tools` | `secret-tool` on PATH and a Secret Service answers on D-Bus | the attribute `service` | `secret-tool store service <service>`, `secret-tool lookup service <service>` (present uses the same lookup, discarding the value) | Needs an unlocked collection: a locked one can wait on a prompt that nobody can answer, so every call times out after `AGENT_SECRET_TIMEOUT`. |
| `keyctl` | `keyctl` | `keyutils` | `keyctl` on PATH and the user keyring `@u` answers | a `user` key named `<service>` in `@u` | `keyctl padd user <service> @u`, `keyctl pipe <id>`, `keyctl search @u user <service>` | Lost on reboot: store again with `secret-store.py`. Kernel keyrings only; no persistence. |
| `systemd-creds` | `systemd-creds` | `systemd` 256 or later | `systemd-creds --version` reports 256 or later and a test `systemd-creds --user encrypt` succeeds | the file `${XDG_CONFIG_HOME:-~/.config}/agent-team/creds/<service>`, with `/` replaced by `_` | `systemd-creds --user encrypt`, `systemd-creds --user decrypt`, file exists | Needs a running user manager. |
| `pass` | `pass` | `pass` | `AGENT_SECRET_BACKEND=pass` only | the entry `<service>` | `pass insert --multiline --force <service>`, `pass show <service>` (first line) | Never detected. |
| `op` | `op` | 1Password CLI (`brew install 1password-cli`, or the vendor's package) | `AGENT_SECRET_BACKEND=op` only | the item `<service>`, field `password` | `op item get <service> --fields password --reveal` | Never detected. Read-only: store the item with `op` yourself. |
| `bw` | `bw` | Bitwarden CLI (`brew install bitwarden-cli`, `npm install -g @bitwarden/cli`, or the vendor's package) | `AGENT_SECRET_BACKEND=bw` only | the item `<service>` | `bw get password <service>` | Never detected. Read-only: store the item with `bw` yourself. The vault must be unlocked in the environment. |
| `wincred` | none (`secret_win.py` calls Win32) | Windows has it | Windows, when reading a probe target from Credential Manager succeeds or finds nothing | a generic credential in Credential Manager whose target is exactly `<service>`, persisted to the local machine | `CredWriteW`, `CredReadW` (present reads and discards the value) | Console and RDP logons only: an SSH session gets Windows error 1312 and every call fails. A value is at most 2560 bytes. Store it with `secret-store.py`: it holds the value's bytes, while the Credential Manager UI and `cmdkey` store UTF-16. A value that isn't printable ASCII fails to read, with exit 1. |
| `dpapi` | none (`secret_win.py` calls Win32) | Windows has it | Windows, when that probe gets error 1312 (an SSH logon) | the file `%LOCALAPPDATA%\agent-team\creds\<service>`, with `/` replaced by `_`, encrypted by DPAPI for the current user | `CryptProtectData`, `CryptUnprotectData`, file exists | Needs `LOCALAPPDATA`. The file opens only for the Windows user who stored it. A service name with `:`, `<`, `>`, `\|`, `?`, `*` or `"`, a final dot or a part that is only dots is refused with exit 5. |

There is no plaintext fallback. A machine with no backend fails preflight, and each sign-in becomes a step the engineer does before leaving.

## Detection order

On macOS and Linux: `keychain`, then `secret-service`, then `keyctl`, then `systemd-creds`. The first whose CLI is present and answers wins. With none, `secret-backend.py` exits 4 and names `libsecret-tools` and `keyutils`.

On Windows: `wincred` or `dpapi`, by what the logon session can reach (see [Windows](#windows)). Any other probe error exits 4, with the Windows error number.

`op`, `pass` and `bw` are never detected; they work only through `AGENT_SECRET_BACKEND`.

## Overrides

The first of these that is set wins:

1. `AGENT_SECRET_BACKEND` in the environment.
2. `AGENT_TEAM_SECRET_BACKEND` in the environment.
3. Detection.

An unknown name fails and names it.

In a commodore or agent-teammates run, preflight records the backend as `SECRET_BACKEND=<name>` in the run's `team.env`, and the launcher passes it into every teammate's environment as `AGENT_TEAM_SECRET_BACKEND`, so each helper uses the backend preflight checked. Admiral claude and copilot boats don't get it and detect the backend themselves. Never export the bare `SECRET_BACKEND`: libsecret reads it as its own setting, and `secret-tool` hangs on a name it doesn't know. Outside a run, a helper detects. Export `AGENT_SECRET_BACKEND` to force one.

## `AGENT_SECRET_TIMEOUT`

Seconds a `secret-tool` call may take, default 60. It applies to `secret-tool` only. A timeout fails the call and never falls back to another backend. Unlock the collection, or switch with `AGENT_SECRET_BACKEND=keyctl`.

## keyctl

Keys go in the user keyring `@u`. That keyring outlives the terminal that stored the key: every later login session of the same user links it from its session keyring (`@s` links `_uid.<uid>`), so a later process possesses the key and reads it with the default permissions. A key in a session keyring would die with its terminal.

The helpers don't run `keyctl setperm`. Widening a key's permissions would let processes that don't possess the keyring read it.

The kernel drops every key on reboot, so preflight warns about that. Store the secrets again with `secret-store.py` after one.

## systemd-creds

Needs systemd 256 or later, whose `--user` mode encrypts under a key only the user's manager holds, and a running user manager. Credentials live in `${XDG_CONFIG_HOME:-~/.config}/agent-team/creds/`, encrypted, in a 0700 directory with 0600 files.

## Windows

A run uses one secret backend, and nothing switches it for a single item. Store each secret from the same kind of logon the run uses: a `wincred` item stored at the console can't be read over SSH.

When the run's backend is `wincred` and the session is SSH, the call fails and says to store the secret again with `AGENT_SECRET_BACKEND=dpapi`. Set the same override for the run. A `dpapi` item reads from both console and SSH sessions.

Naming `wincred` or `dpapi` off Windows fails every store, read and present.

The command `secret-run.py` runs must be an `.exe` or `.com`: a bare name is looked up in the absolute folders on `PATH`, never in the working directory, and an explicit path is used as given (Windows runs a `.cmd` or `.bat` path through `cmd.exe`). A `.cmd` or `.bat` shim such as `npm` exits 127 by bare name. Run one through `cmd /c` with the shim's full path and name that in the pinned rule, as in `secret-run.py <service> <ENV_VAR> -- cmd /c C:\path\to\npm.cmd test`. Pin every argument: `cmd` looks a bare name up in the working directory first, and re-reads the arguments.
