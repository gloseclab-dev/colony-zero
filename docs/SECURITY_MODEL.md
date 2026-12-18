# Security model

COLONY ZERO is a local research prototype. Bind services to loopback and use fictional datasets only. Public release is NO-GO.

## Boundaries

- Agent capabilities are explicitly allowlisted in `config/policy.json`. Shell, arbitrary filesystem and network access, and external modification are denied.
- The shared gateway selects one provider, bounds requests and validates structured output. Provider output and historical memory are untrusted data.
- Mock and local-only mode are defaults. Cloud inference requires explicit provider consent and a backend environment credential. Private and collective memory disclosure require separate opt-ins.
- Governance and publication routes require a separate server-side `COLONY_MEMORY_REVIEW_TOKEN` in the `X-Colony-Reviewer-Token` header. Invalid or reused operator tokens are rejected as reviewer credentials. This bearer check does not establish Windows-user identity.
- Host, Origin, CORS and loopback checks protect the local browser boundary. All routes except health require a high-entropy `COLONY_OPERATOR_TOKEN` in `X-Colony-Operator-Token`. WebSockets require the same bearer credential through a subprotocol. Only the non-secret protocol name is selected.
- The operator credential grants full local dashboard access, including private records and controls. It does not establish Windows identity or isolate operators from one another.
- Startup reserves a fresh database file. Existing files require explicit opt-in. Preserve unknown databases and review their identity first.

## Operational guidance

Do not expose the API to a network or put real sensitive data in the prototype. Keep keys and tokens out of source, persistent browser storage, logs and SQLite. The dashboard holds the operator token in page memory only. A process with access to the backend environment or browser session can obtain it. This is not an OS security boundary.

The M05 unintended database write remains OPEN. The owner accepted the documented residual risk for fresh isolated alpha preparation only. Preserve affected records and investigation reports. See [release status](RELEASE_STATUS.md).
