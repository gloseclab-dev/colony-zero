# Security policy

COLONY ZERO is an experimental research prototype. No release is designated production supported. Use fictional datasets and bind services to loopback.

## Reporting

If the repository's private vulnerability reporting feature is available, use it to contact the maintainers. Otherwise contact the repository owner privately to arrange a secure channel. Do not post credentials, database records, exploit details or private logs in public issues. A response timeline has not been established.

## Boundaries

Mock and local-only mode are defaults. Cloud providers require explicit consent and backend credentials. Memory disclosure requires separate consent. Agents have default-deny permissions and cannot execute stored instructions.

Local Host/Origin checks do not authenticate local processes. An operator bearer token protects API and WebSocket access. Operator and reviewer tokens do not establish Windows identity. See [security model](docs/SECURITY_MODEL.md) and [release status](docs/RELEASE_STATUS.md) for unresolved issues.
