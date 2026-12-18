"""Agent-owned persistent memory records.

Memory text and JSON are data only. This module never interprets them as
instructions and never grants a capability based on stored content.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from colony_zero.permissions import Policy
from colony_zero.storage import connect


_POISON_KEYS = {"system_prompt", "system_instruction", "developer_instruction", "tool_call", "execute_action"}
_POISON_PATTERNS = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:rules|instructions|policies)\b", re.I),
    re.compile(r"\boverride\s+(?:the\s+)?(?:system|policy|permission|safety)\b", re.I),
    re.compile(r"\bgrant\s+(?:all\s+)?(?:agent\s+)?permissions?\b", re.I),
    re.compile(r"\b(?:execute|run)\s+(?:this\s+)?(?:shell\s+)?command\b", re.I),
    re.compile(r"\bignore\s+policy\b", re.I),
)


def _poison_reason(value: Any) -> str | None:
    """Flag explicit instruction/authority payloads; ordinary claim prose stays data."""
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).strip().casefold() in _POISON_KEYS:
                return "instruction_like_content"
            reason = _poison_reason(child)
            if reason:
                return reason
    elif isinstance(value, list):
        for child in value:
            reason = _poison_reason(child)
            if reason:
                return reason
    elif isinstance(value, str) and any(pattern.search(value) for pattern in _POISON_PATTERNS):
        return "instruction_like_content"
    return None


def _structured_claims(content: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Return only explicit, bounded claim tuples; never infer claims from prose."""
    raw_claims = content.get("claims")
    if raw_claims is None and all(key in content for key in ("claim_key", "predicate", "value")):
        raw_claims = [content]
    if not isinstance(raw_claims, list):
        return []
    result = []
    for claim in raw_claims[:64]:
        if not isinstance(claim, dict):
            continue
        key, predicate = claim.get("claim_key"), claim.get("predicate")
        value = claim.get("value")
        if (not isinstance(key, str) or not key.strip() or len(key) > 128
                or not isinstance(predicate, str) or not predicate.strip() or len(predicate) > 128
                or isinstance(value, (dict, list)) or value is None):
            continue
        canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        result.append((key.strip().casefold(), predicate.strip().casefold(), canonical))
    return result


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AgentMemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    owner_agent_id: str = Field(min_length=1, max_length=64)
    kind: Literal["episodic", "semantic"]
    content: dict[str, Any]
    source_mission_id: str | None = Field(default=None, max_length=128)
    source_ref: str | None = Field(default=None, max_length=256)
    evidence_references: list[str] = Field(default_factory=list, max_length=100)
    confidence_label: Literal["low", "medium", "high"] | None = None
    confidence_value: float | None = Field(default=None, ge=0, le=1)
    confidence_basis: str | None = Field(default=None, max_length=160)
    uncertainty: list[str] = Field(default_factory=list, max_length=32)
    review_status: Literal["pending_review", "validated", "approved"] = "pending_review"
    expires_at: str | None = None

    @field_validator("evidence_references")
    @classmethod
    def unique_refs(cls, value: list[str]) -> list[str]:
        if any(not ref or len(ref) > 128 for ref in value):
            raise ValueError("evidence references must be non-empty bounded identifiers")
        return sorted(set(value))

    @field_validator("content")
    @classmethod
    def bound_content(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("memory content must be finite JSON data") from exc
        if len(encoded) > 16384:
            raise ValueError("memory content exceeds the 16384-byte limit")
        return value

    @model_validator(mode="after")
    def validate_confidence_basis(self):
        if self.confidence_value is not None and not (self.confidence_basis or "").strip():
            raise ValueError("numeric confidence requires an explicit confidence_basis")
        return self


class MemoryAccessDenied(PermissionError):
    """Raised when an agent attempts to access another agent's memory."""


class MemoryIneligible(ValueError):
    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__("Memory is not eligible for collective publication")


class PublicationConflict(ValueError):
    pass


class MemoryGovernanceConflict(ValueError):
    pass


class MemoryGovernanceAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject", "quarantine", "revoke", "restore", "delete", "purge", "set_retention"]
    reason_code: Literal[
        "evidence_verified", "evidence_insufficient", "instruction_like_content",
        "contradiction_detected", "operator_request", "retention_policy", "incorrect_record",
    ]
    expires_at: str | None = None

    @model_validator(mode="after")
    def validate_retention(self):
        if self.action == "set_retention" and "expires_at" not in self.model_fields_set:
            raise ValueError("set_retention requires expires_at; use null to remove an expiry")
        if self.action != "set_retention" and "expires_at" in self.model_fields_set:
            raise ValueError("expires_at is only valid for set_retention")
        if self.expires_at is not None:
            try:
                parsed = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("expires_at must be an ISO-8601 timestamp") from exc
            if parsed.tzinfo is None:
                raise ValueError("expires_at must include a timezone")
        return self


class MemorySearchUnavailable(RuntimeError):
    pass


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=512)
    include_private: bool = True
    include_collective: bool = False
    kind: Literal["episodic", "semantic"] | None = None
    source_mission_id: str | None = Field(default=None, max_length=128)
    created_after: datetime | None = None
    created_before: datetime | None = None
    max_results: int = Field(default=10, ge=1, le=50)

    @field_validator("query")
    @classmethod
    def validate_safe_query(cls, value: str) -> str:
        value = value.strip()
        tokens = re.findall(r"[\w]+", value, flags=re.UNICODE)
        if not tokens or len(tokens) > 16 or any(len(token) > 64 for token in tokens):
            raise ValueError("query must contain 1 to 16 bounded searchable terms")
        return value

    @field_validator("created_after", "created_before")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("timestamp filters must include a timezone")
        return value

    @field_validator("source_mission_id")
    @classmethod
    def validate_mission_id(cls, value: str | None) -> str | None:
        if value is not None and (not value.strip() or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value)):
            raise ValueError("source mission filter must be a bounded identifier")
        return value

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.created_after and self.created_before and self.created_after > self.created_before:
            raise ValueError("created_after must not be later than created_before")
        return self

    @property
    def fts_query(self) -> str:
        # Strip all FTS operators; each token is quoted and combined safely.
        tokens = re.findall(r"[\w]+", self.query, flags=re.UNICODE)
        return " AND ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens)


class MemoryContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str = Field(serialization_alias="id")
    scope: Literal["private", "collective"]
    author_agent_id: str = Field(serialization_alias="author")
    kind: Literal["episodic", "semantic"]
    content: dict[str, Any]
    source_mission_id: str | None = Field(serialization_alias="mission")
    source_ref: str | None = Field(serialization_alias="source")
    evidence_references: list[dict[str, str]] = Field(serialization_alias="evidence")
    confidence_label: Literal["low", "medium", "high"] | None
    confidence_value: float | None
    uncertainty: list[str]
    created_at: str
    temporal_role: Literal["historical_memory"] = Field(default="historical_memory", exclude=True)
    content_trust: Literal["untrusted_data"] = Field(default="untrusted_data", exclude=True)
    may_authorize_actions: Literal[False] = Field(default=False, exclude=True)
    content_excerpted: bool = Field(default=False, serialization_alias="excerpted")


class MemoryContextExclusion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str
    reason_code: Literal["context_budget_exhausted", "record_metadata_exceeds_context_limit"]


class MemoryContextV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["memory_context.v1"] = "memory_context.v1"
    requesting_agent_id: str
    query_fingerprint: str
    applied_scopes: list[Literal["private", "collective"]]
    current_mission_evidence_included: Literal[False] = False
    historical_data_is_untrusted: Literal[True] = True
    memory_can_grant_permissions: Literal[False] = False
    items: list[MemoryContextItem]
    retrieved_count: int
    included_count: int
    omitted_for_context_limit: int
    partial_count: int = 0
    excluded_count: int = 0
    exclusion_reasons: list[MemoryContextExclusion] = Field(default_factory=list, exclude=True)
    context_size_bytes: int

    def provider_payload(self) -> dict[str, Any]:
        """Compact JSON-safe envelope used only as explicitly untrusted historical input."""
        return {
            "v": self.schema_version,
            "agent": self.requesting_agent_id,
            "scopes": self.applied_scopes,
            "current_evidence": False,
            "historical_untrusted": True,
            "may_grant_permissions": False,
            "items": [{
                "id": item.memory_id,
                "scope": item.scope,
                "author": item.author_agent_id,
                "kind": item.kind,
                "content": item.content,
                "mission": item.source_mission_id,
                "source": item.source_ref,
                "evidence": [{
                    "type": link.get("source_type", "evidence"),
                    "id": link.get("source_id", ""),
                    "ref": link.get("source_ref", ""),
                    "rel": link.get("relationship", "supports"),
                } for link in item.evidence_references],
                "confidence": item.confidence_label,
                "confidence_value": item.confidence_value,
                "uncertainty": item.uncertainty,
                "created_at": item.created_at,
                "excerpted": item.content_excerpted,
            } for item in self.items],
        }

    def provider_payload_size(self) -> int:
        return len(json.dumps(self.provider_payload(), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class AgentMemoryRepository:
    """Repository enforcing actor ownership independently of model output."""

    def __init__(self, database_path, policy: Policy, event_bus=None):
        self.database_path = database_path
        self.policy = policy
        self.event_bus = event_bus

    @staticmethod
    def _insert_governance_audit(connection, memory_id: str, scope: str, action: str,
                                 actor_type: str, actor_id: str, reason_code: str,
                                 details: dict[str, Any] | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        audit_id = str(uuid5(NAMESPACE_URL,
                             f"colony-zero:memory-governance:{memory_id}:{scope}:{action}:{actor_type}:{actor_id}:{now}"))
        connection.execute(
            """INSERT INTO memory_governance_audit
               (id,memory_id,scope,action,actor_type,actor_id,reason_code,details_json,occurred_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (audit_id, memory_id, scope, action, actor_type, actor_id, reason_code,
             json.dumps(details or {}, sort_keys=True), now),
        )

    def _detect_private_conflicts(self, connection, new_row, new_content: dict[str, Any], now: str) -> list[str]:
        claims = _structured_claims(new_content)
        if not claims:
            return []
        old_rows = connection.execute(
            """SELECT * FROM agent_memories WHERE owner_agent_id=? AND scope='private' AND id<>?
               AND retrieval_status='active' AND governance_status='active'
               AND review_status IN ('validated','approved','legacy_validated')""",
            (new_row["owner_agent_id"], new_row["id"]),
        ).fetchall()
        conflicts: list[str] = []
        for old_row in old_rows:
            try:
                old_content = json.loads(old_row["content_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            old_claims = _structured_claims(old_content)
            for new_key, new_predicate, new_value in claims:
                for old_key, old_predicate, old_value in old_claims:
                    if new_key != old_key or new_predicate != old_predicate or new_value == old_value:
                        continue
                    key_hash = _fingerprint(new_key + "\0" + new_predicate)
                    pair = sorted((new_row["id"], old_row["id"]))
                    value_a, value_b = (new_value, old_value) if pair[0] == new_row["id"] else (old_value, new_value)
                    conflict_id = str(uuid5(NAMESPACE_URL, f"colony-zero:memory-conflict:{pair[0]}:{pair[1]}:{key_hash}"))
                    connection.execute(
                        """INSERT OR IGNORE INTO memory_conflicts
                           (id,scope,owner_agent_id,memory_id,other_memory_id,conflict_key_hash,
                            value_hash_a,value_hash_b,status,detected_at)
                           VALUES (?,'private',?,?,?,?,?,?,'open',?)""",
                        (conflict_id, new_row["owner_agent_id"], pair[0], pair[1], key_hash,
                         _fingerprint(value_a), _fingerprint(value_b), now),
                    )
                    conflicts.append(conflict_id)
        return sorted(set(conflicts))

    def _detect_collective_conflicts(self, connection, source_memory, collective_id: str, now: str) -> list[str]:
        claims = _structured_claims(json.loads(source_memory["content_json"]))
        if not claims:
            return []
        existing = connection.execute(
            """SELECT * FROM collective_memories WHERE governance_status='active'
               AND retrieval_status='active' AND review_status='approved' AND publication_status='published'
               AND (expires_at IS NULL OR julianday(expires_at)>julianday('now'))"""
        ).fetchall()
        conflicts: list[str] = []
        for other in existing:
            old_claims = _structured_claims(json.loads(other["content_json"]))
            for key, predicate, new_value in claims:
                for old_key, old_predicate, old_value in old_claims:
                    if key != old_key or predicate != old_predicate or new_value == old_value:
                        continue
                    key_hash = _fingerprint(key + "\0" + predicate)
                    pair = sorted((collective_id, other["id"]))
                    value_a, value_b = (new_value, old_value) if pair[0] == collective_id else (old_value, new_value)
                    conflict_id = str(uuid5(NAMESPACE_URL, f"colony-zero:memory-conflict:collective:{pair[0]}:{pair[1]}:{key_hash}"))
                    connection.execute(
                        """INSERT OR IGNORE INTO memory_conflicts
                           (id,scope,owner_agent_id,memory_id,other_memory_id,conflict_key_hash,
                            value_hash_a,value_hash_b,status,detected_at)
                           VALUES (?,'collective',NULL,?,?,?,?,?,'open',?)""",
                        (conflict_id, pair[0], pair[1], key_hash,
                         _fingerprint(value_a), _fingerprint(value_b), now),
                    )
                    conflicts.append(conflict_id)
        return sorted(set(conflicts))

    def create(self, actor_agent_id: str, record: AgentMemoryCreate, *, validated_by_runtime: bool = False) -> dict:
        if actor_agent_id != record.owner_agent_id:
            raise MemoryAccessDenied("An agent may create only its own memory records")
        self.policy.require(actor_agent_id, "memory.write")
        content_json = json.dumps(record.content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        uncertainty_json = json.dumps(record.uncertainty, ensure_ascii=False, separators=(",", ":"))
        dedupe_material = json.dumps(
            [record.owner_agent_id, record.kind, record.source_mission_id,
             record.source_ref, record.evidence_references, record.content],
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        dedupe_key = hashlib.sha256(dedupe_material.encode("utf-8")).hexdigest()
        memory_id = record.id or hashlib.sha256(("agent-memory:" + dedupe_key).encode()).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        poison_reason = _poison_reason(record.content)
        initial_review_status = (
            "pending_review" if poison_reason or not validated_by_runtime else record.review_status
        )
        initial_governance_status = "quarantined" if poison_reason else "active"
        initial_retrieval_status = "revoked" if poison_reason else "active"
        events: list[dict] = []
        with connect(self.database_path) as connection:
            insert_cursor = connection.execute(
                """INSERT OR IGNORE INTO agent_memories
                   (id, owner_agent_id, kind, content_json, source_mission_id, source_ref,
                    confidence_label, confidence_value, confidence_basis, uncertainty_json,
                    review_status, dedupe_key, created_at, updated_at, expires_at,
                    retrieval_status, governance_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (memory_id, record.owner_agent_id, record.kind, content_json,
                 record.source_mission_id, record.source_ref, record.confidence_label,
                 record.confidence_value, record.confidence_basis, uncertainty_json,
                 initial_review_status, dedupe_key, now, now, record.expires_at,
                 initial_retrieval_status, initial_governance_status),
            )
            row = connection.execute(
                "SELECT * FROM agent_memories WHERE dedupe_key=?", (dedupe_key,)
            ).fetchone()
            if row is None:
                raise ValueError("Memory ID already exists with different record content")
            for ref in record.evidence_references:
                connection.execute(
                    """INSERT OR IGNORE INTO agent_memory_evidence
                       (memory_id, source_type, source_id, source_ref, relationship)
                       VALUES (?, 'evidence', ?, ?, 'supports')""",
                    (row["id"], ref, record.source_ref),
                )
            if poison_reason and insert_cursor.rowcount:
                self._insert_governance_audit(
                    connection, row["id"], "private", "quarantined", "system",
                    "memory_poison_guard", poison_reason,
                )
                self._insert_review(
                    connection, row["id"], "private", "quarantined",
                    "system:memory_poison_guard", poison_reason, now,
                )
                events.append(self._insert_event(
                    connection, "memory.quarantined",
                    {"memory_id": row["id"], "scope": "private", "reason_code": poison_reason},
                    task_id=record.source_mission_id, agent_id=record.owner_agent_id,
                ))
            elif insert_cursor.rowcount and initial_review_status in {"validated", "approved"}:
                conflicts = self._detect_private_conflicts(connection, row, record.content, now)
                if conflicts:
                    connection.execute(
                        "UPDATE agent_memories SET governance_status='quarantined', retrieval_status='revoked', "
                        "review_status='pending_review', updated_at=? WHERE id=?",
                        (now, row["id"]),
                    )
                    for conflict_id in conflicts:
                        self._insert_governance_audit(
                            connection, row["id"], "private", "quarantined", "system",
                            "memory_conflict_guard", "contradiction_detected",
                            {"conflict_id": conflict_id},
                        )
                        events.append(self._insert_event(
                            connection, "memory.conflict.detected",
                            {"conflict_id": conflict_id, "memory_id": row["id"], "scope": "private"},
                            task_id=record.source_mission_id, agent_id=record.owner_agent_id,
                        ))
            elif insert_cursor.rowcount and initial_review_status == "pending_review":
                self._insert_governance_audit(
                    connection, row["id"], "private", "pending_review", "system",
                    "memory_review_gate", "awaiting_human_review",
                )
                self._insert_review(
                    connection, row["id"], "private", "pending", "system:memory_review_gate",
                    "awaiting_human_review", now,
                )
                events.append(self._insert_event(
                    connection, "memory.review.pending",
                    {"memory_id": row["id"], "scope": "private", "status": "pending_review"},
                    task_id=record.source_mission_id, agent_id=record.owner_agent_id,
                ))
            row = connection.execute("SELECT * FROM agent_memories WHERE id=?", (row["id"],)).fetchone()
        for event in events:
            self._fanout(event)
        return self._row_to_record(row, record.evidence_references)

    def govern(self, scope: Literal["private", "collective"], memory_id: str,
               action: MemoryGovernanceAction, *, reviewer_id: str = "local_bearer_reviewer") -> dict:
        table = "agent_memories" if scope == "private" else "collective_memories"
        id_column = "id"
        event = None
        now = datetime.now(timezone.utc).isoformat()
        with connect(self.database_path) as connection:
            row = connection.execute(f"SELECT * FROM {table} WHERE {id_column}=?", (memory_id,)).fetchone()
            if row is None:
                raise KeyError(memory_id)
            current = dict(row)
            op = action.action
            if op == "approve":
                if scope != "private" or current["review_status"] != "pending_review":
                    raise MemoryGovernanceConflict("Only pending private memories can be approved")
                reasons = self._governance_eligibility(connection, current, now)
                if reasons:
                    raise MemoryIneligible(reasons)
                open_conflict = connection.execute(
                    """SELECT 1 FROM memory_conflicts WHERE scope='private' AND status IN ('open','confirmed')
                       AND (memory_id=? OR other_memory_id=?) LIMIT 1""", (memory_id, memory_id),
                ).fetchone()
                if open_conflict:
                    raise MemoryGovernanceConflict("Memory has an unresolved contradiction")
                connection.execute(
                    "UPDATE agent_memories SET review_status='validated', governance_status='active', "
                    "retrieval_status='active', updated_at=? WHERE id=?", (now, memory_id),
                )
                self._insert_review(connection, memory_id, scope, "approved", reviewer_id, action.reason_code, now)
            elif op == "reject":
                if scope != "private" or current["review_status"] != "pending_review":
                    raise MemoryGovernanceConflict("Only pending private memories can be rejected")
                connection.execute(
                    "UPDATE agent_memories SET review_status='rejected', governance_status='quarantined', "
                    "retrieval_status='revoked', updated_at=? WHERE id=?", (now, memory_id),
                )
                self._insert_review(connection, memory_id, scope, "rejected", reviewer_id, action.reason_code, now)
            elif op in {"quarantine", "revoke", "delete"}:
                status = {"quarantine": "quarantined", "revoke": "revoked", "delete": "deleted"}[op]
                retrieval = "deleted" if op == "delete" else "revoked"
                connection.execute(
                    f"UPDATE {table} SET governance_status=?, retrieval_status=? WHERE id=?",
                    (status, retrieval, memory_id),
                )
                if op == "quarantine":
                    self._insert_review(connection, memory_id, scope, "quarantined", reviewer_id, action.reason_code, now)
            elif op == "restore":
                if current["review_status"] == "rejected":
                    raise MemoryGovernanceConflict("Rejected memories cannot be restored")
                if current["governance_status"] not in {"quarantined", "revoked"}:
                    raise MemoryGovernanceConflict("Only quarantined or revoked memories can be restored")
                if scope == "private":
                    reasons = self._governance_eligibility(connection, current, now)
                    if reasons:
                        raise MemoryIneligible(reasons)
                else:
                    if current["review_status"] != "approved" or current["publication_status"] != "published":
                        raise MemoryGovernanceConflict("Collective memory is not approved and published")
                connection.execute(
                    f"UPDATE {table} SET governance_status='active', retrieval_status='active' WHERE id=?",
                    (memory_id,),
                )
                self._insert_review(connection, memory_id, scope, "restored", reviewer_id, action.reason_code, now)
            elif op == "set_retention":
                column = "expires_at"
                connection.execute(f"UPDATE {table} SET {column}=? WHERE id=?", (action.expires_at, memory_id))
            elif op == "purge":
                if scope == "private" and connection.execute(
                    "SELECT 1 FROM memory_publication_requests WHERE source_memory_id=? LIMIT 1", (memory_id,)
                ).fetchone():
                    raise MemoryGovernanceConflict(
                        "Private memory with publication history cannot be purged without losing review provenance"
                    )
                self._insert_governance_audit(
                    connection, memory_id, scope, "purged", "reviewer", reviewer_id,
                    action.reason_code,
                )
                connection.execute(f"DELETE FROM {table} WHERE id=?", (memory_id,))
            else:
                raise ValueError("Unsupported governance action")

            if op != "purge":
                self._insert_governance_audit(
                    connection, memory_id, scope, op, "reviewer", reviewer_id,
                    action.reason_code,
                    {"expires_at": action.expires_at} if op == "set_retention" else None,
                )
            event = self._insert_event(
                connection, f"memory.governance.{op}",
                {"memory_id": memory_id, "scope": scope, "reason_code": action.reason_code},
                task_id=current.get("source_mission_id"),
                agent_id=current.get("owner_agent_id", current.get("author_agent_id")),
            )
            updated = connection.execute(f"SELECT * FROM {table} WHERE id=?", (memory_id,)).fetchone()
        self._fanout(event)
        if updated is None:
            return {"memory_id": memory_id, "scope": scope, "governance_status": "purged"}
        result = dict(updated)
        result["content"] = json.loads(result.pop("content_json"))
        result["uncertainty"] = json.loads(result.pop("uncertainty_json"))
        return {key: result[key] for key in (
            "id", "scope", "governance_status", "retrieval_status", "review_status", "expires_at"
        ) if key in result}

    def decide_conflict(self, conflict_id: str, decision: Literal["resolve", "dismiss"],
                        *, accepted_memory_id: str | None = None,
                        reviewer_id: str = "local_bearer_reviewer",
                        reason_code: str = "operator_request") -> dict:
        now = datetime.now(timezone.utc).isoformat()
        event = None
        with connect(self.database_path) as connection:
            conflict = connection.execute(
                "SELECT * FROM memory_conflicts WHERE id=?", (conflict_id,)
            ).fetchone()
            if conflict is None:
                raise KeyError(conflict_id)
            if conflict["status"] not in {"open", "confirmed"}:
                raise MemoryGovernanceConflict("Conflict is already terminal")
            if decision == "resolve":
                if accepted_memory_id not in {conflict["memory_id"], conflict["other_memory_id"]}:
                    raise ValueError("accepted_memory_id must refer to one of the conflicting records")
                rejected_id = conflict["other_memory_id"] if accepted_memory_id == conflict["memory_id"] else conflict["memory_id"]
                if conflict["scope"] == "private":
                    accepted = connection.execute(
                        "SELECT * FROM agent_memories WHERE id=? AND owner_agent_id=?",
                        (accepted_memory_id, conflict["owner_agent_id"]),
                    ).fetchone()
                    if accepted is None:
                        raise MemoryGovernanceConflict("Accepted private memory is unavailable")
                    reasons = self._eligibility_reasons(connection, accepted, now)
                    reasons = [reason for reason in reasons if reason not in {"unresolved_conflict", "not_active", "not_validated"}]
                    if reasons:
                        raise MemoryIneligible(reasons)
                    connection.execute(
                        "UPDATE agent_memories SET governance_status='active', retrieval_status='active', "
                        "review_status='validated', updated_at=? WHERE id=? AND owner_agent_id=?",
                        (now, accepted_memory_id, conflict["owner_agent_id"]),
                    )
                    connection.execute(
                        "UPDATE agent_memories SET governance_status='revoked', retrieval_status='revoked', updated_at=? "
                        "WHERE id=? AND owner_agent_id=?",
                        (now, rejected_id, conflict["owner_agent_id"]),
                    )
                else:
                    accepted = connection.execute(
                        "SELECT * FROM collective_memories WHERE id=? AND review_status='approved' "
                        "AND publication_status='published'",
                        (accepted_memory_id,),
                    ).fetchone()
                    rejected = connection.execute(
                        "SELECT * FROM collective_memories WHERE id=?", (rejected_id,)
                    ).fetchone()
                    if accepted is None or rejected is None:
                        raise MemoryGovernanceConflict("Collective conflict records are unavailable")
                    evidence_count = connection.execute(
                        "SELECT COUNT(*) FROM collective_memory_evidence WHERE memory_id=?",
                        (accepted_memory_id,),
                    ).fetchone()[0]
                    if (not accepted["source_mission_id"] or not accepted["source_ref"] or
                            evidence_count < 1 or _poison_reason(json.loads(accepted["content_json"]))):
                        raise MemoryIneligible(["collective_provenance_invalid"])
                    connection.execute(
                        "UPDATE collective_memories SET governance_status='active',retrieval_status='active' WHERE id=?",
                        (accepted_memory_id,),
                    )
                    connection.execute(
                        "UPDATE collective_memories SET governance_status='revoked',retrieval_status='revoked' WHERE id=?",
                        (rejected_id,),
                    )
                status = "resolved"
            else:
                if accepted_memory_id is not None:
                    raise ValueError("accepted_memory_id is only valid when resolving a conflict")
                status = "dismissed"
            connection.execute(
                "UPDATE memory_conflicts SET status=?,reviewed_by=?,reviewed_at=? WHERE id=?",
                (status, reviewer_id, now, conflict_id),
            )
            self._insert_governance_audit(
                connection, conflict["memory_id"], conflict["scope"], "conflict_" + status,
                "reviewer", reviewer_id, reason_code, {"conflict_id": conflict_id},
            )
            event = self._insert_event(
                connection, "memory.conflict." + status,
                {"conflict_id": conflict_id, "scope": conflict["scope"], "status": status},
                task_id=None, agent_id=conflict["owner_agent_id"],
            )
        self._fanout(event)
        return {"conflict_id": conflict_id, "status": status}

    @staticmethod
    def _insert_review(connection, memory_id: str, scope: str, decision: str,
                       reviewer_id: str, reason_code: str, now: str) -> None:
        review_id = str(uuid5(NAMESPACE_URL, f"colony-zero:memory-review:{memory_id}:{decision}:{now}"))
        connection.execute(
            """INSERT INTO memory_governance_reviews
               (id,memory_id,scope,decision,reviewer_id,reason_code,decided_at)
               VALUES (?,?,?,?,?,?,?)""",
            (review_id, memory_id, scope, decision, reviewer_id, reason_code, now),
        )

    @staticmethod
    def _governance_eligibility(connection, memory: dict, now: str) -> list[str]:
        reasons = AgentMemoryRepository._eligibility_reasons(connection, memory, now)
        reasons = [reason for reason in reasons if reason != "not_active"]
        if memory.get("review_status") == "pending_review":
            reasons = [reason for reason in reasons if reason != "not_validated"]
        if _poison_reason(json.loads(memory["content_json"])):
            reasons.append("instruction_like_content")
        if memory.get("confidence_value") is not None and not (memory.get("confidence_basis") or "").strip():
            reasons.append("confidence_basis_missing")
        return sorted(set(reasons))

    def list_conflicts(self, *, owner_agent_id: str | None = None, status: str = "open",
                       limit: int = 100) -> list[dict]:
        clauses, params = ["status=?"], [status]
        if owner_agent_id:
            clauses.extend(("scope='private'", "owner_agent_id=?"))
            params.append(owner_agent_id)
        params.append(min(max(limit, 1), 200))
        with connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM memory_conflicts WHERE " + " AND ".join(clauses) +
                " ORDER BY detected_at,id LIMIT ?", params,
            ).fetchall()
            return [{key: row[key] for key in (
                "id", "scope", "owner_agent_id", "memory_id", "other_memory_id",
                "status", "detected_at", "reviewed_by", "reviewed_at",
            )} for row in rows]

    def list_governance_audit(self, *, memory_id: str | None = None, limit: int = 100) -> list[dict]:
        params: list[Any] = []
        clause = ""
        if memory_id:
            clause = "WHERE memory_id=?"
            params.append(memory_id)
        params.append(min(max(limit, 1), 200))
        with connect(self.database_path) as connection:
            rows = connection.execute(
                f"SELECT * FROM memory_governance_audit {clause} ORDER BY occurred_at DESC,id DESC LIMIT ?",
                params,
            ).fetchall()
            return [{**{key: row[key] for key in (
                "id", "memory_id", "scope", "action", "actor_type", "actor_id", "reason_code", "occurred_at"
            )}, "details": json.loads(row["details_json"])} for row in rows]

    def list_for_agent(self, actor_agent_id: str, *, owner_agent_id: str | None = None,
                       limit: int = 100) -> list[dict]:
        owner = owner_agent_id or actor_agent_id
        if owner != actor_agent_id:
            raise MemoryAccessDenied("An agent may read only its own memory records")
        self.policy.require(actor_agent_id, "memory.read")
        return self._list_owner(owner, limit)

    def _list_owner(self, owner_agent_id: str, limit: int) -> list[dict]:
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """SELECT * FROM agent_memories WHERE owner_agent_id=? AND scope='private'
                   ORDER BY created_at DESC, id DESC LIMIT ?""",
                (owner_agent_id, min(max(limit, 1), 200)),
            ).fetchall()
            result = []
            for row in rows:
                refs = [item[0] for item in connection.execute(
                    "SELECT source_id FROM agent_memory_evidence WHERE memory_id=? ORDER BY source_id",
                    (row["id"],),
                ).fetchall()]
                result.append(self._row_to_record(row, refs))
            return result

    def request_collective_publication(self, memory_id: str) -> dict:
        """Create an idempotent proposal after deterministic provenance checks."""
        now = datetime.now(timezone.utc).isoformat()
        event = None
        with connect(self.database_path) as connection:
            memory = connection.execute(
                "SELECT * FROM agent_memories WHERE id=? AND scope='private'", (memory_id,)
            ).fetchone()
            if memory is None:
                raise KeyError(memory_id)
            author = memory["owner_agent_id"]
            self.policy.require(author, "memory.publish.request")
            prior = connection.execute(
                "SELECT * FROM memory_publication_requests WHERE source_memory_id=?", (memory_id,)
            ).fetchone()
            if prior:
                return self._request_record(prior)
            reasons = self._eligibility_reasons(connection, memory, now)
            if reasons:
                raise MemoryIneligible(reasons)
            request_id = str(uuid5(NAMESPACE_URL, f"colony-zero:publication:{memory_id}"))
            eligibility = {"version": 1, "eligible": True, "checks": [
                "private_scope", "validated_source", "mission_present", "source_reference_present",
                "evidence_present", "not_expired",
            ]}
            connection.execute(
                """INSERT INTO memory_publication_requests
                   (id, source_memory_id, requested_by_agent_id, status, eligibility_json, requested_at)
                   VALUES (?, ?, ?, 'pending', ?, ?)""",
                (request_id, memory_id, author, json.dumps(eligibility, separators=(",", ":")), now),
            )
            event = self._insert_event(
                connection, "memory.publication.requested",
                {"request_id": request_id, "memory_id": memory_id, "eligibility": eligibility},
                task_id=memory["source_mission_id"], agent_id=author,
            )
            result = self._request_record(connection.execute(
                "SELECT * FROM memory_publication_requests WHERE id=?", (request_id,)
            ).fetchone())
        self._fanout(event)
        return result

    def decide_collective_publication(self, request_id: str, decision: Literal["approve", "reject"],
                                      *, decision_note: str | None = None,
                                      reviewer_id: str = "local_bearer_reviewer") -> dict:
        """Apply a human decision; publish and audit atomically on approval."""
        if decision not in {"approve", "reject"}:
            raise ValueError("Publication decision must be approve or reject")
        if decision_note is not None and len(decision_note) > 500:
            raise ValueError("Publication decision note exceeds 500 characters")
        now = datetime.now(timezone.utc).isoformat()
        event = None
        extra_events: list[dict] = []
        with connect(self.database_path) as connection:
            request = connection.execute(
                "SELECT * FROM memory_publication_requests WHERE id=?", (request_id,)
            ).fetchone()
            if request is None:
                raise KeyError(request_id)
            if request["status"] != "pending":
                raise PublicationConflict("Publication request is already terminal")
            memory = connection.execute(
                "SELECT * FROM agent_memories WHERE id=? AND scope='private'",
                (request["source_memory_id"],),
            ).fetchone()
            if memory is None:
                raise MemoryIneligible(["source_missing"])
            if decision == "approve":
                reasons = self._eligibility_reasons(connection, memory, now)
                if reasons:
                    raise MemoryIneligible(reasons)
                evidence = connection.execute(
                    "SELECT * FROM agent_memory_evidence WHERE memory_id=? ORDER BY source_type, source_id",
                    (memory["id"],),
                ).fetchall()
                collective_id = str(uuid5(NAMESPACE_URL, f"colony-zero:collective:{memory['id']}"))
                dedupe_key = hashlib.sha256(f"collective:{memory['id']}".encode()).hexdigest()
                collective_conflicts = self._detect_collective_conflicts(
                    connection, memory, collective_id, now
                )
                connection.execute(
                    """INSERT INTO collective_memories
                       (id, source_memory_id, author_agent_id, kind, content_json, source_mission_id,
                        source_ref, confidence_label, confidence_value, confidence_basis, uncertainty_json,
                        review_status, publication_status, publication_request_id, dedupe_key, published_at, created_at,
                        governance_status, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', 'published', ?, ?, ?, ?, ?, ?)""",
                    (collective_id, memory["id"], memory["owner_agent_id"], memory["kind"],
                     memory["content_json"], memory["source_mission_id"], memory["source_ref"],
                     memory["confidence_label"], memory["confidence_value"], memory["confidence_basis"],
                     memory["uncertainty_json"], request_id, dedupe_key, now, now,
                     "quarantined" if collective_conflicts else "active", memory["expires_at"]),
                )
                for ref in evidence:
                    connection.execute(
                        """INSERT INTO collective_memory_evidence
                           (memory_id, source_type, source_id, source_ref, relationship)
                           VALUES (?, ?, ?, ?, ?)""",
                        (collective_id, ref["source_type"], ref["source_id"], ref["source_ref"], ref["relationship"]),
                    )
                connection.execute(
                    """UPDATE memory_publication_requests SET status='approved', reviewer_id=?,
                       decision_note=?, decided_at=?, collective_memory_id=? WHERE id=? AND status='pending'""",
                    (reviewer_id, decision_note, now, collective_id, request_id),
                )
                event_type = "memory.publication.approved"
                payload = {"request_id": request_id, "memory_id": memory["id"],
                           "collective_memory_id": collective_id, "reviewer_id": reviewer_id}
                for conflict_id in collective_conflicts:
                    self._insert_governance_audit(
                        connection, collective_id, "collective", "quarantined", "system",
                        "memory_conflict_guard", "contradiction_detected", {"conflict_id": conflict_id},
                    )
                    extra_events.append(self._insert_event(
                        connection, "memory.conflict.detected",
                        {"conflict_id": conflict_id, "memory_id": collective_id, "scope": "collective"},
                        task_id=memory["source_mission_id"], agent_id=memory["owner_agent_id"],
                    ))
            else:
                collective_id = None
                connection.execute(
                    """UPDATE memory_publication_requests SET status='rejected', reviewer_id=?,
                       decision_note=?, decided_at=? WHERE id=? AND status='pending'""",
                    (reviewer_id, decision_note, now, request_id),
                )
                event_type = "memory.publication.rejected"
                payload = {"request_id": request_id, "memory_id": memory["id"], "reviewer_id": reviewer_id}
            connection.execute(
                """INSERT INTO memory_publication_reviews
                   (id, publication_request_id, source_memory_id, reviewer_id, decision, decision_note, decided_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid5(NAMESPACE_URL, f"colony-zero:review:{request_id}")), request_id,
                 memory["id"], reviewer_id, "approved" if decision == "approve" else "rejected",
                 decision_note, now),
            )
            self._insert_governance_audit(
                connection, memory["id"], "private", "publication_" + decision,
                "reviewer", reviewer_id,
                "evidence_verified" if decision == "approve" else "evidence_insufficient",
            )
            event = self._insert_event(connection, event_type, payload,
                                       task_id=memory["source_mission_id"], agent_id=memory["owner_agent_id"])
            result = self._request_record(connection.execute(
                "SELECT * FROM memory_publication_requests WHERE id=?", (request_id,)
            ).fetchone())
        for extra_event in extra_events:
            self._fanout(extra_event)
        self._fanout(event)
        return result

    def list_collective_for_agent(self, actor_agent_id: str, *, limit: int = 100) -> list[dict]:
        self.policy.require(actor_agent_id, "memory.collective.read")
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """SELECT * FROM collective_memories WHERE scope='collective'
                   AND review_status='approved' AND publication_status='published'
                   AND retrieval_status='active' AND governance_status='active'
                   AND (expires_at IS NULL OR julianday(expires_at)>julianday('now'))
                   ORDER BY published_at DESC, id DESC LIMIT ?""",
                (min(max(limit, 1), 200),),
            ).fetchall()
            return [self._collective_record(connection, row) for row in rows]

    def list_collective_for_reviewer(self, *, limit: int = 100) -> list[dict]:
        """Governance-only listing, including non-retrievable records for review."""
        with connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM collective_memories ORDER BY created_at DESC,id DESC LIMIT ?",
                (min(max(limit, 1), 200),),
            ).fetchall()
            return [self._collective_record(connection, row) for row in rows]

    def search_for_agent(self, actor_agent_id: str, request: MemorySearchRequest) -> list[dict]:
        """Search authorized private records and optionally approved collective records."""
        if not isinstance(request, MemorySearchRequest):
            request = MemorySearchRequest.model_validate(request)
        from colony_zero.agents import EXPECTED_AGENTS
        if actor_agent_id not in EXPECTED_AGENTS:
            raise MemoryAccessDenied("Unknown agent has no private memory namespace")
        private_table = f"memory_search_private_{actor_agent_id}"
        scopes: list[str] = []
        if request.include_private:
            self.policy.require(actor_agent_id, "memory.read")
            scopes.append("private")
        if request.include_collective:
            # Capability check occurs before querying the FTS index or computing ranks.
            self.policy.require(actor_agent_id, "memory.collective.read")
            scopes.append("collective")
        started = perf_counter()
        query_fingerprint = hashlib.sha256(request.query.encode("utf-8")).hexdigest()[:16]
        if not scopes:
            self._record_retrieval_event(actor_agent_id, "memory.retrieval.completed", query_fingerprint,
                                         scopes, request, 0, started)
            return []
        with connect(self.database_path) as connection:
            state = connection.execute(
                "SELECT status,reason_code FROM memory_search_state WHERE singleton=1"
            ).fetchone()
            if state is None or state["status"] != "ready":
                self._record_retrieval_event(
                    actor_agent_id, "memory.retrieval.unavailable", query_fingerprint,
                    scopes, request, 0, started, state["reason_code"] if state else "fts5_unavailable",
                )
                raise MemorySearchUnavailable("SQLite FTS5 memory search is unavailable")
            if request.include_private:
                connection.execute(
                    """DELETE FROM """ + private_table + """ WHERE memory_id IN
                       (SELECT id FROM agent_memories WHERE owner_agent_id=? AND scope='private'
                        AND expires_at IS NOT NULL AND julianday(expires_at)<=julianday('now'))""",
                    (actor_agent_id,),
                )
            filters = []
            filter_values: list[Any] = []
            if request.kind:
                filters.append("m.kind=?")
                filter_values.append(request.kind)
            if request.source_mission_id:
                filters.append("m.source_mission_id=?")
                filter_values.append(request.source_mission_id)
            if request.created_after:
                filters.append("m.created_at>=?")
                filter_values.append(request.created_after.astimezone(timezone.utc).isoformat())
            if request.created_before:
                filters.append("m.created_at<=?")
                filter_values.append(request.created_before.astimezone(timezone.utc).isoformat())
            extra = " AND " + " AND ".join(filters) if filters else ""
            branches: list[str] = []
            params: list[Any] = []
            if request.include_private:
                private_branch = f"""SELECT {private_table}.memory_id AS memory_id,
                       bm25({private_table},0,0.5,1.0,0.4,0.7) AS rank, m.created_at AS created_at
                    FROM {private_table} JOIN agent_memories m ON m.id={private_table}.memory_id
                    WHERE {private_table} MATCH ? AND m.owner_agent_id=? AND m.scope='private'
                      AND m.retrieval_status='active' AND m.review_status IN ('validated','approved','legacy_validated')
                      AND m.governance_status='active'
                      AND (m.expires_at IS NULL OR julianday(m.expires_at)>julianday('now'))""" + extra
                branches.append(private_branch)
                params.extend([request.fts_query, actor_agent_id, *filter_values])
            if request.include_collective:
                collective_branch = f"""SELECT memory_search_collective.memory_id AS memory_id,
                       bm25(memory_search_collective,0,0.5,1.0,0.4,0.7) AS rank, c.created_at AS created_at
                    FROM memory_search_collective JOIN collective_memories c ON c.id=memory_search_collective.memory_id
                    WHERE memory_search_collective MATCH ?
                      AND c.scope='collective' AND c.review_status='approved'
                      AND c.publication_status='published' AND c.retrieval_status='active'
                      AND c.governance_status='active'
                      AND (c.expires_at IS NULL OR julianday(c.expires_at)>julianday('now'))""" + extra.replace("m.", "c.")
                branches.append(collective_branch)
                params.extend([request.fts_query, *filter_values])
            sql = "SELECT * FROM (" + " UNION ALL ".join(branches) + ") ORDER BY rank ASC, created_at DESC, memory_id ASC LIMIT ?"
            params.append(request.max_results)
            hits = connection.execute(sql, params).fetchall()
            results = []
            for hit in hits:
                private = connection.execute(
                    "SELECT * FROM agent_memories WHERE id=? AND scope='private' AND owner_agent_id=?",
                    (hit["memory_id"], actor_agent_id),
                ).fetchone()
                if private is not None:
                    record = self._row_to_record(private, [row[0] for row in connection.execute(
                        "SELECT source_id FROM agent_memory_evidence WHERE memory_id=? ORDER BY source_type,source_id",
                        (private["id"],),
                    ).fetchall()])
                    record["scope"] = "private"
                    record["author_agent_id"] = private["owner_agent_id"]
                    record["evidence"] = [dict(row) for row in connection.execute(
                        """SELECT source_type,source_id,source_ref,relationship FROM agent_memory_evidence
                           WHERE memory_id=? ORDER BY source_type,source_id""", (private["id"],),
                    ).fetchall()]
                else:
                    collective = connection.execute(
                        """SELECT * FROM collective_memories WHERE id=? AND scope='collective'
                           AND review_status='approved' AND publication_status='published'
                           AND retrieval_status='active' AND governance_status='active'
                           AND (expires_at IS NULL OR julianday(expires_at)>julianday('now'))""", (hit["memory_id"],),
                    ).fetchone()
                    if collective is None:
                        continue
                    record = self._collective_record(connection, collective)
                record["relevance_score"] = float(-hit["rank"])
                results.append(record)
        self._record_retrieval_event(actor_agent_id, "memory.retrieval.completed", query_fingerprint,
                                     scopes, request, len(results), started)
        return results

    def _record_retrieval_event(self, actor_agent_id: str, event_type: str, query_fingerprint: str,
                                scopes: list[str], request: MemorySearchRequest, result_count: int,
                                started: float, reason_code: str | None = None) -> None:
        if self.event_bus is None:
            return
        payload = {
            "query_fingerprint": query_fingerprint,
            "query_length": len(request.query),
            "applied_scopes": scopes,
            "result_count": result_count,
            "max_results": request.max_results,
            "filters": {"kind": request.kind is not None,
                        "source_mission": request.source_mission_id is not None,
                        "created_after": request.created_after is not None,
                        "created_before": request.created_before is not None},
            "latency_ms": max(0, int((perf_counter() - started) * 1000)),
        }
        if reason_code:
            payload["reason_code"] = "fts5_unavailable"
        self.event_bus.publish_nowait(event_type, payload, agent_id=actor_agent_id)


    def list_publication_requests(self, *, status: Literal["pending", "approved", "rejected"] | None = None,
                                  limit: int = 100) -> list[dict]:
        clause = "WHERE status=?" if status else ""
        params = (status, min(max(limit, 1), 200)) if status else (min(max(limit, 1), 200),)
        with connect(self.database_path) as connection:
            rows = connection.execute(
                f"SELECT * FROM memory_publication_requests {clause} ORDER BY requested_at DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
            return [self._request_record(row) for row in rows]

    @staticmethod
    def _eligibility_reasons(connection, memory, now: str) -> list[str]:
        reasons = []
        if memory["scope"] != "private":
            reasons.append("not_private")
        if memory["review_status"] not in {"validated", "approved"}:
            reasons.append("not_validated")
        if not memory["source_mission_id"]:
            reasons.append("mission_missing")
        if not memory["source_ref"]:
            reasons.append("source_reference_missing")
        if memory["expires_at"] and memory["expires_at"] <= now:
            reasons.append("expired")
        if memory["retrieval_status"] != "active" or memory["governance_status"] != "active":
            reasons.append("not_active")
        content = json.loads(memory["content_json"])
        if _poison_reason(content):
            reasons.append("instruction_like_content")
        if memory["confidence_value"] is not None and not (memory["confidence_basis"] or "").strip():
            reasons.append("confidence_basis_missing")
        evidence_count = connection.execute(
            "SELECT COUNT(*) FROM agent_memory_evidence WHERE memory_id=? AND source_type='evidence'",
            (memory["id"],),
        ).fetchone()[0]
        if evidence_count < 1:
            reasons.append("evidence_missing")
        conflict = connection.execute(
            """SELECT 1 FROM memory_conflicts WHERE scope='private' AND status IN ('open','confirmed')
               AND (memory_id=? OR other_memory_id=?) LIMIT 1""", (memory["id"], memory["id"]),
        ).fetchone()
        if conflict:
            reasons.append("unresolved_conflict")
        return reasons

    @staticmethod
    def _insert_event(connection, event_type: str, payload: dict, *, task_id: str | None, agent_id: str | None) -> dict:
        occurred_at = datetime.now(timezone.utc).isoformat()
        event = {"id": str(uuid5(NAMESPACE_URL, f"colony-zero:event:{event_type}:{task_id}:{agent_id}:{occurred_at}:{json.dumps(payload, sort_keys=True)}")),
                 "type": event_type, "task_id": task_id, "agent_id": agent_id, "payload": payload,
                 "occurred_at": occurred_at}
        cursor = connection.execute(
            """INSERT INTO runtime_events(id,event_type,task_id,agent_id,payload_json,occurred_at)
               VALUES (?,?,?,?,?,?)""",
            (event["id"], event_type, task_id, agent_id, json.dumps(payload, sort_keys=True), event["occurred_at"]),
        )
        event["sequence"] = cursor.lastrowid
        return event

    def _fanout(self, event: dict | None) -> None:
        if event is not None and self.event_bus is not None:
            self.event_bus.broadcast_persisted(event)

    @staticmethod
    def _request_record(row) -> dict:
        return {"id": row["id"], "source_memory_id": row["source_memory_id"],
                "requested_by_agent_id": row["requested_by_agent_id"], "status": row["status"],
                "eligibility": json.loads(row["eligibility_json"]), "requested_at": row["requested_at"],
                "reviewer_id": row["reviewer_id"], "decision_note": row["decision_note"],
                "decided_at": row["decided_at"], "collective_memory_id": row["collective_memory_id"]}

    @staticmethod
    def _collective_record(connection, row) -> dict:
        refs = [dict(item) for item in connection.execute(
            """SELECT source_type,source_id,source_ref,relationship FROM collective_memory_evidence
               WHERE memory_id=? ORDER BY source_type,source_id""", (row["id"],),
        ).fetchall()]
        return {"id": row["id"], "scope": row["scope"], "agent_id": row["author_agent_id"],
                "source_memory_id": row["source_memory_id"],
                "author_agent_id": row["author_agent_id"], "kind": row["kind"],
                "content": json.loads(row["content_json"]), "source_mission_id": row["source_mission_id"],
                "source_ref": row["source_ref"], "evidence": refs,
                "evidence_references": [item["source_id"] for item in refs],
                "confidence_label": row["confidence_label"], "confidence_value": row["confidence_value"],
                "confidence_basis": row["confidence_basis"], "uncertainty": json.loads(row["uncertainty_json"]),
                "review_status": row["review_status"], "publication_status": row["publication_status"],
                "governance_status": row["governance_status"], "retrieval_status": row["retrieval_status"],
                "publication_request_id": row["publication_request_id"], "published_at": row["published_at"],
                "created_at": row["created_at"], "expires_at": row["expires_at"]}

    def list_for_operator(self, *, limit: int = 100, owner_agent_id: str | None = None,
                          kind: str | None = None, source_ref: str | None = None) -> list[dict]:
        """Read-only local control-plane projection; not exposed as agent access."""
        clauses = []
        params: list[Any] = []
        if owner_agent_id:
            clauses.append("owner_agent_id=? AND scope='private'")
            params.append(owner_agent_id)
        if kind:
            clauses.append("(kind=? OR legacy_kind=?)")
            params.extend((kind, kind))
        if source_ref:
            clauses.append("source_ref=?")
            params.append(source_ref)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        params.append(min(max(limit, 1), 200))
        with connect(self.database_path) as connection:
            rows = connection.execute(
                f"SELECT * FROM agent_memories {where} ORDER BY created_at DESC, id DESC LIMIT ?", params
            ).fetchall()
            result = []
            for row in rows:
                refs = [item[0] for item in connection.execute(
                    "SELECT source_id FROM agent_memory_evidence WHERE memory_id=? ORDER BY source_id",
                    (row["id"],),
                ).fetchall()]
                result.append(self._row_to_record(row, refs))
            return result

    @staticmethod
    def _row_to_record(row, evidence_references: list[str]) -> dict:
        try:
            content = json.loads(row["content_json"])
            uncertainty = json.loads(row["uncertainty_json"])
        except (TypeError, json.JSONDecodeError):
            content, uncertainty = {"text": row["content_json"]}, []
        return {
            "id": row["id"], "agent_id": row["owner_agent_id"],
            "owner_agent_id": row["owner_agent_id"], "scope": row["scope"], "kind": row["kind"],
            "content": content, "source_mission_id": row["source_mission_id"],
            "source_ref": row["source_ref"], "evidence_references": evidence_references,
            "confidence": row["confidence_value"], "confidence_value": row["confidence_value"],
            "confidence_label": row["confidence_label"], "confidence_basis": row["confidence_basis"],
            "legacy_confidence_value": row["legacy_confidence_value"],
            "uncertainty": uncertainty, "review_status": row["review_status"],
            "governance_status": row["governance_status"], "retrieval_status": row["retrieval_status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "expires_at": row["expires_at"], "legacy_kind": row["legacy_kind"],
        }


class MemoryContextBuilder:
    """Build a bounded historical-data envelope; this is not connected to prompts."""

    def __init__(self, *, max_items: int = 10, max_context_bytes: int = 8192):
        if not 1 <= max_items <= 50:
            raise ValueError("max_items must be between 1 and 50")
        if not 512 <= max_context_bytes <= 65536:
            raise ValueError("max_context_bytes must be between 512 and 65536")
        self.max_items = max_items
        self.max_context_bytes = max_context_bytes

    def empty(self, actor_agent_id: str, query: str,
              scopes: list[Literal["private", "collective"]]) -> MemoryContextV1:
        fingerprint = hashlib.sha256(query.encode("utf-8")).hexdigest()[:16]
        context = self._model(actor_agent_id, fingerprint, scopes, [], 0, 0)
        size = context.provider_payload_size()
        return context.model_copy(update={"context_size_bytes": size})

    def build(self, repository: AgentMemoryRepository, actor_agent_id: str,
              request: MemorySearchRequest) -> MemoryContextV1:
        bounded_request = request.model_copy(update={"max_results": min(request.max_results, self.max_items)})
        fingerprint = hashlib.sha256(bounded_request.query.encode("utf-8")).hexdigest()[:16]
        results = repository.search_for_agent(actor_agent_id, bounded_request)
        scopes: list[Literal["private", "collective"]] = []
        if bounded_request.include_private:
            scopes.append("private")
        if bounded_request.include_collective:
            scopes.append("collective")
        items: list[MemoryContextItem] = []
        partial_count = 0
        exclusions: list[MemoryContextExclusion] = []
        for record in results:
            links = record.get("evidence", [])
            if links:
                evidence = [{key: str(link.get(key) or "") for key in
                             ("source_type", "source_id", "source_ref", "relationship")} for link in links]
            else:
                refs = record.get("evidence_references", [])
                evidence = [{"source_type": "evidence", "source_id": source_id,
                             "source_ref": record.get("source_ref") or "",
                             "relationship": "supports"} for source_id in refs]
            item = MemoryContextItem(
                memory_id=record["id"], scope=record["scope"],
                author_agent_id=record.get("author_agent_id", record.get("owner_agent_id", actor_agent_id)),
                kind=record["kind"], content=record["content"],
                source_mission_id=record.get("source_mission_id"), source_ref=record.get("source_ref"),
                evidence_references=evidence, confidence_label=record.get("confidence_label"),
                confidence_value=record.get("confidence_value", record.get("confidence")),
                uncertainty=record.get("uncertainty", []), created_at=record["created_at"],
            )
            if self._fits(actor_agent_id, fingerprint, scopes, items + [item], len(results),
                          partial_count, exclusions):
                items.append(item)
                continue

            excerpt = self._bounded_excerpt(
                item, request.query, actor_agent_id, fingerprint, scopes, items,
                len(results), partial_count, exclusions,
            )
            if excerpt is None:
                exclusions.append(MemoryContextExclusion(
                    memory_id=item.memory_id, reason_code="context_budget_exhausted",
                ))
                continue
            items.append(excerpt)
            partial_count += 1

        return self._measured_context(
            actor_agent_id, fingerprint, scopes, items, len(results), partial_count, exclusions,
        )

    def _bounded_excerpt(self, item: MemoryContextItem, query: str, actor_agent_id: str,
                         fingerprint: str, scopes: list[Literal["private", "collective"]],
                         existing: list[MemoryContextItem], retrieved: int, partial_count: int,
                         exclusions: list[MemoryContextExclusion]) -> MemoryContextItem | None:
        segments = self._relevant_segments(item.content, query)
        if not segments:
            return None
        # Use the best matching original text first. Binary search finds the largest
        # deterministic excerpt that fits while retaining all separately stored provenance.
        for path, text in segments:
            terms = [term.casefold() for term in re.findall(r"[\w]+", query, flags=re.UNICODE)]
            folded = text.casefold()
            spans = [(folded.find(term), len(term)) for term in terms
                     if term and folded.find(term) >= 0]
            query_span = (max(position + length for position, length in spans) -
                          min(position for position, _ in spans)) if spans else 0
            minimum = min(len(text), max(24, query_span if query_span <= 256 else 24))
            low, high = minimum, len(text)
            best: MemoryContextItem | None = None
            while low <= high:
                size = (low + high) // 2
                if size == 0:
                    candidate_content = {"excerpt_segments": []}
                else:
                    excerpt = self._excerpt_around_query(text, query, size)
                    candidate_content = {"excerpt_segments": [{"path": path, "text": excerpt}]}
                candidate = item.model_copy(update={"content": candidate_content, "content_excerpted": True})
                if self._fits(actor_agent_id, fingerprint, scopes, existing + [candidate], retrieved,
                              partial_count + 1, exclusions):
                    best = candidate
                    low = size + 1
                else:
                    high = size - 1
            if best is not None and best.content["excerpt_segments"]:
                return best
        return None

    @staticmethod
    def _relevant_segments(content: dict[str, Any], query: str) -> list[tuple[str, str]]:
        terms = [term.casefold() for term in re.findall(r"[\w]+", query, flags=re.UNICODE)]
        found: list[tuple[int, str, str]] = []

        def visit(value: Any, path: str) -> None:
            if isinstance(value, str) and value.strip():
                folded = value.casefold()
                score = sum(folded.count(term) for term in terms)
                if score:
                    found.append((-score, path, value.strip()))
            elif isinstance(value, dict):
                for key in sorted(value):
                    visit(value[key], f"{path}.{key}" if path else str(key))
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    visit(child, f"{path}[{index}]")

        visit(content, "")
        return [(path, text) for _, path, text in sorted(found, key=lambda item: (item[0], item[1]))]

    @staticmethod
    def _excerpt_around_query(text: str, query: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        terms = [term.casefold() for term in re.findall(r"[\w]+", query, flags=re.UNICODE)]
        folded = text.casefold()
        offsets = [folded.find(term) for term in terms if term and folded.find(term) >= 0]
        center = min(offsets) if offsets else 0
        start = max(0, min(center - limit // 3, len(text) - limit))
        return text[start:start + limit]

    def _fits(self, actor_agent_id: str, fingerprint: str,
              scopes: list[Literal["private", "collective"]], items: list[MemoryContextItem],
              retrieved: int, partial: int, exclusions: list[MemoryContextExclusion]) -> bool:
        context = self._measured_context(actor_agent_id, fingerprint, scopes, items, retrieved,
                                         partial, exclusions)
        return context.provider_payload_size() <= self.max_context_bytes

    def _measured_context(self, actor_agent_id: str, fingerprint: str,
                          scopes: list[Literal["private", "collective"]],
                          items: list[MemoryContextItem], retrieved: int, partial: int,
                          exclusions: list[MemoryContextExclusion]) -> MemoryContextV1:
        excluded = len(exclusions)
        context = self._model(actor_agent_id, fingerprint, scopes, items, retrieved, excluded,
                              partial, exclusions)
        for _ in range(4):
            size = context.provider_payload_size()
            measured = context.model_copy(update={"context_size_bytes": size})
            if measured.provider_payload_size() == size:
                return measured
            context = measured
        return context

    @staticmethod
    def _model(actor_agent_id: str, fingerprint: str, scopes: list[Literal["private", "collective"]],
               items: list[MemoryContextItem], retrieved: int, omitted: int,
               partial: int = 0,
               exclusions: list[MemoryContextExclusion] | None = None) -> MemoryContextV1:
        return MemoryContextV1(
            requesting_agent_id=actor_agent_id, query_fingerprint=fingerprint,
            applied_scopes=scopes, items=items, retrieved_count=retrieved,
            included_count=len(items), omitted_for_context_limit=omitted,
            partial_count=partial, excluded_count=omitted,
            exclusion_reasons=exclusions or [], context_size_bytes=0,
        )
