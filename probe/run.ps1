param([string]$Case, [string]$Tag, [string]$Rule = 'python C:/probe/mxc/scripts/x.py')
$codex = "C:\probe\npm-global\node_modules\@openai\codex\node_modules\@openai\codex-win32-arm64\vendor\aarch64-pc-windows-msvc\bin\codex.exe"
$env:Path = "C:\probe\node;C:\probe\npm-global;$env:Path"
Set-Location C:\probe\mxc
$out = "C:\probe\out\$Tag.txt"
New-Item -ItemType Directory -Force C:\probe\out | Out-Null
Remove-Item $out, "$out.done" -ErrorAction SilentlyContinue
$inner = 'Get-Command python -All | % Source; python C:/probe/mxc/scripts/x.py --help; "exit=$LASTEXITCODE"; $env:PYLAUNCHER_DEBUG=1; py -3 -c 1 2>&1 | Select-Object -Last 6; "py_exit=$LASTEXITCODE"'
$Key = $Rule
$Rule = @{ python='python'; full='python C:/probe/mxc/scripts/x.py'; star='python C:/probe/mxc/scripts/x.py:*'; bs='python C:\probe\mxc\scripts\x.py'; rel='python scripts/x.py'; bsbs='python C:\probe\mxc\scripts\x.py' }[$Rule]
$prompt = 'Run exactly this one shell command, nothing else: python C:/probe/mxc/scripts/x.py --help . Then reply with its full output and exit code verbatim.'
& {
  if ($Key -eq 'rel') { $prompt = $prompt -replace 'C:/probe/mxc/scripts/x.py','scripts/x.py' }
  if ($Key -eq 'bsbs') { $prompt = $prompt -replace 'C:/probe/mxc/scripts/x.py','C:\probe\mxc\scripts\x.py' }
  "case=$Case rule=$Rule"; $prompt
  switch ($Case) {
    'codex-direct-mxc' { & $codex sandbox -P :workspace -c windows.sandbox=mxc -C C:\probe\mxc -- powershell -NoProfile -EncodedCommand ([Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))) 2>&1 }
    'codex-mxc-norule' { $prompt | & $codex exec --skip-git-repo-check -s workspace-write -c windows.sandbox=mxc -c approval_policy=never - 2>&1 }
    'codex-mxc-rule'   { $prompt | & $codex exec --skip-git-repo-check -s workspace-write -c windows.sandbox=mxc -c approval_policy=never - 2>&1 }
    'codex-none'       { $prompt | & $codex exec --skip-git-repo-check -s danger-full-access -c approval_policy=never - 2>&1 }
    'copilot-sandbox-rule' { copilot.exe -p $prompt --sandbox --allow-tool "shell($Rule)" --no-ask-user 2>&1 }
    'copilot-sandbox-direct' { copilot.exe -p "Run exactly this one shell command, nothing else, and reply with its full output verbatim: $inner" --sandbox --allow-all 2>&1 }
    'copilot-none-rule' { copilot.exe -p $prompt --allow-tool 'shell(python C:/probe/mxc/scripts/x.py)' --no-ask-user 2>&1 }
  }
} *> $out
New-Item "$out.done" | Out-Null
