# Known limitations

COLONY ZERO remains an experimental prototype. Public release is NO-GO.

- The M05 unintended write to an existing database remains unresolved. The database identity and disposition require owner review.
- Operator bearer authorization protects API reads, controls and WebSockets, but grants full operator access and does not verify Windows identity. Reviewer authorization is separate.
- M06 sustained target-hardware performance remains formally NO-GO. The optional laboratory can be expensive and requires WebGL2. The 2D dashboard remains available.
- FTS5 depends on the Python SQLite build. Memory search reports unavailability when FTS5 is absent.
- Cloud providers require external credentials, eligibility and explicit consent. Usage, latency and cost depend on the provider. No automatic fallback is provided.
- The Python lock was generated on Windows. [Windows and Ubuntu CI](https://github.com/gloseclab-dev/colony-zero/actions/runs/50244310278) passed for `fff1d2f`. macOS and subsequent changes require separate verification. Platform-only optional Uvicorn extras are not resolved by setup.
- Clean-clone release validation and repository inventory review remain outstanding. Do not treat local test results as public-release approval.

See [security model](SECURITY_MODEL.md), [installation](INSTALLATION.md) and the [release status](RELEASE_STATUS.md).
