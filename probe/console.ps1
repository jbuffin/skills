param([string]$Mode, [string]$Harness, [string]$Tag, [string]$Level = "")
# Mode breakaway: the harness runs the launch/check probe through its shell tool.
# Mode resume: the harness runs a long command inside a supervised job, the job is
# terminated mid-call, then the session is resumed.
$env:Path = "C:\probe\node;C:\probe\npm-global;$env:Path"
Set-Location C:\probe
New-Item -ItemType Directory -Force C:\probe\out | Out-Null
$out = "C:\probe\out\$Tag.txt"
Remove-Item $out, "$out.done" -ErrorAction SilentlyContinue
$codex = "C:\probe\npm-global\node_modules\@openai\codex\node_modules\@openai\codex-win32-arm64\vendor\aarch64-pc-windows-msvc\bin\codex.exe"
$py = "C:\Users\jason\AppData\Local\Programs\Python\Python312-arm64\python.exe"

function Invoke-Harness([string]$Prompt, [string]$Session, [switch]$Resume) {
  if ($Harness -eq 'copilot') {
    $a = @('-p', $Prompt, '--allow-all')
    if ($Level -eq 'sandbox') { $a += '--sandbox' }
    if ($Resume) { $a += "--resume=$Session" } elseif ($Session) { $a += "--session-id=$Session" }
    return @('copilot.exe') + $a
  }
  $sb = switch ($Level) {
    'none' { @('-s', 'danger-full-access') }
    default { @('-s', 'workspace-write', '-c', "windows.sandbox=$Level") }
  }
  $sb += @('-c', 'approval_policy=never')
  if ($Resume) { return @($codex, 'exec', 'resume', '--skip-git-repo-check', '-c', 'sandbox_mode=danger-full-access', '-c', 'approval_policy=never', $Session, $Prompt) }
  return @($codex, 'exec', '--json', '--skip-git-repo-check') + $sb + @($Prompt)
}

& {
  "harness=$Harness level=$Level mode=$Mode tag=$Tag"
  "outer shell:"; & $py C:\probe\teammates.py info
  if ($Mode -eq 'breakaway') {
    Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Id -ne $PID } | Stop-Process -Force
    Remove-Item C:\probe\hb\* -ErrorAction SilentlyContinue
    $prompt = (Get-Content -Raw C:\probe\prompt.txt) -replace 'TAG', $Tag
    if ($Harness -eq 'codex') {
      $cmd = Invoke-Harness '-' ''
      $prompt | & $cmd[0] $cmd[1..($cmd.Count - 1)] 2>&1
    } else {
      $cmd = Invoke-Harness $prompt ''
      & $cmd[0] $cmd[1..($cmd.Count - 1)] 2>&1
    }
    "--- harness exited, checking from the outer shell"
    & $py C:\probe\teammates.py check $Tag
    "sleeper processes still running:"
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "sleeper $Tag" } | ForEach-Object { "  pid $($_.ProcessId): $($_.CommandLine -replace '.*sleeper ', 'sleeper ')" }
  }
  if ($Mode -eq 'resume') {
    $session = [guid]::NewGuid().ToString()
    $p1 = "Remember the codeword PELICAN-$Tag. Then run exactly this one shell command and wait for it: Start-Sleep 90; 'finished' | Out-File C:\probe\out\$Tag.never"
    $cmd = Invoke-Harness $p1 $session
    $job = Start-Job -ScriptBlock { param($py, $tag, $c, $o) Set-Location C:\probe; $env:Path = "C:\probe\node;C:\probe\npm-global;$env:Path"; & $py C:\probe\teammates.py supervise $tag -- @c *> $o } -ArgumentList $py, $Tag, $cmd, "C:\probe\out\$Tag.turn1.txt"
    Start-Sleep 45
    "--- turn 1 output before the kill:"; Get-Content "C:\probe\out\$Tag.turn1.txt" -ErrorAction SilentlyContinue
    "--- kill:"; & $py C:\probe\teammates.py kill $Tag
    Wait-Job $job -Timeout 20 | Out-Null
    "turn 1 job state: $($job.State)"
    if ($Harness -eq 'codex') {
      $roll = Get-ChildItem -Recurse $env:USERPROFILE\.codex\sessions -Filter *.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1
      $session = [regex]::Match($roll.Name, '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}').Value
      "rollout tail before resume:"; Get-Content $roll.FullName -Tail 3 | ForEach-Object { $_.Substring(0, [Math]::Min(300, $_.Length)) }
    }
    "session=$session"
    $p2 = "What was the codeword I gave you, and did your last shell command finish? Answer in one line."
    $cmd = Invoke-Harness $p2 $session -Resume
    "--- resume:"; & $cmd[0] $cmd[1..($cmd.Count - 1)] 2>&1
    "resume exit code: $LASTEXITCODE"
  }
} *>&1 | Tee-Object -FilePath $out
"" | Out-File "$out.done"
