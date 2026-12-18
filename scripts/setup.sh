#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if command -v python3.13 >/dev/null 2>&1; then
    exec python3.13 scripts/bootstrap.py "$@"
elif command -v python3 >/dev/null 2>&1; then
    exec python3 scripts/bootstrap.py "$@"
else
    echo "Python 3.13 was not found. Install it for your user and retry." >&2
    exit 1
fi
