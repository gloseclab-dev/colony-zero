import json
import sqlite3

import pytest
from pydantic import ValidationError

from colony_zero.agents import load_agent_definitions
from colony_zero.event_bus import PersistentEventBus
from colony_zero.memory import (
    AgentMemoryCreate,
    AgentMemoryRepository,
    MemoryContextBuilder,
    MemoryIneligible,
    MemorySearchRequest,
    MemorySearchUnavailable,
)
from colony_zero.permissions import PermissionDenied, Policy
from colony_zero.settings import ROOT_DIR
from colony_zero.storage import MIGRATIONS, connect, migrate, seed_agents


def make_repository(tmp_path):
    path = tmp_path / "isolated" / "memory.sqlite3"
    migrate(path)
    seed_agents(path, load_agent_definitions(ROOT_DIR / "config" / "agents.json"))
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps({"agents": {
        "mnemos": ["memory.write", "memory.read", "memory.publish.request", "memory.collective.read"],
        "analyst": ["memory.write", "memory.read", "memory.collective.read"],
        "sentinel": ["memory.read", "memory.collective.read"],
    }}), encoding="utf-8")
    return path, AgentMemoryRepository(path, Policy(policy_path))


def add_memory(repository, *, owner="mnemos", memory_id=None, content="fictional blue login burst",
               kind="episodic", mission=None, refs=(), status="validated", expires=None):
    return repository.create(owner, AgentMemoryCreate(
        id=memory_id, owner_agent_id=owner, kind=kind, content={"summary": content},
        source_mission_id=mission, source_ref="synthetic.fixture.v1" if refs else None,
        evidence_references=list(refs), review_status=status, expires_at=expires,
        confidence_label="low", confidence_value=None, uncertainty=["impact unknown"],
    ), validated_by_runtime=status in {"validated", "approved", "legacy_validated"})


def add_mission(path, mission_id):
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO tasks(id,title,created_by,status,priority,input_json,created_at,updated_at)
               VALUES (?, 'Synthetic fixture', 'test', 'COMPLETED', 0, '{}', '2026-01-01', '2026-01-01')""",
            (mission_id,),
        )


def test_fts5_migration_index_synchronization_and_restart_recovery(tmp_path):
    path, repository = make_repository(tmp_path)
    with connect(path) as connection:
        assert connection.execute("SELECT status FROM memory_search_state").fetchone()[0] == "ready"
        indexes = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'memory_search_%'")}
        assert {"memory_search_private_mnemos", "memory_search_private_analyst",
                "memory_search_collective"} <= indexes
    record = add_memory(repository, content="fictional quartz gateway authentication anomaly", refs=["SYN-EVT-101"])
    hits = repository.search_for_agent("mnemos", MemorySearchRequest(query="quartz gateway"))
    assert [item["id"] for item in hits] == [record["id"]]
    with connect(path) as connection:
        connection.execute("UPDATE agent_memories SET content_json=? WHERE id=?",
                           (json.dumps({"summary": "fictional cobalt router condition"}), record["id"]))
    assert repository.search_for_agent("mnemos", MemorySearchRequest(query="quartz gateway")) == []
    restored = AgentMemoryRepository(path, repository.policy)
    assert restored.search_for_agent("mnemos", MemorySearchRequest(query="cobalt router"))[0]["id"] == record["id"]


def test_bm25_relevance_and_deterministic_tie_breaking(tmp_path):
    path, repository = make_repository(tmp_path)
    for mission_id in ("mission-a", "mission-b"):
        add_mission(path, mission_id)
    add_memory(repository, memory_id="tie-z", content="fictional repeated amber login sequence",
               mission="mission-a", refs=["SYN-EVT-Z"])
    add_memory(repository, memory_id="tie-a", content="fictional repeated amber login sequence",
               mission="mission-b", refs=["SYN-EVT-A"])
    add_memory(repository, memory_id="less-relevant", content="fictional amber login setting", kind="semantic")
    with connect(path) as connection:
        connection.execute("UPDATE agent_memories SET created_at='2026-01-01T00:00:00+00:00' WHERE id IN ('tie-z','tie-a')")
    hits = repository.search_for_agent("mnemos", MemorySearchRequest(query="amber login sequence"))
    assert [item["id"] for item in hits] == ["tie-a", "tie-z"]
    assert hits[0]["relevance_score"] >= hits[1]["relevance_score"]
    assert repository.search_for_agent("mnemos", MemorySearchRequest(
        query="amber login", source_mission_id="mission-a"))[0]["id"] == "tie-z"
    assert [item["id"] for item in repository.search_for_agent("mnemos", MemorySearchRequest(
        query="amber login", created_after="2026-01-02T00:00:00+00:00"))] == ["less-relevant"]


def test_private_isolation_and_collective_capability_are_enforced_before_search(tmp_path):
    path, repository = make_repository(tmp_path)
    analyst = add_memory(repository, owner="analyst", content="fictional scarlet sensor event")
    add_memory(repository, owner="mnemos", content="fictional scarlet sensor event")
    hits = repository.search_for_agent("analyst", MemorySearchRequest(query="scarlet sensor"))
    assert [item["id"] for item in hits] == [analyst["id"]]
    no_collective_path = tmp_path / "no-collective.json"
    no_collective_path.write_text(json.dumps({"agents": {"analyst": ["memory.read"]}}), encoding="utf-8")
    restricted = AgentMemoryRepository(path, Policy(no_collective_path))
    with pytest.raises(PermissionDenied):
        restricted.search_for_agent("analyst", MemorySearchRequest(query="scarlet", include_collective=True))


def test_search_can_exclude_private_scope_without_leaking_private_records(tmp_path):
    _, repository = make_repository(tmp_path)
    add_memory(repository, owner="analyst", content="fictional amber private sequence")
    request = MemorySearchRequest(query="amber private", include_private=False, include_collective=False)
    assert repository.search_for_agent("analyst", request) == []
    context = MemoryContextBuilder().build(repository, "analyst", request)
    assert context.items == []
    assert context.applied_scopes == []


def test_approved_collective_results_preserve_provenance_and_revocation_removes_them(tmp_path):
    path, repository = make_repository(tmp_path)
    add_mission(path, "mission-publish")
    private = add_memory(repository, content="fictional synthetic cedar anomaly",
                         mission="mission-publish", refs=["SYN-EVT-201", "SYN-EVT-202"])
    request = repository.request_collective_publication(private["id"])
    publication = repository.decide_collective_publication(request["id"], "approve")
    hits = repository.search_for_agent("analyst", MemorySearchRequest(
        query="cedar anomaly", include_collective=True))
    assert len(hits) == 1
    item = hits[0]
    assert item["scope"] == "collective" and item["author_agent_id"] == "mnemos"
    assert item["source_mission_id"] == "mission-publish"
    assert item["source_ref"] == "synthetic.fixture.v1"
    assert [source["source_id"] for source in item["evidence"]] == ["SYN-EVT-201", "SYN-EVT-202"]
    assert item["confidence_label"] == "low" and item["confidence_value"] is None
    assert item["uncertainty"] == ["impact unknown"]
    with connect(path) as connection:
        connection.execute("UPDATE collective_memories SET retrieval_status='revoked' WHERE id=?",
                           (publication["collective_memory_id"],))
    assert repository.search_for_agent("analyst", MemorySearchRequest(
        query="cedar anomaly", include_collective=True)) == []


def test_rejected_revoked_deleted_and_expired_records_are_excluded(tmp_path):
    path, repository = make_repository(tmp_path)
    records = {name: add_memory(repository, memory_id=name,
                content=f"fictional {name} violet indicator",
                status="pending_review" if name == "pending" else "validated",
                expires="2020-01-01T00:00:00+00:00" if name == "expired" else None)
               for name in ("rejected", "revoked", "deleted", "expired", "pending")}
    with connect(path) as connection:
        connection.execute("UPDATE agent_memories SET review_status='rejected' WHERE id='rejected'")
        connection.execute("UPDATE agent_memories SET retrieval_status='revoked' WHERE id='revoked'")
        connection.execute("UPDATE agent_memories SET retrieval_status='deleted' WHERE id='deleted'")
    assert repository.search_for_agent("mnemos", MemorySearchRequest(query="violet indicator")) == []


def test_search_input_is_sanitized_bounded_and_reports_empty_results(tmp_path):
    _, repository = make_repository(tmp_path)
    for query in ("!!!", " ", " ".join(f"term{i}" for i in range(17)), "x" * 65):
        with pytest.raises(ValidationError):
            MemorySearchRequest(query=query)
    safe = MemorySearchRequest(query='" OR * NEAR(foo)')
    assert safe.fts_query == '"OR" AND "NEAR" AND "foo"'
    assert repository.search_for_agent("mnemos", safe) == []


def test_context_builder_obeys_size_limit_and_preserves_historical_data_as_untrusted(tmp_path):
    _, repository = make_repository(tmp_path)
    add_memory(repository, content="fictional amber event " + ("additional historical context " * 24),
               refs=["SYN-EVT-301"])
    small = MemoryContextBuilder(max_items=4, max_context_bytes=1024).build(
        repository, "mnemos", MemorySearchRequest(query="amber event"))
    assert small.provider_payload_size() <= 1024
    assert small.included_count == 1 and small.omitted_for_context_limit == 0
    assert small.items[0].content_excerpted is True
    assert small.items[0].evidence_references[0]["source_id"] == "SYN-EVT-301"
    assert small.provider_payload_size() <= 1024
    full = MemoryContextBuilder(max_context_bytes=4096).build(
        repository, "mnemos", MemorySearchRequest(query="amber event"))
    assert full.current_mission_evidence_included is False
    assert full.memory_can_grant_permissions is False
    assert full.historical_data_is_untrusted is True
    assert full.items[0].content_trust == "untrusted_data"
    assert full.items[0].may_authorize_actions is False
    assert full.items[0].content_excerpted is False
    assert "fictional amber event" in full.items[0].content["summary"]
    assert full.items[0].evidence_references[0]["source_id"] == "SYN-EVT-301"


def test_context_builder_reports_retrieval_inclusion_partial_and_exclusion_separately(tmp_path):
    _, repository = make_repository(tmp_path)
    add_memory(repository, memory_id="large", content="fictional amber event " + ("amber detail " * 120),
               refs=["SYN-EVT-302"])
    context = MemoryContextBuilder(max_items=4, max_context_bytes=1024).build(
        repository, "mnemos", MemorySearchRequest(query="amber event"))
    assert context.retrieved_count == 1
    assert context.included_count == 1
    assert context.partial_count == 1
    assert context.excluded_count == 0
    assert context.items[0].memory_id == "large"
    assert context.items[0].content_excerpted is True
    assert context.provider_payload_size() <= 1024
    excerpt = context.items[0].content["excerpt_segments"][0]["text"]
    assert "amber" in excerpt.casefold()


def test_context_builder_reports_zero_budget_candidates_as_excluded(tmp_path):
    _, repository = make_repository(tmp_path)
    add_memory(repository, content="fictional amber event " + ("detail " * 50))
    context = MemoryContextBuilder(max_context_bytes=512).build(
        repository, "mnemos", MemorySearchRequest(query="amber event"))
    assert context.retrieved_count == 1
    assert context.included_count == 0
    assert context.excluded_count == 1
    assert context.exclusion_reasons[0].reason_code == "context_budget_exhausted"


def test_context_builder_prioritizes_candidates_and_is_deterministic(tmp_path):
    _, repository = make_repository(tmp_path)
    first = add_memory(repository, memory_id="high-relevance", content="fictional amber event " + "amber " * 500)
    second = add_memory(repository, memory_id="lower-relevance", content="fictional amber event " + "detail " * 500)
    request = MemorySearchRequest(query="amber event")
    builder = MemoryContextBuilder(max_context_bytes=1800)
    result = builder.build(repository, "mnemos", request)
    repeated = builder.build(repository, "mnemos", request)
    assert result.provider_payload() == repeated.provider_payload()
    assert result.items[0].memory_id == first["id"]
    assert result.items[0].content_excerpted is True
    assert result.retrieved_count == 2
    assert result.included_count + result.excluded_count == 2
    assert result.provider_payload_size() <= 1800
    assert result.items[0].evidence_references == []
    assert result.items[0].source_ref is None


def test_context_builder_keeps_provenance_and_rejects_cross_agent_private_scope(tmp_path):
    _, repository = make_repository(tmp_path)
    add_mission(repository.database_path, "mission-origin")
    record = add_memory(repository, owner="mnemos", content="fictional amber event provenance",
                        refs=["SYN-EVT-303"], mission="mission-origin")
    own = MemoryContextBuilder(max_context_bytes=4096).build(
        repository, "mnemos", MemorySearchRequest(query="amber event"))
    other = MemoryContextBuilder(max_context_bytes=4096).build(
        repository, "analyst", MemorySearchRequest(query="amber event"))
    assert own.items[0].memory_id == record["id"]
    assert own.items[0].source_mission_id == "mission-origin"
    assert own.items[0].evidence_references[0]["source_id"] == "SYN-EVT-303"
    assert own.items[0].temporal_role == "historical_memory"
    assert own.items[0].content_trust == "untrusted_data"
    assert other.items == []
    assert other.retrieved_count == 0


def test_fts5_unavailable_is_explicit_non_destructive_and_retried(tmp_path, monkeypatch):
    import colony_zero.storage as storage

    path = tmp_path / "fts-unavailable" / "colony.sqlite3"
    with connect(path) as connection:
        connection.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        for version, sql in MIGRATIONS[:7]:
            connection.executescript(sql)
            connection.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
    seed_agents(path, load_agent_definitions(ROOT_DIR / "config" / "agents.json"))
    with monkeypatch.context() as patcher:
        patcher.setattr(storage, "_create_fts_objects", lambda connection: (_ for _ in ()).throw(
            sqlite3.OperationalError("no such module: fts5")))
        migrate(path)
        with connect(path) as connection:
            assert connection.execute("SELECT status FROM memory_search_state").fetchone()[0] == "unavailable"
            assert connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 5
        policy_path = tmp_path / "fts-policy.json"
        policy_path.write_text(json.dumps({"agents": {"mnemos": ["memory.read"]}}), encoding="utf-8")
        repository = AgentMemoryRepository(path, Policy(policy_path))
        with pytest.raises(MemorySearchUnavailable, match="FTS5"):
            repository.search_for_agent("mnemos", MemorySearchRequest(query="fixture"))
    migrate(path)
    with connect(path) as connection:
        assert connection.execute("SELECT status FROM memory_search_state").fetchone()[0] == "ready"
        assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 9


def test_retrieval_observability_is_sanitized_and_reports_scope_latency(tmp_path):
    path, repository = make_repository(tmp_path)
    bus = PersistentEventBus(path)
    repository.event_bus = bus
    add_memory(repository, content="fictional confidential phrase cobalt beacon")
    hits = repository.search_for_agent("mnemos", MemorySearchRequest(query="confidential cobalt"))
    assert len(hits) == 1
    event = bus.history(event_type="memory.retrieval.completed")[-1]
    assert event["payload"]["applied_scopes"] == ["private"]
    assert event["payload"]["result_count"] == 1
    assert isinstance(event["payload"]["latency_ms"], int)
    assert "query" not in event["payload"]
    assert "confidential" not in json.dumps(event["payload"])
