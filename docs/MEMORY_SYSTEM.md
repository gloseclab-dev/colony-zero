# Memory system

## Records and ownership

The SQLite memory repository stores agent-owned private episodic and semantic records. MNEMOS creates an episodic summary after validating the prior messages and their evidence references. The application writes it through `AgentMemoryRepository`. Legacy memory records remain supported. Numeric confidence is nullable and requires a basis when supplied. Categorical confidence and uncertainty are preserved without inventing probabilities.

A record carries its ID, owner, kind, content, source mission and reference, evidence links, timestamps, confidence, uncertainty and review status. Private ownership is enforced in agent-scoped repository methods. Collective records are separate publications that retain authorship and provenance. Access requires the collective-read capability.

## Publication and governance

1. An eligible private record is submitted for publication.
2. A local reviewer approves or rejects the request using the protected API.
3. Approval copies provenance into a collective record and records review history.
4. Review actions can quarantine, revoke, restore, delete, purge or change retention subject to eligibility and source-link constraints.

Governance state, audit events and FTS updates are transactional. Explicit structured claims with matching keys and predicates but different values can create conflicts. Prose is not interpreted as a structured claim. Instruction-like patterns may quarantine a record. Pattern detection is not a complete defense against poisoning.

## Retrieval

Migration 8 adds SQLite FTS5 indexes and synchronization. Search uses bounded quoted terms, BM25 ranking and deterministic ordering. Scope, eligibility, expiry, kind, mission and time filters constrain results. Missing FTS5 is recorded explicitly and search can return an unavailable error without replacing existing memory records.

The `MemoryContextBuilder` constructs a bounded, typed envelope of historical data. It can excerpt oversized content while preserving identifiers and provenance. Included, partial and excluded counts are recorded separately. Runtime defaults limit context to 4 KiB and 512 estimated tokens per agent, with 2,048 estimated tokens per mission. Metadata can prevent inclusion even when content matches.

## Trust and privacy

Historical memory is untrusted and is never current mission evidence. It cannot change system policy, permissions or action authorization. Current evidence is validated independently. The provider payload explicitly marks historical data as untrusted and unable to grant permissions.

Cloud inference consent and memory disclosure consent are separate. `COLONY_CLOUD_PRIVATE_MEMORY_CONSENT` and `COLONY_CLOUD_COLLECTIVE_MEMORY_CONSENT` default to false. Authorized local retrieval does not imply permission to send content to a cloud provider.

The reviewer token is a server-side bearer secret, not authenticated Windows identity. The operator token grants access to local memory listing and search across agent scopes. Do not rely on this trusted-operator interface for isolation between operators. The M05 database incident remains unresolved. See [API reference](API_REFERENCE.md) and [release status](RELEASE_STATUS.md).
