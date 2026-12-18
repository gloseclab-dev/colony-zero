import pytest
from fastapi.testclient import TestClient

from colony_zero.agents import EXPECTED_AGENTS, load_agent_definitions
from colony_zero.mock import mock_response
from colony_zero.settings import Settings
from colony_zero.storage import connect, migrate, seed_agents


def test_local_defaults_and_single_request_limit(tmp_path):
    settings = Settings(_env_file=None, database_path=tmp_path / "colony.db")
    assert settings.mode == "mock"
    assert settings.groq_cloud_consent is False
    assert settings.cloud_private_memory_consent is False
    assert settings.cloud_collective_memory_consent is False
    assert settings.memory_context_max_bytes == 4096
    assert settings.memory_context_max_tokens == 512
    assert settings.memory_context_token_budget_per_mission == 2048
    assert settings.host == "127.0.0.1"
    assert settings.ollama_base_url == "http://127.0.0.1:11434"
    assert settings.ollama_model == "llama3:8b-instruct-q4_K_M"
    assert settings.ollama_context_window == 4096
    assert settings.ollama_concurrent_requests == 1


def test_three_runtime_provider_modes_are_explicit_and_mock_stays_default(tmp_path):
    from colony_zero.llm.errors import CloudConsentRequired
    from colony_zero.llm.registry import build_llm_gateway

    defaults = Settings(_env_file=None, database_path=tmp_path / "mock.db")
    assert build_llm_gateway(defaults).provider_id == "mock"
    assert build_llm_gateway(Settings(_env_file=None, mode="ollama",
                                     database_path=tmp_path / "ollama.db")).provider_id == "ollama"
    cloud = Settings(_env_file=None, mode="groq", llm_local_only=False,
                     groq_cloud_consent=True, database_path=tmp_path / "groq.db")
    assert build_llm_gateway(cloud).provider_id == "groq"
    gemini = Settings(_env_file=None, mode="gemini", llm_local_only=False,
                      gemini_cloud_consent=True, database_path=tmp_path / "gemini.db")
    assert build_llm_gateway(gemini).provider_id == "gemini"
    with pytest.raises(CloudConsentRequired):
        build_llm_gateway(gemini.model_copy(update={"gemini_cloud_consent": False}))
    with pytest.raises(ValueError, match="LOCAL_ONLY"):
        build_llm_gateway(gemini.model_copy(update={"llm_local_only": True}))


def test_non_loopback_binding_is_rejected():
    with pytest.raises(ValueError, match="loopback"):
        Settings(_env_file=None, host="0.0.0.0")


def test_all_agents_have_explicit_role_prompts():
    from colony_zero.settings import ROOT_DIR

    agents = load_agent_definitions(ROOT_DIR / "config" / "agents.json")
    assert set(agents) == EXPECTED_AGENTS
    assert all(len(agent.system_prompt) > 100 for agent in agents.values())
    assert "Never invent" in agents["architect"].system_prompt


def test_mock_response_is_repeatable_and_does_not_call_model(tmp_path):
    agent = load_agent_definitions(
        __import__("pathlib").Path(__file__).parents[2] / "config" / "agents.json"
    )["sentinel"]
    first = mock_response(agent, "Analyze fixture A")
    second = mock_response(agent, "Analyze fixture A")
    assert first == second
    assert first["mode"] == "mock"
    assert len(first["request_fingerprint"]) == 12


def test_database_migrations_are_idempotent_and_enforce_foreign_keys(tmp_path):
    database = tmp_path / "state" / "colony.db"
    migrate(database)
    migrate(database)
    with connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {
            "schema_migrations",
            "agents",
            "tasks",
            "task_events",
            "messages",
            "memories",
            "approvals",
            "events",
            "system_settings",
        } <= tables
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 9
        assert {"agent_memories", "agent_memory_evidence", "collective_memories",
                "collective_memory_evidence", "memory_publication_requests",
                "memory_publication_reviews"} <= tables
        memory_columns = {row[1] for row in connection.execute("PRAGMA table_info(agent_memories)")}
        assert "scope" in memory_columns
        assert {"started_at", "completed_at"} <= {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)")
        }


def test_task_metadata_migration_backfills_only_persisted_timestamps(tmp_path):
    from colony_zero.storage import MIGRATIONS

    database = tmp_path / "legacy.db"
    # Build a database through migration 4 to model an existing Milestone 03 installation.
    with connect(database) as connection:
        connection.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        for version, sql in MIGRATIONS[:4]:
            connection.executescript(sql)
            connection.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
    definitions = load_agent_definitions(__import__("pathlib").Path(__file__).parents[2] / "config" / "agents.json")
    seed_agents(database, definitions)
    started, finished = "2026-12-01T10:00:00+00:00", "2026-12-01T10:00:04+00:00"
    task_id = "legacy-completed"
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO tasks(id,title,created_by,assigned_agent_id,status,input_json,created_at,updated_at) "
            "VALUES (?, 'Legacy task', 'test', 'architect', 'COMPLETED', '{}', ?, ?)",
            (task_id, started, finished),
        )
        connection.execute(
            "INSERT INTO task_events(id,task_id,event_type,actor,details_json,created_at) "
            "VALUES ('start-event',?,'task.running','runtime','{}',?)", (task_id, started),
        )
        connection.execute(
            "INSERT INTO task_events(id,task_id,event_type,actor,details_json,created_at) "
            "VALUES ('finish-event',?,'task.completed','runtime','{}',?)", (task_id, finished),
        )
        queue_task_id = "legacy-queue-times"
        connection.execute(
            "INSERT INTO tasks(id,title,created_by,assigned_agent_id,status,input_json,created_at,updated_at) "
            "VALUES (?, 'Queue history task', 'test', 'architect', 'COMPLETED', '{}', ?, ?)",
            (queue_task_id, started, finished),
        )
        connection.execute(
            "INSERT INTO agent_task_queue(id,agent_id,task_id,stage_index,status,enqueued_at,started_at,completed_at) "
            "VALUES ('legacy-queue-row','architect',?,0,'COMPLETED',? ,? ,?)",
            (queue_task_id, started, started, finished),
        )
        connection.execute(
            "INSERT INTO tasks(id,title,created_by,assigned_agent_id,status,input_json,created_at,updated_at) "
            "VALUES ('legacy-unknown', 'No timestamps', 'test', 'architect', 'COMPLETED', '{}', ?, ?)",
            (started, finished),
        )
    migrate(database)
    with connect(database) as connection:
        recovered = connection.execute("SELECT started_at, completed_at FROM tasks WHERE id=?", (task_id,)).fetchone()
        recovered_queue = connection.execute(
            "SELECT started_at, completed_at FROM tasks WHERE id='legacy-queue-times'"
        ).fetchone()
        unknown = connection.execute("SELECT started_at, completed_at FROM tasks WHERE id='legacy-unknown'").fetchone()
        assert (recovered["started_at"], recovered["completed_at"]) == (started, finished)
        assert (recovered_queue["started_at"], recovered_queue["completed_at"]) == (started, finished)
        assert unknown["started_at"] is None and unknown["completed_at"] is None


def test_app_startup_seeds_five_agents_and_serves_health(monkeypatch, tmp_path):
    from colony_zero import main

    monkeypatch.setattr(main.settings, "database_path", tmp_path / "colony.db")
    with TestClient(main.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50001)) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {
            "status": "ok", "mode": "mock",
            "provider": "mock", "model": "deterministic-mock-v1",
        }
    with connect(tmp_path / "colony.db") as connection:
        assert connection.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 5


def test_health_reports_selected_gemini_provider_model_without_credentials(monkeypatch):
    from types import SimpleNamespace
    from colony_zero import main

    runtime = SimpleNamespace(llm_gateway=SimpleNamespace(
        provider_id="gemini",
        registry=SimpleNamespace(configurations=lambda: (
            SimpleNamespace(provider_id="gemini", model="gemini-3.5-flash-lite"),
        )),
    ))
    monkeypatch.setattr(main, "get_runtime", lambda: runtime)
    monkeypatch.setattr(main.settings, "mode", "gemini")
    status = main.health()
    assert status == {
        "status": "ok", "mode": "gemini",
        "provider": "gemini", "model": "gemini-3.5-flash-lite",
    }
    assert "api_key" not in status and "credential" not in status
