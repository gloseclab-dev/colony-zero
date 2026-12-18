# Installation and local startup

## Prerequisites

Use Python 3.13 with SQLite, Node.js 20.19+ in the 20.x line or 22.12+, npm and Git. Install tools for your user through your normal trusted distribution channel. Setup does not request administrator privileges or change execution policies.

Windows PowerShell is the verified platform for this step. Linux and macOS commands are provided for evaluation and remain unverified. The lockfile was generated on Windows. Setup installs its hashed Python entries without resolving platform-specific optional extras such as uvloop.

## Setup

From the repository root on Windows:

```powershell
.\scripts\setup.ps1
$env:COLONY_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
Set-Clipboard -Value $env:COLONY_OPERATOR_TOKEN
.\scripts\dev.ps1
```

Run setup before generating the token on a clean checkout. Paste the token into the dashboard unlock form, then clear the clipboard with `Set-Clipboard -Value ''`. Keep the same PowerShell session for startup. The token grants full local operator access, including private memory. It is held only in browser memory and must be entered again after reload. Never save it in source or .env.

If PowerShell blocks local scripts, run the Python entry points directly without changing execution policy:

```powershell
py -3.13 scripts/bootstrap.py
$env:COLONY_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
Set-Clipboard -Value $env:COLONY_OPERATOR_TOKEN
.\.venv\Scripts\python.exe scripts/launch.py
```

On Linux or macOS:

```sh
sh scripts/setup.sh
export COLONY_OPERATOR_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/bin/python scripts/launch.py
```

Copy the token to the unlock form using a trusted local clipboard or password manager. Clear the clipboard afterward. Manual backend starts also require `COLONY_OPERATOR_TOKEN` in the backend environment.

Setup creates .venv, installs hash-pinned Python packages and the editable project, checks dependencies and runs npm ci for a fresh frontend. Package downloads may be required. It creates .env from .env.example only when absent. No system-wide packages are installed. Existing frontend dependencies without a matching setup stamp are preserved. To explicitly replace them from the lockfile:

```powershell
.\scripts\setup.ps1 --refresh-frontend
```

```sh
sh scripts/setup.sh --refresh-frontend
```

## Running and stopping

The foreground launcher checks ports 8000 and 5173, starts loopback-only services in mock mode, and verifies direct and proxied health. Open http://127.0.0.1:5173/. Press Ctrl+C in the launcher terminal to stop only its child processes.

The default launcher creates a unique temporary SQLite directory and prints its path. It retains the database after shutdown. Existing files require `--database PATH --allow-existing-database`. The backend may migrate or write that file. Never point experiments at an active database. Manual backend starts require `COLONY_ALLOW_EXISTING_DATABASE=true` to reopen an existing file.

Choose different ports when needed:

```powershell
.\.venv\Scripts\python.exe scripts/launch.py --backend-port 8001 --frontend-port 5174
```

```sh
.venv/bin/python scripts/launch.py --backend-port 8001 --frontend-port 5174
```

For a startup check that stops its own services after health verification, add `--smoke-test`. The same database retention rules apply.

The launcher forces mock and local-only settings even if .env selects a cloud provider. For deliberate provider selection, start the backend manually with the desired environment and an isolated database, following [provider guidance](LLM_PROVIDERS.md). Ollama requires a running loopback server and installed model. Groq and Gemini require explicit cloud consent, local-only disabled and a backend-only environment key. Never store keys in .env or frontend settings. Memory disclosure is a separate opt-in.

For example, to start a local Ollama backend on Windows after configuring a running model:

```powershell
$env:COLONY_MODE = 'ollama'
$env:COLONY_LLM_LOCAL_ONLY = 'true'
$env:COLONY_DATABASE_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("colony-" + [guid]::NewGuid().ToString('N') + ".sqlite3")
.\.venv\Scripts\python.exe -m uvicorn colony_zero.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

On Linux or macOS, use `export COLONY_MODE=ollama COLONY_LLM_LOCAL_ONLY=true`, set `COLONY_DATABASE_PATH` to a new isolated path, and run `.venv/bin/python -m uvicorn colony_zero.main:app --app-dir backend --host 127.0.0.1 --port 8000`. In a separate terminal run `npm.cmd run dev` on Windows or `npm run dev` on Unix from `frontend/`. Stop both with Ctrl+C. Configure cloud consent and the backend environment key only when intentionally using a cloud provider.

## Diagnostics and tests

```powershell
.\.venv\Scripts\python.exe scripts/doctor.py
.\.venv\Scripts\python.exe -m pytest
Set-Location frontend
npm.cmd test
npm.cmd run build
```

```sh
.venv/bin/python scripts/doctor.py
.venv/bin/python -m pytest
(cd frontend && npm test && npm run build)
```

See [troubleshooting](TROUBLESHOOTING.md) for common failures and [known limitations](KNOWN_LIMITATIONS.md) before using the prototype.
