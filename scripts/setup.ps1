$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.13 scripts/bootstrap.py @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python scripts/bootstrap.py @args
} else {
    throw 'Python 3.13 was not found. Install it for your user and retry.'
}
if ($LASTEXITCODE -ne 0) { throw "Setup failed with exit code $LASTEXITCODE. See the message above." }
