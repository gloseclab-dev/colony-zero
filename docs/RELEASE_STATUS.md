# Release status

**Public release: NO-GO.** COLONY ZERO is an experimental prototype. This status remains in effect until the outstanding findings are reviewed and the release owner approves publication.

The [Windows and Ubuntu CI run](https://github.com/gloseclab-dev/colony-zero/actions/runs/50244310278) passed for commit `fff1d2f`. That result covers the checked commit only. Subsequent changes require a new CI run.

## Open findings

- The Milestone 05 acceptance process wrote to an existing backend/database. The historical database identity remains unconfirmed. The owner accepted documented residual risk for fresh isolated alpha preparation only. The incident remains OPEN. Preserve affected records and investigation reports. Do not inspect or delete an unknown database as part of release automation.
- Operator routes and WebSockets require a bearer credential in addition to loopback, Host and Origin checks. It grants full operator access. Search accepts a caller-supplied agent ID for that trusted operator. Bearer authorization does not establish Windows identity or cross-operator isolation.
- Automatic launcher validation depends on platform process shutdown behavior. Run the isolated smoke test on each supported platform. Existing manual services are never stopped by release checks.
- WebSocket recovery uses bounded reconnect, snapshot reconciliation and event replay. Automated recovery tests do not replace sustained browser interruption testing.
- The 3D laboratory is optional and experimental. Formal sustained target-hardware performance acceptance remains NO-GO. WebGL2 availability and performance vary.

## Release scope

The proposed alpha contains source, tests, lockfiles, safe configuration templates, documentation and reviewed screenshots listed in [the release manifest](../release-manifest.json). Historical reports and local artifacts are excluded pending privacy review. The manifest is a candidate inventory, not authorization to publish.

See [security model](SECURITY_MODEL.md) and [installation](INSTALLATION.md) for operational boundaries.
