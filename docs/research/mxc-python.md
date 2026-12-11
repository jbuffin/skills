# `py -3` inside an MXC sandbox on Windows

Researched 2026-12-10 for [ADR 0013](../adr/0013-only-python-scripts-ship.md), which has every `SKILL.md` run
`py -3 <skill-dir>/scripts/x.py` on Windows, with one allow rule per script per harness.

**Symptom.** On Windows 11 arm64 with Python 3.12.10 from python.org installed per-user, Codex 0.175.0
(`windows.sandbox = "mxc"`) and Copilot CLI 1.0.120 (`--sandbox`) run commands in an AppContainer token at low
integrity inside a `KILL_ON_JOB_CLOSE` job. In that sandbox, `py -3 ...` prints `No installed Python found!` and
exits 112, while the full path to `python.exe` works.

Each claim below is marked **source** (read in code), **documented** (stated in first-party docs) or **inferred**
(follows from those but was not observed or stated anywhere).

## Short answers

1. The message and exit code come from the **legacy launcher** (`PC/launcher2.c`, shipped by the python.org
   3.12 installer), not from the Python install manager. Exit 112 means the launcher found **zero** runtimes: its
   HKCU, HKLM (64- and 32-bit views) and Store-package searches all came back empty. Registry open failures are
   silently skipped. PATH is never searched for `py -3`. `py.ini` and `PY_PYTHON*` only rewrite the version tag,
   so they can't help. An all-users (HKLM) install probably would resolve; that is inferred and untested.
2. By default the python.org installer puts **neither** `python.exe` nor the install directory on PATH
   (`PrependPath=0`). It does add `py.exe`: per-user it prepends `%LOCALAPPDATA%\Programs\Python\Launcher`, and
   all-users it puts `py.exe` in `C:\Windows`. WinGet's `Python.Python.3.12` passes `PrependPath=1`, so a WinGet
   install puts `python.exe` and `Scripts\` on PATH. The install manager provides `python`, `python3`, `py`,
   `pymanager` (plus `pythonw`, `pyw`, `pywmanager`) as app execution aliases. Versioned `python3.x.exe` aliases
   go in `%LocalAppData%\Python\bin`, which you add to PATH yourself.
3. In Codex 0.175.0 a `windows.sandbox` setting picks the backend. MXC is chosen only when set to `"mxc"` (or by
   the experimental `prefer_mxc` feature, off by default). With no setting and no legacy feature flag, core
   applies no Windows sandbox, and the docs say Codex prefers `elevated` when no mode is selected. A command
   whose every segment matches an execpolicy `allow` rule **runs outside the sandbox** on its first attempt. The
   one exception is a profile with denied reads. A failed sandboxed command is retried unsandboxed only if Codex
   classifies the failure as a sandbox denial **and** the approval policy is `untrusted` (or granular with
   `sandbox_approval`). Exit 112 with "No installed Python found!" is not classified as a denial. Under
   `on-request` the model has to re-issue the call itself with `sandbox_permissions: "require_escalated"`.
4. Copilot local sandboxing is **opt-in**: off by default, turned on with `--sandbox`, `/sandbox enable` or
   managed policy. `--allow-tool 'shell(...)'` is a permission grant only. Allowed commands still run sandboxed
   (documented for shell commands generally, inferred for allowed ones). The way out is the **bypass prompt**,
   which Copilot raises only when it detects a filesystem, network, COM or service-control denial. A launcher
   that exits 112 doesn't look like one (inferred).

Net effect for ADR 0013 (inferred): under Codex, the per-script `allow` rules make `py -3` run unsandboxed, so it
works. It fails only for calls that don't match a rule. Under Copilot `--sandbox`, every `py -3` call fails, and
no allow rule fixes it.

## 1. Why `py.exe` finds no Python in an AppContainer

### Which launcher prints this

- **source**: `PC/launcher2.c` (3.12 branch) defines `RC_NO_PYTHON_AT_ALL 112` and prints
  `No installed Python found!` to stderr when `selectEnvironment` returns it. It returns it only when the list of
  discovered environments is empty (`if (!root) return RC_NO_PYTHON_AT_ALL;`). When environments exist but none
  match, it returns `RC_NO_PYTHON` (103, "No suitable Python runtime found").
  [launcher2.c L39](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L39),
  [L2268-L2277](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L2268-L2277),
  [L2752-L2764](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L2752-L2764).
- **documented**: the 3.12 "Return codes" table lists 101-111 but omits 112, so the code is only in source.
  [Doc/using/windows.rst (3.12)](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L1071-L1101)
- **source**: the Python install manager (`pymanager`'s `py`) words this differently: `No runtimes are installed.
  Try running "py install default" first.` (`NoInstallsError`) and `No runtime installed that matches {tag}`.
  [pymanager src/manage/exceptions.py](https://github.com/python/pymanager/blob/138fa18ed8b1251b02b52d35a2b0140c768d6099/src/manage/exceptions.py#L13-L27)
- **documented**: the legacy launcher's `py` overrides the install manager's `py` when both are installed.
  [windows.rst (3.14), shebang note](https://github.com/python/cpython/blob/0cfa58eb5dd2cf028732a2176be6153574008dc5/Doc/using/windows.rst#L631-L637).
  The full installer is deprecated in 3.14 and won't ship for 3.16+
  ([windows.rst (3.14) L1702-L1708](https://github.com/python/cpython/blob/0cfa58eb5dd2cf028732a2176be6153574008dc5/Doc/using/windows.rst#L1702-L1708)).
  `PC/launcher2.c` no longer exists on CPython `main`.

### Where the legacy launcher looks (source, launcher2.c 3.12)

`performSearch` → `parseCommandLine` → `checkShebang` → `checkDefaults` → `collectEnvironments`
([L2628-L2664](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L2628-L2664)).
`collectEnvironments` ([L1967-L2016](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1967-L2016))
looks in these places, in order:

1. **Explicit override.** Set only by a `/usr/bin/env` shebang found on PATH.
2. **Active venv.** `%VIRTUAL_ENV%\Scripts\python.exe` is added with company `NULL`
   ([L1838-L1860](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1838-L1860)).
   An old-style tag like `-3` matches only `PythonCore` entries
   ([L2231-L2234](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L2231-L2234)),
   so with `-3` a venv makes the list non-empty but is never selected. You'd get 103 instead of 112.
3. **PEP 514 registry**: `HKCU\Software\Python`, then `HKLM\Software\Python` in the 64-bit view, then the 32-bit
   view ([L1902-L1926](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1902-L1926)).
   A failed `RegOpenKeyExW` on a hive is skipped without an error. Each tag needs `InstallPath` plus
   `ExecutablePath`, or the legacy `PythonCore` layout
   ([L1600-L1650](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1600-L1650)).
4. **Store packages.** It checks for `%LOCALAPPDATA%\Microsoft\WindowsApps\<PFN>\python.exe` for each
   `PythonSoftwareFoundation.Python.3.x` family name
   ([L1729-L1780](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1729-L1780)).

The other inputs:

- **PATH.** `searchPath` runs only for a `#!/usr/bin/env <cmd>` shebang
  ([L824-L911](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L824-L911)).
  `checkShebang` returns early when a tag such as `-3` is given
  ([L1026-L1032](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1026-L1032)).
  So **`py -3` never consults PATH**, even with `python.exe` on it.
- **`PY_PYTHON` / `PY_PYTHON3` / `py.ini`.** `checkDefaults` reads the env var first, then `py.ini` from
  `SHGetFolderPathW(CSIDL_LOCAL_APPDATA)` and next to `py.exe`. It only replaces the tag, e.g. `3` → `3.12`
  ([L1189-L1240](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L1189-L1240),
  [`_readIni` L914-L945](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/PC/launcher2.c#L914-L945)).
  None of these adds an install location, so **none can fix an empty list**. The documented `[commands]`
  section of `py.ini` applies only to shebang virtual commands.
  [windows.rst (3.12) INI files](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L943-L1040)
- **documented**: "Any runtime registered by following PEP 514 will be discoverable"; per-user installs are
  preferred over system-wide ones.
  [windows.rst (3.12) L704-L760](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L704-L760)

### What the AppContainer can read

- **documented** (Microsoft, "Launch an AppContainer"): AppContainer processes are "isolated from accessing ...
  files/directories, registry keys". Access is the intersection of what the user SIDs and the
  package/capability SIDs are granted. "Regular AppContainers are granted access to certain system
  files/directories, common registry keys". The container's `LOCALAPPDATA`, `TEMP` and `TMP` are rerouted to
  `...\AppData\Local\Packages\<moniker>\AC`.
  [learn.microsoft.com: implementing-an-appcontainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer)
- **source**: Codex's MXC policy requests the `registryRead` capability for every sandboxed command. It also
  forwards the host's `LOCALAPPDATA` into the launcher.
  [codex mxc-sandbox/src/policy.rs L352-L353](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/mxc-sandbox/src/policy.rs#L352-L353),
  [transport.rs L14-L24](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/mxc-sandbox/src/transport.rs#L14-L24).
  MXC is "deny-by-default" for files and registry keys
  ([mxc docs/learning-mode.md](https://github.com/microsoft/mxc/blob/50a71480700dff73b990691cbd945b36edce9147/docs/learning-mode.md)).
  Its filesystem baseline comes from `ALL_APPLICATION_PACKAGES` ACEs, so it's a regular AppContainer or
  BaseContainer, not LPAC
  ([mxc docs/backends/process-container/filesystem.md](https://github.com/microsoft/mxc/blob/50a71480700dff73b990691cbd945b36edce9147/docs/backends/process-container/filesystem.md)).
  MXC policy has no registry-path grants. Copilot's capability list isn't public. Its changelog says only that
  "Windows sandbox package queries" are on by default (1.0.115).
- **inferred**: the per-user 3.12 install registers under `HKCU\Software\Python\PythonCore\3.12...`. Exit 112
  proves that the HKCU enumeration produced nothing inside the sandbox. The likely cause is that
  `HKCU\Software\Python` doesn't grant the AppContainer or `registryRead` SIDs read, and the launcher swallows
  the failed open. `registryRead` only helps on keys whose DACL names that capability.
- **inferred, untested**: `HKLM\SOFTWARE` normally grants read to `ALL APPLICATION PACKAGES`, and installer-created
  subkeys inherit that. So an **all-users install** (`HKLM\Software\Python\PythonCore`, files under `C:\Program
  Files`, which is in MXC's observed read-only baseline) would probably resolve. Check it with
  `reg query HKLM\Software\Python /s` inside the sandbox.
- **inferred**: PY_PYTHON, py.ini and `python.exe` on PATH don't help `py -3`, as shown above. A `py` call with
  no tag on a script whose first line is `#!/usr/bin/env python` *would* take `python.exe` from PATH. That
  changes the command text, though.

To confirm on the machine, run `$env:PYLAUNCHER_DEBUG=1; py -3 -c 1` and `reg query HKCU\Software\Python` inside
the sandbox. The launcher logs each search step to stderr.

## 2. What the installers put on PATH

- **documented**: the full installer's `PrependPath` defaults to `0`. Setting it prepends the install and
  `Scripts` directories and adds `.PY` to `PATHEXT`. `Include_launcher=1` and `InstallLauncherAllUsers=1` are the
  defaults. The "Add Python to PATH" checkbox is opt-in.
  [windows.rst (3.12) options table](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L160-L215),
  [L640-L655](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L640-L655).
  All-users installs go to Program Files and put the launcher in the Windows directory
  ([L85-L95](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Doc/using/windows.rst#L85-L95)).
- **source**: a per-user launcher goes to `[LocalAppDataFolder]Programs\Python\Launcher`, and the MSI prepends
  that directory to the user PATH. An all-users launcher goes to `[WindowsFolder]`, which is already on PATH.
  [launcher.wxs L30-L35](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Tools/msi/launcher/launcher.wxs#L30-L35),
  [launcher_files.wxs L13-L22](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Tools/msi/launcher/launcher_files.wxs#L13-L22),
  [path.wxs](https://github.com/python/cpython/blob/5b3dd2a4e0b8bf5e998dca62d12db78877c21f57/Tools/msi/path/path.wxs).
  So after a default python.org install, `py` is on PATH and `python` isn't, in both per-user and all-users
  installs. `python`/`python3` then resolve to the Windows App Installer Store stubs in
  `%LOCALAPPDATA%\Microsoft\WindowsApps`, if those are enabled.
- **source**: WinGet `Python.Python.3.12` 3.12.10 runs the same python.org `.exe` with
  `InstallAllUsers=0 PrependPath=1` (user scope) or `InstallAllUsers=1 PrependPath=1` (machine scope), arm64
  included. **A WinGet install therefore puts `python.exe` on PATH**; a hand-run default install doesn't.
  [winget-pkgs Python.Python.3.12.installer.yaml](https://github.com/microsoft/winget-pkgs/blob/d5b7fccae5c919053cf0dd8cc29b2a69d159e0ae/manifests/p/Python/Python/3/12/3.12.10/Python.Python.3.12.installer.yaml)
- **documented**: the Python install manager (MSIX) provides `python`, `py` and `pymanager`, the windowed
  `pythonw`, `pyw` and `pywmanager`, and a `python3` that mimics `python`, as app execution aliases. They depend
  on `%UserProfile%\AppData\Local\Microsoft\WindowsApps` being on PATH, which Windows adds by default.
  Versioned aliases such as `python3.14.exe` go to `%LocalAppData%\Python\bin`, which you add to PATH yourself.
  `include_unmanaged` (default true) lets it launch PEP 514 runtimes it didn't install.
  [windows.rst (3.14) L76-L140](https://github.com/python/cpython/blob/0cfa58eb5dd2cf028732a2176be6153574008dc5/Doc/using/windows.rst#L76-L140),
  [L472-L479](https://github.com/python/cpython/blob/0cfa58eb5dd2cf028732a2176be6153574008dc5/Doc/using/windows.rst#L472-L479),
  [troubleshooting L1155-L1230](https://github.com/python/cpython/blob/0cfa58eb5dd2cf028732a2176be6153574008dc5/Doc/using/windows.rst#L1155-L1230).
  **inferred**: whether an app execution alias can launch an MSIX app from inside an AppContainer, and whether
  pymanager can read its own `%LocalAppData%\Python` install root there, is untested.

ADR 0013 says the python.org installer "adds only `python.exe` and `py.exe`". The `py.exe` half holds. The
`python.exe` half holds only for WinGet or when the PATH box is ticked.

## 3. Codex on Windows

### Default sandbox level

- **source** (rust-v0.175.0): `prepare_windows_sandbox_config` maps `windows.sandbox` as follows:
  `elevated` → restricted-token Elevated, `unelevated` → RestrictedToken, `mxc` → `SandboxType::WindowsMxc`. With
  no value and no legacy feature flag, it maps to `SandboxType::None`.
  [windows_sandbox_config.rs L85-L125](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/config/windows_sandbox_config.rs#L85-L125).
  The legacy flags `experimental_windows_sandbox` and `elevated_windows_sandbox` are `Stage::Removed`.
  `prefer_mxc`, which swaps in MXC when it's available, is `UnderDevelopment` with `default_enabled: false`.
  [features/src/lib.rs L1700-L1724](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/features/src/lib.rs#L1700-L1724),
  [config/mod.rs L3934-L3946](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/config/mod.rs#L3934-L3946).
- **documented**: MXC is "the recommended sandbox on compatible Windows devices". `elevated` is "the preferred
  legacy fallback" and needs admin-approved setup. "Codex prefers `elevated` when no mode is selected." The desktop
  app "automatically prefers MXC for consumer accounts when the device supports it." Approval policy is separate:
  it "controls when Codex asks to run commands with more access".
  [learn.chatgpt.com/docs/windows/windows-sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox)
  (redirected from developers.openai.com/codex/windows).

### Do `allow` rules or approved amendments run outside the sandbox?

- **documented**: "`allow`: Run the command outside the sandbox without prompting." and "Use rules to control
  which commands Codex can run outside the sandbox."
  [learn.chatgpt.com/docs/agent-configuration/rules](https://learn.chatgpt.com/docs/agent-configuration/rules)
- **source**: on `Decision::Allow`, Codex returns `Skip { bypass_sandbox: true }` when every parsed segment
  matches an `allow` rule. Windows `pwsh -Command`/`powershell -Command` scripts are parsed into plain commands
  first.
  [exec_policy.rs L494-L512](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L494-L512),
  [L974-L999](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L974-L999).
  `sandbox_override_for_first_attempt` turns that into `BypassSandboxFirstAttempt`, **except** when the
  permission profile has denied reads: "a command allow rule does not authorize removing filesystem
  restrictions".
  [tools/sandboxing.rs L262-L293](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/tools/sandboxing.rs#L262-L293).
  The orchestrator then selects `SandboxType::None` for that attempt
  ([orchestrator.rs L305-L314](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/tools/orchestrator.rs#L305-L314)).
- **source**: approving a `proposedExecpolicyAmendment` appends an `allow` prefix rule to `rules/default.rules`
  ([exec_policy.rs `append_amendment_and_update`](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L519-L545)).
  Later matching calls then bypass the sandbox. The code comments that an ordinary prompt approval "only
  authorizes execution with current permissions", while "a reusable allow rule can bypass the sandbox on later
  calls" ([L476-L478](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L476-L478)).
  An approved `require_escalated` call runs unsandboxed on that attempt.
- **source**: Codex never *suggests* a bare `["py"]` or `["py","-3"]` amendment. It does suggest the longer
  per-script prefixes ADR 0013 uses, because the ban compares whole prefixes for equality.
  [BANNED_PREFIX_SUGGESTIONS](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L64-L150),
  [L1080-L1088](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/exec_policy.rs#L1080-L1088).

### What happens when a sandboxed command fails

- **source**: Codex retries without the sandbox only on `SandboxErr::Denied`. That error requires
  `is_likely_sandbox_denied`: a nonzero exit, not 2/126/127, plus output containing "permission denied",
  "operation not permitted", "sandbox", "read-only file system" and the like.
  [sandboxing/src/denial.rs L13-L72](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/sandboxing/src/denial.rs#L13-L72).
  `No installed Python found!` matches none of these, so exit 112 comes back to the model as an ordinary failure.
- **source**: even for a recognized denial, the automatic "retry without sandbox?" prompt fires only when
  `wants_no_sandbox_approval` is true. That means `untrusted`, or granular with `sandbox_approval`. Under
  `on-request` and `never` the denial is returned as-is.
  [orchestrator.rs L414-L438](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/tools/orchestrator.rs#L412-L438),
  [tools/sandboxing.rs L367-L374](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/tools/sandboxing.rs#L367-L374).
- **source**: under `on-request` the model escalates on its own by re-sending the shell call with
  `sandbox_permissions: "require_escalated"`, a `justification` and an optional `prefix_rule`.
  [shell_spec.rs L220-L250](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/core/src/tools/handlers/shell_spec.rs#L220-L250).
  The docs say the same: with approval policy `never`, Codex tries to solve problems "without asking for
  escalated permissions" ([windows-sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox)).

## 4. Copilot CLI `--sandbox` on Windows

- **documented**: "Local sandboxing is turned off by default." Turn it on with `/sandbox enable` (saved as
  `sandbox.enabled`), `--sandbox` (this session only) or enterprise managed settings. `--no-sandbox` can't
  override a managed floor. Windows needs Windows 11 25H2 with KB5124010+ or 26H1 with KB5124006+, with
  BaseContainer-tier support. The sandbox is "powered by Microsoft eXecution Container (MXC)".
  [about cloud and local sandboxes](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/about-cloud-and-local-sandboxes),
  [using local sandboxing](https://docs.github.com/en/copilot/how-tos/cloud-and-local-sandboxes/using-local-sandboxing),
  [CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference).
  The changelog has "Show a first-run splash to opt into the default sandbox" (1.0.74) and "Add --sandbox and
  --no-sandbox flags" ([copilot-cli changelog](https://github.com/github/copilot-cli/blob/main/changelog.md)).
- **documented**: shell commands "run as sandboxed child processes, so the operating system enforces the policy
  directly" ([understanding local sandboxing](https://docs.github.com/en/copilot/concepts/agents/copilot-cli/understanding-local-sandboxing)).
  `--allow-tool=TOOL` means "Tools the CLI has permission to use. Will not prompt for permission." It's a
  permission rule (`shell(git:*)` and so on), described apart from the sandbox
  ([CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference)).
  **inferred**: no doc says an allowed or approved shell command skips the sandbox, so `shell(py -3 ...)`
  commands still run inside MXC.
- **documented**: the only way out of the sandbox for one command is the **sandbox bypass** prompt, governed by
  "Allow sandbox bypass" / `sandbox.allowBypass`, on by default. "A synchronous shell command that's blocked by
  the sandbox's filesystem or network policy prompts you to re-run it outside the sandbox." The prompt also
  fires for EPERM/EACCES diagnostics that name a blocked path. On Windows hosts with denial capture, Copilot
  first retries "sandbox relaxed" (file and process restrictions recorded, not blocked), then "sandbox
  bypassed". Approval covers one attempt, or the rest of the session if you choose that option.
  [CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference),
  [configuring local sandbox settings](https://docs.github.com/en/copilot/how-tos/cloud-and-local-sandboxes/configuring-local-sandbox-settings).
  Changelog 1.0.116: "When the sandbox blocks a command, Copilot now stops and, if your policy allows it, says
  you could disable the sandbox for the session". 1.0.115 and 1.0.122 added Windows COM/service-control refusals
  and IT-policy retries.
- **inferred**: `py.exe` exiting 112 with no access-denied text isn't a detectable denial, so Copilot raises no
  bypass prompt. In `-p` runs nobody is there to answer a prompt anyway. Every `py -3` call fails under
  `--sandbox` until the launcher can see a registration, or the command stops using `py`.

## Options this suggests (inferred, not verified)

- Run scripts by interpreter path instead of `py -3`, e.g. a `python` on PATH. That needs a WinGet install or a
  ticked PATH box, and each harness needs its allow rules rewritten.
- Install Python for all users (HKLM) and re-test `py -3` inside both sandboxes.
- Under Codex, make sure every `py -3` call matches a per-script `allow` rule, so the call runs unsandboxed.
  Under Copilot, no rule-level fix exists. Use `--no-sandbox`, `/sandbox disable` or a bypass, or avoid `py`.

## Source versions

CPython `3.12` at `5b3dd2a`, `3.14` at `0cfa58e`; python/pymanager `138fa18`; openai/codex tag `rust-v0.175.0`
(`e238de1`); microsoft/mxc `50a7148`; winget-pkgs `d5b7fcc`. The Copilot CLI changelog and docs.github.com pages
were read 2026-12-10. Copilot CLI is closed source, so its Copilot claims rest on docs and the changelog only.
