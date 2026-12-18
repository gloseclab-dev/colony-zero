# Contributing

COLONY ZERO is an experimental local-first research prototype. Read the [security model](docs/SECURITY_MODEL.md) and [release status](docs/RELEASE_STATUS.md) before contributing.

1. Follow [installation](docs/INSTALLATION.md) with Python 3.13 and a supported Node.js version.
2. Use mock mode and a new temporary SQLite database. Never use an existing acceptance or production database for tests.
3. Run `python scripts/ci_tests.py -q`, then run `npm.cmd test`, `npm.cmd run typecheck` and `npm.cmd run build` from `frontend` on Windows. Use `npm` on Unix.
4. Run `python scripts/release_check.py --links` and update the release manifest for new public files.
5. Submit a focused change with tests and a description of security and compatibility impact.

Do not include credentials, databases, private logs or real security telemetry. Runtime agents must not gain arbitrary tools or external access. Cloud tests must use fixtures. Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

Public release and contribution processes are still being prepared. Maintainer review is required before changes are accepted.
