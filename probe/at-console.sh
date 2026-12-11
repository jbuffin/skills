#!/bin/bash
# usage: at-console.sh <case> <tag>
set -euo pipefail
host=jason@172.16.165.134
case=$1 tag=$2 rule=${3:-}
ssh -o BatchMode=yes "$host" "schtasks /Create /F /IT /TN probe-$tag /SC ONCE /ST 23:59 /TR 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\\probe\\mxc\\run.ps1 $case $tag $rule' | Out-Null; schtasks /Run /TN probe-$tag | Out-Null"
for _ in $(seq 1 60); do
  if ssh -o BatchMode=yes "$host" "Test-Path C:\\probe\\out\\$tag.txt.done" | grep -q True; then break; fi
  sleep 5
done
ssh -o BatchMode=yes "$host" "Get-Content C:\\probe\\out\\$tag.txt; schtasks /Delete /F /TN probe-$tag | Out-Null"
