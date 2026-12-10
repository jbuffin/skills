#!/bin/bash
# usage: at-console.sh <mode> <harness> <tag> [level]
# Runs console.ps1 as a one-off scheduled task in the logged-on console session and prints its output.
set -euo pipefail
host=jason@172.16.165.134
mode=$1 harness=$2 tag=$3 level=${4:-}
ssh -o BatchMode=yes "$host" "Remove-Item -ErrorAction SilentlyContinue C:\\probe\\out\\$tag.txt.done; schtasks /Create /F /IT /TN probe-$tag /SC ONCE /ST 23:59 /TR 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\\probe\\console.ps1 $mode $harness $tag $level' | Out-Null; schtasks /Run /TN probe-$tag | Out-Null"
for _ in $(seq 1 120); do
  if ssh -o BatchMode=yes "$host" "Test-Path C:\\probe\\out\\$tag.txt.done" | grep -q True; then break; fi
  sleep 5
done
ssh -o BatchMode=yes "$host" "Get-Content C:\\probe\\out\\$tag.txt; schtasks /Delete /F /TN probe-$tag | Out-Null"
