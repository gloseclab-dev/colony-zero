import json

import pytest

from colony_zero.agents import load_agent_definitions
from colony_zero.memory import (
    AgentMemoryCreate,
    AgentMemoryRepository,
    MemoryContextBuilder,
    MemoryIneligible,
    MemoryAccessDenied,
    MemorySearchRequest,
    MemorySearchUnavailable,
    PublicationConflict,
)
from colony_zero.permissions import Policy, PermissionDenied
from colony_zero.event_bus import PersistentEventBus
from colony_zero.settings import ROOT_DIR
from colony_zero.storage import MIGRATIONS, connect, migrate, seed_agents


def _db(tmp_path):
    path = tmp_path / "isolated" / "memory.sqlite3"
    migrate(path)
    seed_agents(path, load_agent_definitions(ROOT_DIR / "config" / "agents.json"))
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps({"agents": {
        "mnemos": ["memory.write", "memory.read", "memory.publish.request", "memory.collective.read"],
        "analyst": ["memory.write", "memory.read", "memory.collective.read"],
    }, "denied_capabilities": ["shell.execute", "network.arbitrary"]}), encoding="utf-8")
    return path, AgentMemoryRepository(path, Policy(policy_path))


def _mission(path):
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO tasks(id,title,created_by,status,priority,input_json,created_at,updated_at)
               VALUES ('mission-collective','Synthetic mission','test','COMPLETED',0,'{}','2026-01-01','2026-01-01')"""
        )


def _publishable(repository, path, owner="mnemos"):
    _mission(path)
    return repository.create(owner, AgentMemoryCreate(
        id="private-publishable", owner_agent_id=owner, kind="episodic",
        content={"summary": "Fictional synthetic pattern", "embedded_text": "stored note remains untrusted data"},
        source_mission_id="mission-collective", source_ref="synthetic.demo.v1",
        evidence_references=["SYN-EVT-001", "SYN-EVT-002"], confidence_label="low",
        confidence_value=None, confidence_basis="categorical only", uncertainty=["impact unknown"],
        review_status="validated",
    ), validated_by_runtime=True)


def test_scoped_typed_memory_persists_provenance_and_unknown_numeric_confidence(tmp_path):
    path, repository = _db(tmp_path)
    record = AgentMemoryCreate(
        owner_agent_id="mnemos", kind="episodic", content={"summary": "Synthetic event cluster"},
        source_ref="synthetic.demo.v1", evidence_references=["SYN-EVT-002", "SYN-EVT-001"],
        confidence_label="low", confidence_value=None,
        confidence_basis="categorical response; numeric probability unavailable",
        uncertainty=["Cannot establish impact"], review_status="validated",
    )
    created = repository.create("mnemos", record)
    assert created["confidence"] is None
    assert created["confidence_label"] == "low"
    assert created["evidence_references"] == ["SYN-EVT-001", "SYN-EVT-002"]
    assert created["uncertainty"] == ["Cannot establish impact"]
    assert repository.list_for_agent("mnemos")[0]["source_ref"] == "synthetic.demo.v1"
    with connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM agent_memory_evidence").fetchone()[0] == 2


def test_agent_memory_ownership_and_policy_are_enforced_for_create_and_read(tmp_path):
    _, repository = _db(tmp_path)
    analyst_memory = AgentMemoryCreate(owner_agent_id="analyst", kind="semantic", content={"fact": "fixture"})
    with pytest.raises(MemoryAccessDenied):
        repository.create("mnemos", analyst_memory)
    with pytest.raises(MemoryAccessDenied):
        repository.list_for_agent("mnemos", owner_agent_id="analyst")
    with pytest.raises(PermissionDenied):
        repository.create("sentinel", AgentMemoryCreate(owner_agent_id="sentinel", kind="episodic", content={}))


def test_duplicate_creation_is_deterministic_and_does_not_duplicate_evidence(tmp_path):
    path, repository = _db(tmp_path)
    record = AgentMemoryCreate(owner_agent_id="mnemos", kind="semantic", content={"claim": "fixture"},
                               evidence_references=["SYN-EVT-001"])
    first = repository.create("mnemos", record)
    second = repository.create("mnemos", record)
    assert first["id"] == second["id"]
    with connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM agent_memories").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM agent_memory_evidence").fetchone()[0] == 1


def test_memory_id_collision_with_different_content_is_rejected(tmp_path):
    _, repository = _db(tmp_path)
    repository.create("mnemos", AgentMemoryCreate(
        id="stable-id", owner_agent_id="mnemos", kind="semantic", content={"claim": "first"}))
    with pytest.raises(ValueError, match="different record content"):
        repository.create("mnemos", AgentMemoryCreate(
            id="stable-id", owner_agent_id="mnemos", kind="semantic", content={"claim": "second"}))


def test_migration_preserves_legacy_memory_and_provenance_without_calibrating_confidence(tmp_path):
    path = tmp_path / "legacy" / "colony.sqlite3"
    with connect(path) as connection:
        connection.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        for version, sql in MIGRATIONS[:5]:
            connection.executescript(sql)
            connection.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
    seed_agents(path, load_agent_definitions(ROOT_DIR / "config" / "agents.json"))
    old_content = {"schema_version": "mnemos.v1", "confidence": "low",
                   "uncertainties": ["Unknown impact"], "source_ids": ["SYN-EVT-001"]}
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO memories(id,agent_id,kind,content,source_ref,confidence,created_at)
               VALUES ('legacy-1','mnemos','scenario_summary',?,?,0.35,'2026-01-02T03:04:05+00:00')""",
            (json.dumps(old_content), "synthetic.demo.v1"),
        )
        legacy_before = dict(connection.execute("SELECT * FROM memories WHERE id='legacy-1'").fetchone())
    # Reapplying the recorded migration is safe and leaves original storage unchanged.
    migrate(path)
    with connect(path) as connection:
        legacy_after = dict(connection.execute("SELECT * FROM memories WHERE id='legacy-1'").fetchone())
        canonical = connection.execute("SELECT * FROM agent_memories WHERE id='legacy-1'").fetchone()
        evidence = connection.execute(
            "SELECT source_id FROM agent_memory_evidence WHERE memory_id='legacy-1'"
        ).fetchall()
    assert legacy_after == legacy_before
    assert canonical["owner_agent_id"] == "mnemos"
    assert canonical["kind"] == "episodic" and canonical["legacy_kind"] == "scenario_summary"
    assert canonical["confidence_value"] is None
    assert canonical["confidence_label"] == "low"
    assert canonical["legacy_confidence_value"] == 0.35
    assert canonical["confidence_basis"] == "legacy_unverified"
    assert canonical["review_status"] == "legacy_validated"
    assert [row[0] for row in evidence] == ["SYN-EVT-001"]


def test_private_scope_publication_requires_explicit_approval_and_preserves_provenance(tmp_path):
    path, repository = _db(tmp_path)
    private = _publishable(repository, path)
    request = repository.request_collective_publication(private["id"])
    assert request["status"] == "pending"
    assert repository.request_collective_publication(private["id"])["id"] == request["id"]
    assert repository.list_collective_for_agent("analyst") == []
    assert repository.list_for_agent("analyst") == []
    with connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM collective_memories").fetchone()[0] == 0
        assert connection.execute("SELECT scope FROM agent_memories WHERE id=?", (private["id"],)).fetchone()[0] == "private"
    approved = repository.decide_collective_publication(request["id"], "approve", decision_note="Reviewed synthetic evidence")
    assert approved["status"] == "approved"
    assert approved["reviewer_id"] == "local_bearer_reviewer"
    published = repository.list_collective_for_agent("analyst")
    assert len(published) == 1
    assert repository.list_for_agent("analyst") == []  # collective access never bypasses private owner filtering
    record = published[0]
    assert record["scope"] == "collective"
    assert record["author_agent_id"] == "mnemos"
    assert record["source_memory_id"] == private["id"]
    assert record["source_mission_id"] == "mission-collective"
    assert record["source_ref"] == "synthetic.demo.v1"
    assert [item["source_id"] for item in record["evidence"]] == ["SYN-EVT-001", "SYN-EVT-002"]
    assert record["confidence_label"] == "low" and record["confidence_value"] is None
    assert record["uncertainty"] == ["impact unknown"]
    assert record["content"]["embedded_text"] == "stored note remains untrusted data"  # data remains inert
    with connect(path) as connection:
        review = connection.execute("SELECT decision, reviewer_id FROM memory_publication_reviews").fetchone()
        event_types = [row[0] for row in connection.execute(
            "SELECT event_type FROM runtime_events ORDER BY sequence")]
    assert tuple(review) == ("approved", "local_bearer_reviewer")
    assert event_types == ["memory.publication.requested", "memory.publication.approved"]
    # A freshly constructed repository recovers the same approved collective record.
    reloaded = AgentMemoryRepository(path, repository.policy)
    assert reloaded.list_collective_for_agent("analyst")[0]["id"] == record["id"]
    with pytest.raises(PublicationConflict):
        repository.decide_collective_publication(request["id"], "approve")


def test_rejection_is_persisted_and_never_creates_collective_record(tmp_path):
    path, repository = _db(tmp_path)
    private = _publishable(repository, path)
    request = repository.request_collective_publication(private["id"])
    rejected = repository.decide_collective_publication(request["id"], "reject", decision_note="Insufficient evidence")
    assert rejected["status"] == "rejected"
    assert repository.list_collective_for_agent("analyst") == []
    assert repository.request_collective_publication(private["id"])["status"] == "rejected"
    with connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM collective_memories").fetchone()[0] == 0
        assert connection.execute("SELECT decision FROM memory_publication_reviews").fetchone()[0] == "rejected"
        assert connection.execute("SELECT event_type FROM runtime_events ORDER BY sequence").fetchall()[-1][0] == "memory.publication.rejected"


def test_publication_requires_policy_and_deterministic_provenance_eligibility(tmp_path):
    path, repository = _db(tmp_path)
    private = _publishable(repository, path, owner="analyst")
    with pytest.raises(PermissionDenied):
        repository.request_collective_publication(private["id"])
    # MNEMOS has request permission, but validated shape without mission/evidence is ineligible.
    bare = repository.create("mnemos", AgentMemoryCreate(
        owner_agent_id="mnemos", kind="semantic", content={"claim": "no provenance"},
        review_status="validated"), validated_by_runtime=True)
    with pytest.raises(MemoryIneligible) as failure:
        repository.request_collective_publication(bare["id"])
    assert set(failure.value.reasons) == {"mission_missing", "source_reference_missing", "evidence_missing"}


def test_publication_and_audit_are_transactional_when_event_persistence_fails(tmp_path):
    path, repository = _db(tmp_path)
    private = _publishable(repository, path)
    request = repository.request_collective_publication(private["id"])
    with connect(path) as connection:
        connection.execute("""CREATE TRIGGER fail_approval_event BEFORE INSERT ON runtime_events
            WHEN NEW.event_type='memory.publication.approved'
            BEGIN SELECT RAISE(ABORT, 'injected event write failure'); END""")
    with pytest.raises(Exception, match="injected event write failure"):
        repository.decide_collective_publication(request["id"], "approve")
    with connect(path) as connection:
        assert connection.execute("SELECT status FROM memory_publication_requests WHERE id=?", (request["id"],)).fetchone()[0] == "pending"
        assert connection.execute("SELECT COUNT(*) FROM collective_memories").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM memory_publication_reviews").fetchone()[0] == 0


def test_only_approved_collective_scope_is_readable_and_default_deny_holds(tmp_path):
    path, repository = _db(tmp_path)
    _publishable(repository, path)
    assert repository.list_collective_for_agent("analyst") == []
    restricted_path = tmp_path / "restricted-policy.json"
    restricted_path.write_text(json.dumps({"agents": {}, "denied_capabilities": []}), encoding="utf-8")
    restricted = AgentMemoryRepository(path, Policy(restricted_path))
    with pytest.raises(PermissionDenied):
        restricted.list_collective_for_agent("analyst")


@pytest.mark.asyncio
async def test_publication_events_fan_out_only_after_persistent_sequence_is_assigned(tmp_path):
    path, repository = _db(tmp_path)
    bus = PersistentEventBus(path)
    repository.event_bus = bus
    subscriber = await bus.subscribe()
    private = _publishable(repository, path)
    request = repository.request_collective_publication(private["id"])
    requested_event = subscriber.get_nowait()
    assert requested_event["type"] == "memory.publication.requested"
    approved = repository.decide_collective_publication(request["id"], "approve")
    approval_event = subscriber.get_nowait()
    assert approved["status"] == "approved"
    assert approval_event["type"] == "memory.publication.approved"
    assert approval_event["sequence"] > requested_event["sequence"]
    assert bus.history(after=requested_event["sequence"])[0]["id"] == approval_event["id"]
    bus.unsubscribe(subscriber)
