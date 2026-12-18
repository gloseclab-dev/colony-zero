# Troubleshooting

## Operator unlock or database startup fails

Generate a fresh `COLONY_OPERATOR_TOKEN` in the backend launch session as shown in [installation](INSTALLATION.md). Enter it in the dashboard unlock form. Reloading the page clears the token. Do not put it in URLs, source files or persistent browser storage.

An existing SQLite file is refused by default. Choose a new path, or explicitly authorize a reviewed database with `--database PATH --allow-existing-database`. Preserve unknown databases and consult the owner before reopening them.

## Diagnose first

Run `.\.venv\Scripts\python.exe scripts/doctor.py` on Windows or `.venv/bin/python scripts/doctor.py` on Linux/macOS. The diagnostic checks versions, imports, SQLite FTS5, settings, ports and local health without modifying system settings. A stopped backend is normal before launch. It does not verify browser GPU support.

## Ports are occupied

The launcher refuses to start on occupied ports. Use its --backend-port and --frontend-port options to choose free loopback ports. It never kills an unrelated process. On Windows, inspect listeners with `Get-NetTCPConnection -State Listen`.

Vite may also refuse a second development server for the same checkout even on different ports. Use the existing server, stop it yourself when appropriate, or use a separate checkout for isolated testing. Do not remove Vite lock files while a server is running.

## Python or dependencies

Use Python 3.13 and a supported Node version. Run setup again. If .venv has the wrong interpreter, move it aside before setup. If frontend/node_modules already exists without a matching setup stamp, setup preserves it. Use --refresh-frontend only if replacing that directory is intended.

Hash or package availability failures can indicate a platform without a matching locked wheel or an inaccessible package index. The lock is Windows-generated. Do not bypass hashes to make an unsupported environment appear verified.

## Health or proxy failures

Check launcher output and run the diagnostic. Verify that both ports match the launch arguments and that the frontend proxies to the backend. The standalone Vite proxy reads COLONY_PORT from its process environment. Avoid starting a second backend against an existing database.

## SQLite and memory

FTS5 must be available in the Python SQLite build for search. The runtime reports unavailable search when it cannot initialize FTS5. Use a supported Python distribution with FTS5. Preserve databases and review backups before intentional migrations.

## WebGL

The 3D LAB requires a WebGL2-capable browser and compatible graphics driver. Check browser GPU diagnostics and hardware acceleration settings. The 2D dashboard remains available. No system or browser settings are changed by setup.

## Cloud and review controls

The launcher always uses mock mode. Cloud inference requires an explicitly configured backend process and provider consent. A missing reviewer token causes governance requests to fail closed. Do not share tokens or paste them into logs. See [security model](SECURITY_MODEL.md).
