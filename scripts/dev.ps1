$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run scripts/setup.ps1 first.' }
& $python (Join-Path $PSScriptRoot 'launch.py') @args
if ($LASTEXITCODE -ne 0) { throw "Launcher exited with code $LASTEXITCODE." }
