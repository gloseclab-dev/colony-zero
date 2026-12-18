# Step 07.6 — Release engineering

## Decision

**Public release NO-GO.** The release infrastructure is prepared for review. The Milestone 05 database incident, local API authorization limitations and formal Milestone 06 sustained-performance NO-GO remain open. No tag, commit, push, staging or publication was performed.

## Release readiness checklist

| Item | Status |
| --- | --- |
| Explicit file inventory | Prepared in [release-manifest.json](release-manifest.json) |
| Secret and Git history pattern checks | Locally passed for the candidate inventory and reachable history |
| Version metadata | Aligned to `0.1.0-alpha` and Python `0.1.0a0` |
| License and contribution documents | Apache 2.0 retained, policies and templates added |
| CI | Windows and Linux workflow prepared, remote execution unverified |
| Isolated launcher | Windows smoke passed after separating Vite cache directories |
| Local authorization | Review outstanding |
| M05 incident | Owner review outstanding |
| M06 sustained performance | Formal NO-GO |

## Inventory and changes

The current Git index contains only `.gitignore`, `LICENSE` and `README.md`. Most application files and lockfiles are untracked. The manifest enumerates the proposed source, tests, configuration templates, lockfiles, documentation, scripts and reviewed visual assets. It excludes local environments, databases, logs, acceptance workspaces, generated builds, historical root reports and the isolated acceptance Vite configuration. The report itself is included for review. The manifest does not stage files.

- Added the least-privilege [CI workflow](.github/workflows/ci.yml), [release checker](scripts/release_check.py), isolated [test runner](scripts/ci_tests.py), [launcher smoke test](scripts/ci_smoke.py) and regression tests.
- Added changelog, contribution, security and conduct policies, issue and PR templates, [release status](docs/RELEASE_STATUS.md) and [proposed release notes](docs/releases/v0.1.0-alpha.md).
- Aligned Python, frontend and API version metadata. Added the frontend typecheck command and an optional Vite cache directory for isolated smoke testing.
- Updated public documentation links to the release-status summary so the proposed distribution need not include historical reports with local identifiers.

Created files include `.github/workflows/ci.yml`, the issue and pull request templates, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `docs/RELEASE_STATUS.md`, `docs/releases/v0.1.0-alpha.md`, `release-manifest.json`, `scripts/release_check.py`, `scripts/ci_tests.py`, `scripts/ci_smoke.py`, `backend/tests/test_release_check.py`, `backend/tests/test_reconnection.py` and this report.

Modified files include `pyproject.toml`, `backend/colony_zero/main.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `README.md` and the architecture, 3D engine, memory, security and limitations documents under `docs/`.

## Security and dependency review

The release checker scans manifest files and, with `--history`, reachable Git blobs for common credential formats. It rejects sensitive paths and tracked files outside the manifest. It prints paths, never matched values. Pattern scanning is heuristic and does not establish the absence of every secret or private detail. Review the proposed distribution manually before any staging.

The Python lock uses hashes and exact versions. The frontend lock records integrity hashes for all 132 package entries. Local package metadata identifies MIT, Apache-2.0, BSD and MPL licenses, with ISC also present in npm dependencies. The `webgl-constants` lock entry lacks a license label, while its installed LICENSE identifies MIT. Review third-party notices and redistribution obligations before distributing bundled binaries. No vulnerability advisory feed or legal certification was performed.

Mock mode and local-only settings remain the defaults. CI removes provider credentials for backend tests and uses a temporary database. The local API still permits local operator reads and controls without a verified principal. Reviewer bearer authorization does not authenticate a Windows user. Cloud consent and separate memory-disclosure controls remain in place.

## Validation

Local Windows results are recorded below. GitHub Actions has not run remotely.

- Full backend suite — **196 passed**, one Starlette/httpx deprecation warning.
- Frontend suite — **37 passed**. TypeScript validation and production build — **PASS**.
- Vite reported a 959.53 kB lazy laboratory chunk, 259.90 kB gzip, above its warning threshold.
- `pip check` and `npm.cmd ls --depth=0` passed.
- Release manifest, relative links, credential patterns and reachable Git history — **PASS** for 193 candidate files. `git diff --check` passed for tracked changes, with a README line-ending advisory.
- After the full suite started, the test runner was tightened to discard inherited COLONY configuration and pin bundled fixture paths. The final runner passed the targeted release-check and reconnect tests — **3 passed**.
- The initial isolated launcher smoke hit Vite's existing project command lock. The smoke runner now uses a separate temporary Vite cache, random loopback ports and a temporary SQLite database. The retry passed direct and proxied health checks and stopped only launcher-owned children.
- Automated WebSocket coverage verifies reconnect resynchronization after missed lifecycle events and REST replay. Frontend tests cover deduplication, bounded gaps and reconnect backoff. Sustained browser interruption recovery was not independently tested in this step.
- No live cloud inference, existing database inspection or termination of pre-existing services was performed.

## Remaining blockers and scope

1. Obtain owner review of the unintended M05 write and preserve the affected records. The database identity and disposition remain unknown.
2. Define and enforce authenticated local operator and agent scope before claiming protection from hostile local processes. Review WebSocket authorization too.
3. Run the workflow on Windows and Linux from a reviewed clean checkout. Linux lockfile installation and remote runner shutdown remain unverified.
4. Retain the optional 3D lab and its WebGL fallback. Sustained target-hardware performance is still unaccepted. The build emits a large lazy 3D chunk warning.
5. Review the manifest, screenshot privacy and third-party notices before any release. Do not include local databases, logs or credentials.

The proposed alpha is source, tests, lockfiles, safe templates, documentation and selected screenshots. It carries no production-readiness claim. Step 07.7 has not started.
