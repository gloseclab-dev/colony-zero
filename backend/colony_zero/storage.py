"""SQLite connection helpers and versioned foundation migrations."""

import sqlite3
import json
import os
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE agents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL,
            lifecycle_state TEXT NOT NULL DEFAULT 'REGISTERED',
            config_json TEXT NOT NULL DEFAULT '{}',
            permission_profile TEXT NOT NULL DEFAULT 'deny_all',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL,
            assigned_agent_id TEXT REFERENCES agents(id),
            status TEXT NOT NULL DEFAULT 'QUEUED',
            priority INTEGER NOT NULL DEFAULT 0,
            input_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT,
            parent_task_id TEXT REFERENCES tasks(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tasks_status_assignee ON tasks(status, assigned_agent_id);
        CREATE TABLE task_events (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE TABLE messages (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            sender_id TEXT NOT NULL REFERENCES agents(id),
            recipient_id TEXT NOT NULL REFERENCES agents(id),
            correlation_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            processed_at TEXT
        );
        CREATE INDEX idx_messages_correlation ON messages(correlation_id);
        CREATE INDEX idx_messages_processed ON messages(processed_at);
        CREATE TABLE memories (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL REFERENCES agents(id),
            kind TEXT NOT NULL,
            content TEXT NOT NULL,
            source_ref TEXT,
            confidence REAL,
            created_at TEXT NOT NULL,
            expires_at TEXT
        );
        CREATE INDEX idx_memories_agent_kind ON memories(agent_id, kind);
        CREATE TABLE approvals (
            id TEXT PRIMARY KEY,
            action_type TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            request_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            decision_by TEXT,
            decision_note TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE TABLE events (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            data_json TEXT NOT NULL,
            observed_at TEXT NOT NULL
        );
        CREATE INDEX idx_events_time_severity ON events(observed_at, severity);
        CREATE TABLE system_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        CREATE TABLE runtime_events (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT NOT NULL UNIQUE,
            event_type TEXT NOT NULL,
            task_id TEXT REFERENCES tasks(id),
            agent_id TEXT REFERENCES agents(id),
            payload_json TEXT NOT NULL,
            occurred_at TEXT NOT NULL
        );
        CREATE INDEX idx_runtime_events_task_sequence ON runtime_events(task_id, sequence);
        CREATE TABLE world_states (
            agent_id TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
            state TEXT NOT NULL,
            activity TEXT NOT NULL,
            workstation TEXT NOT NULL,
            x REAL NOT NULL,
            y REAL NOT NULL,
            z REAL NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        3,
        """
        CREATE TABLE agent_task_queue (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL REFERENCES agents(id),
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            stage_index INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'QUEUED',
            enqueued_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            UNIQUE(agent_id, task_id, stage_index)
        );
        CREATE INDEX idx_agent_queue_pending ON agent_task_queue(agent_id, status, enqueued_at);
        """,
    ),
    (
        4,
        """
        ALTER TABLE tasks ADD COLUMN started_at TEXT;
        ALTER TABLE tasks ADD COLUMN completed_at TEXT;
        CREATE INDEX idx_messages_created_id ON messages(created_at, id);
        CREATE INDEX idx_memories_created_id ON memories(created_at, id);
        """,
    ),
    (
        5,
        """
        UPDATE tasks SET started_at = COALESCE(
            started_at,
            (SELECT MIN(q.started_at) FROM agent_task_queue q WHERE q.task_id = tasks.id),
            (SELECT MIN(e.created_at) FROM task_events e
             WHERE e.task_id = tasks.id AND e.event_type = 'task.running' AND e.actor = 'runtime')
        );
        UPDATE tasks SET completed_at = COALESCE(
            completed_at,
            (SELECT MAX(e.created_at) FROM task_events e
             WHERE e.task_id = tasks.id AND e.event_type = 'task.' || lower(tasks.status)
               AND e.actor = 'runtime'),
            (SELECT MAX(q.completed_at) FROM agent_task_queue q WHERE q.task_id = tasks.id)
        ) WHERE status IN ('COMPLETED', 'FAILED', 'CANCELLED');
        """,
    ),
    (
        6,
        """
        CREATE TABLE agent_memories (
            id TEXT PRIMARY KEY,
            owner_agent_id TEXT NOT NULL REFERENCES agents(id),
            kind TEXT NOT NULL CHECK(kind IN ('episodic', 'semantic')),
            content_json TEXT NOT NULL,
            source_mission_id TEXT REFERENCES tasks(id),
            source_ref TEXT,
            confidence_label TEXT CHECK(confidence_label IS NULL OR confidence_label IN ('low', 'medium', 'high')),
            confidence_value REAL CHECK(confidence_value IS NULL OR (confidence_value >= 0 AND confidence_value <= 1)),
            confidence_basis TEXT,
            legacy_kind TEXT,
            legacy_confidence_value REAL,
            uncertainty_json TEXT NOT NULL DEFAULT '[]',
            review_status TEXT NOT NULL CHECK(review_status IN ('pending_review', 'validated', 'legacy_validated', 'approved', 'rejected')),
            dedupe_key TEXT NOT NULL UNIQUE,
            legacy_memory_id TEXT UNIQUE REFERENCES memories(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            expires_at TEXT
        );
        CREATE INDEX idx_agent_memories_owner_kind_created
            ON agent_memories(owner_agent_id, kind, created_at DESC, id);
        CREATE INDEX idx_agent_memories_source_mission ON agent_memories(source_mission_id);
        CREATE TABLE agent_memory_evidence (
            memory_id TEXT NOT NULL REFERENCES agent_memories(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_ref TEXT,
            relationship TEXT NOT NULL DEFAULT 'supports',
            PRIMARY KEY(memory_id, source_type, source_id)
        );
        CREATE INDEX idx_agent_memory_evidence_source ON agent_memory_evidence(source_type, source_id);
        """,
    ),
    (
        7,
        """
        ALTER TABLE agent_memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'private'
            CHECK(scope = 'private');
        CREATE TABLE collective_memories (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL DEFAULT 'collective' CHECK(scope = 'collective'),
            source_memory_id TEXT NOT NULL UNIQUE REFERENCES agent_memories(id),
            author_agent_id TEXT NOT NULL REFERENCES agents(id),
            kind TEXT NOT NULL CHECK(kind IN ('episodic', 'semantic')),
            content_json TEXT NOT NULL,
            source_mission_id TEXT REFERENCES tasks(id),
            source_ref TEXT NOT NULL,
            confidence_label TEXT CHECK(confidence_label IS NULL OR confidence_label IN ('low', 'medium', 'high')),
            confidence_value REAL CHECK(confidence_value IS NULL OR (confidence_value >= 0 AND confidence_value <= 1)),
            confidence_basis TEXT,
            uncertainty_json TEXT NOT NULL DEFAULT '[]',
            review_status TEXT NOT NULL CHECK(review_status = 'approved'),
            publication_status TEXT NOT NULL CHECK(publication_status = 'published'),
            publication_request_id TEXT NOT NULL UNIQUE,
            dedupe_key TEXT NOT NULL UNIQUE,
            published_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_collective_memories_approved
            ON collective_memories(publication_status, kind, published_at DESC, id);
        CREATE TABLE collective_memory_evidence (
            memory_id TEXT NOT NULL REFERENCES collective_memories(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_ref TEXT,
            relationship TEXT NOT NULL DEFAULT 'supports',
            PRIMARY KEY(memory_id, source_type, source_id)
        );
        CREATE INDEX idx_collective_memory_evidence_source
            ON collective_memory_evidence(source_type, source_id);
        CREATE TABLE memory_publication_requests (
            id TEXT PRIMARY KEY,
            source_memory_id TEXT NOT NULL UNIQUE REFERENCES agent_memories(id),
            requested_by_agent_id TEXT NOT NULL REFERENCES agents(id),
            status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')),
            eligibility_json TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            reviewer_id TEXT,
            decision_note TEXT,
            decided_at TEXT,
            collective_memory_id TEXT UNIQUE REFERENCES collective_memories(id),
            CHECK((status = 'pending' AND reviewer_id IS NULL AND decided_at IS NULL AND collective_memory_id IS NULL)
               OR (status = 'approved' AND reviewer_id IS NOT NULL AND decided_at IS NOT NULL AND collective_memory_id IS NOT NULL)
               OR (status = 'rejected' AND reviewer_id IS NOT NULL AND decided_at IS NOT NULL AND collective_memory_id IS NULL))
        );
        CREATE INDEX idx_memory_publication_requests_status_time
            ON memory_publication_requests(status, requested_at, id);
        CREATE TABLE memory_publication_reviews (
            id TEXT PRIMARY KEY,
            publication_request_id TEXT NOT NULL REFERENCES memory_publication_requests(id),
            source_memory_id TEXT NOT NULL REFERENCES agent_memories(id),
            reviewer_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('approved', 'rejected')),
            decision_note TEXT,
            decided_at TEXT NOT NULL,
            UNIQUE(publication_request_id)
        );
        """,
    ),
    (
        8,
        """Python-managed additive migration; FTS5 availability is handled independently.""",
    ),
    (
        9,
        """Python-managed memory governance migration; FTS synchronization is transactional.""",
    ),
)


class ClosingSQLiteConnection(sqlite3.Connection):
    """Connection context that closes its cursors and handle on block exit.

    The standard sqlite3 connection context commits or rolls back, but it does
    not close the connection. Keeping this subclass behind ``connect`` makes
    existing ``with connect(path)`` call sites release Windows file handles.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tracked_cursors: list[sqlite3.Cursor] = []

    def _track_cursor(self, cursor: sqlite3.Cursor) -> sqlite3.Cursor:
        self._tracked_cursors.append(cursor)
        return cursor

    def _close_cursors(self) -> None:
        try:
            for cursor in reversed(self._tracked_cursors):
                cursor.close()
        finally:
            self._tracked_cursors.clear()

    def cursor(self, *args, **kwargs) -> sqlite3.Cursor:
        return self._track_cursor(super().cursor(*args, **kwargs))

    def execute(self, *args, **kwargs) -> sqlite3.Cursor:
        return self._track_cursor(super().execute(*args, **kwargs))

    def executemany(self, *args, **kwargs) -> sqlite3.Cursor:
        return self._track_cursor(super().executemany(*args, **kwargs))

    def executescript(self, *args, **kwargs) -> sqlite3.Cursor:
        # sqlite3.executescript performs an implicit commit first. Finalize any
        # earlier statements before that commit to avoid "statements in progress".
        self._close_cursors()
        return self._track_cursor(super().executescript(*args, **kwargs))

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self._close_cursors()
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self._close_cursors()
            super().close()

    def close(self) -> None:
        try:
            self._close_cursors()
        finally:
            super().close()


def reserve_database(database_path: Path, *, allow_existing: bool = False) -> None:
    """Reserve a fresh file before any startup migration or write."""
    if database_path.is_symlink():
        raise RuntimeError("Database symlinks are not accepted.")
    database_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(database_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        if not allow_existing:
            raise RuntimeError(
                "Existing SQLite database refused. Select a fresh path or explicitly set "
                "COLONY_ALLOW_EXISTING_DATABASE=true after reviewing the target."
            ) from exc
        if not database_path.is_file():
            raise RuntimeError("Database target is not a regular file.") from exc
    else:
        os.close(descriptor)


def connect(database_path: Path) -> sqlite3.Connection:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, factory=ClosingSQLiteConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def migrate(database_path: Path) -> None:
    with connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        applied = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
        for version, sql in MIGRATIONS:
            if version not in applied:
                if version == 8:
                    _apply_fts_base_schema(connection)
                    _ensure_fts_search(connection)
                elif version == 9:
                    _apply_memory_governance_schema(connection)
                    _ensure_fts_search(connection)
                else:
                    connection.executescript(sql)
                    if version == 6:
                        _backfill_agent_memories(connection)
                connection.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
        if 8 in applied:
            state = connection.execute(
                "SELECT status FROM memory_search_state WHERE singleton=1"
            ).fetchall()
            if not state or state[0][0] == "unavailable":
                _ensure_fts_search(connection)


def _ensure_fts_search(connection: sqlite3.Connection) -> None:
    """Install/synchronize FTS5 when available; record a safe unavailable state otherwise."""
    try:
        # Migration helpers track statement cursors so they can be closed at block
        # exit. Close the exhausted migration/read cursors before opening a savepoint.
        close_cursors = getattr(connection, "_close_cursors", None)
        if close_cursors is not None:
            close_cursors()
        connection.execute("SAVEPOINT fts5_install")
        _create_fts_objects(connection)
        connection.execute("RELEASE SAVEPOINT fts5_install")
    except sqlite3.OperationalError as exc:
        try:
            connection.execute("ROLLBACK TO SAVEPOINT fts5_install")
            connection.execute("RELEASE SAVEPOINT fts5_install")
        except sqlite3.Error:
            pass
        message = str(exc).lower()
        if "no such module" not in message or "fts5" not in message:
            raise
        connection.execute(
            """INSERT INTO memory_search_state(singleton,schema_version,status,reason_code,checked_at)
               VALUES (1,1,'unavailable','fts5_unavailable',?)
               ON CONFLICT(singleton) DO UPDATE SET status='unavailable', reason_code='fts5_unavailable', checked_at=excluded.checked_at""",
            (datetime.now(timezone.utc).isoformat(),),
        )
        return
    connection.execute(
        """INSERT INTO memory_search_state(singleton,schema_version,status,reason_code,checked_at)
           VALUES (1,1,'ready',NULL,?)
           ON CONFLICT(singleton) DO UPDATE SET status='ready', reason_code=NULL, checked_at=excluded.checked_at""",
        (datetime.now(timezone.utc).isoformat(),),
    )


def _apply_fts_base_schema(connection: sqlite3.Connection) -> None:
    """Apply migration 8's regular SQLite columns idempotently before FTS setup."""
    private_columns = {row[1] for row in connection.execute("PRAGMA table_info(agent_memories)").fetchall()}
    if "retrieval_status" not in private_columns:
        connection.execute(
            "ALTER TABLE agent_memories ADD COLUMN retrieval_status TEXT NOT NULL DEFAULT 'active' "
            "CHECK(retrieval_status IN ('active','revoked','deleted'))"
        )
    collective_columns = {row[1] for row in connection.execute("PRAGMA table_info(collective_memories)").fetchall()}
    if "retrieval_status" not in collective_columns:
        connection.execute(
            "ALTER TABLE collective_memories ADD COLUMN retrieval_status TEXT NOT NULL DEFAULT 'active' "
            "CHECK(retrieval_status IN ('active','revoked','deleted'))"
        )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS memory_search_state (
            singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
            schema_version INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('ready', 'unavailable')),
            reason_code TEXT,
            checked_at TEXT NOT NULL
        )"""
    )


def _apply_memory_governance_schema(connection: sqlite3.Connection) -> None:
    """Add trust state, conflict tracking, review history, and retention audit."""
    for table in ("agent_memories", "collective_memories"):
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
        if "governance_status" not in columns:
            connection.execute(
                f"ALTER TABLE {table} ADD COLUMN governance_status TEXT NOT NULL DEFAULT 'active' "
                "CHECK(governance_status IN ('active','quarantined','revoked','deleted'))"
            )
    collective_columns = {row[1] for row in connection.execute("PRAGMA table_info(collective_memories)").fetchall()}
    if "expires_at" not in collective_columns:
        connection.execute("ALTER TABLE collective_memories ADD COLUMN expires_at TEXT")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS memory_governance_audit (
            id TEXT PRIMARY KEY,
            memory_id TEXT NOT NULL,
            scope TEXT NOT NULL CHECK(scope IN ('private','collective')),
            action TEXT NOT NULL,
            actor_type TEXT NOT NULL CHECK(actor_type IN ('system','reviewer')),
            actor_id TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            occurred_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_memory_governance_audit_memory
            ON memory_governance_audit(scope,memory_id,occurred_at,id);
        CREATE TABLE IF NOT EXISTS memory_governance_reviews (
            id TEXT PRIMARY KEY,
            memory_id TEXT NOT NULL,
            scope TEXT NOT NULL CHECK(scope IN ('private','collective')),
            decision TEXT NOT NULL CHECK(decision IN ('pending','approved','rejected','quarantined','restored')),
            reviewer_id TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            decided_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_memory_governance_reviews_memory
            ON memory_governance_reviews(scope,memory_id,decided_at,id);
        CREATE TABLE IF NOT EXISTS memory_conflicts (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL CHECK(scope IN ('private','collective')),
            owner_agent_id TEXT,
            memory_id TEXT NOT NULL,
            other_memory_id TEXT NOT NULL,
            conflict_key_hash TEXT NOT NULL,
            value_hash_a TEXT NOT NULL,
            value_hash_b TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('open','confirmed','resolved','dismissed')),
            detected_at TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TEXT,
            CHECK(memory_id <> other_memory_id),
            UNIQUE(scope,memory_id,other_memory_id,conflict_key_hash)
        );
        CREATE INDEX IF NOT EXISTS idx_memory_conflicts_owner_status
            ON memory_conflicts(scope,owner_agent_id,status,detected_at,id);
        """
    )


def _create_fts_objects(connection: sqlite3.Connection) -> None:
    from colony_zero.agents import EXPECTED_AGENTS

    private_has_governance = "governance_status" in {
        row[1] for row in connection.execute("PRAGMA table_info(agent_memories)").fetchall()
    }
    collective_has_governance = "governance_status" in {
        row[1] for row in connection.execute("PRAGMA table_info(collective_memories)").fetchall()
    }
    collective_has_expiry = "expires_at" in {
        row[1] for row in connection.execute("PRAGMA table_info(collective_memories)").fetchall()
    }
    private_governance_filter = " AND NEW.governance_status='active'" if private_has_governance else ""
    private_governance_select = " AND governance_status='active'" if private_has_governance else ""
    collective_governance_filter = " AND NEW.governance_status='active'" if collective_has_governance else ""
    collective_governance_select = " AND governance_status='active'" if collective_has_governance else ""
    collective_expiry_filter = " AND (NEW.expires_at IS NULL OR julianday(NEW.expires_at)>julianday('now'))" if collective_has_expiry else ""
    collective_expiry_select = " AND (expires_at IS NULL OR julianday(expires_at)>julianday('now'))" if collective_has_expiry else ""

    def create_index(table_name: str) -> None:
        connection.execute(
            f"""CREATE VIRTUAL TABLE IF NOT EXISTS {table_name} USING fts5(
                memory_id UNINDEXED, kind, content, source_ref, uncertainty,
                tokenize='unicode61 remove_diacritics 2'
            )"""
        )

    for agent_id in sorted(EXPECTED_AGENTS):
        create_index(f"memory_search_private_{agent_id}")
    create_index("memory_search_collective")

    eligible_private = """NEW.scope='private' AND NEW.owner_agent_id='{agent}'
        AND NEW.retrieval_status='active' AND NEW.review_status IN ('validated','approved','legacy_validated')
        {governance_filter}
        AND (NEW.expires_at IS NULL OR julianday(NEW.expires_at)>julianday('now'))"""
    for agent_id in sorted(EXPECTED_AGENTS):
        table = f"memory_search_private_{agent_id}"
        connection.execute(f"DROP TRIGGER IF EXISTS trg_{table}_insert")
        connection.execute(f"DROP TRIGGER IF EXISTS trg_{table}_update")
        connection.execute(f"DROP TRIGGER IF EXISTS trg_{table}_delete")
        connection.execute(
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_insert AFTER INSERT ON agent_memories
               WHEN {eligible_private.format(agent=agent_id, governance_filter=private_governance_filter)}
               BEGIN INSERT INTO {table}(memory_id,kind,content,source_ref,uncertainty)
                 VALUES (NEW.id,NEW.kind,NEW.content_json,COALESCE(NEW.source_ref,''),NEW.uncertainty_json); END"""
        )
        connection.execute(
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_update AFTER UPDATE ON agent_memories
               BEGIN DELETE FROM {table} WHERE memory_id=OLD.id;
                 INSERT INTO {table}(memory_id,kind,content,source_ref,uncertainty)
                 SELECT NEW.id,NEW.kind,NEW.content_json,COALESCE(NEW.source_ref,''),NEW.uncertainty_json
                 WHERE {eligible_private.format(agent=agent_id, governance_filter=private_governance_filter)};
               END"""
        )
        connection.execute(
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_delete AFTER DELETE ON agent_memories
               BEGIN DELETE FROM {table} WHERE memory_id=OLD.id; END"""
        )
        connection.execute(f"DELETE FROM {table}")
        connection.execute(
            f"""INSERT INTO {table}(memory_id,kind,content,source_ref,uncertainty)
               SELECT id,kind,content_json,COALESCE(source_ref,''),uncertainty_json
               FROM agent_memories WHERE scope='private' AND owner_agent_id=? AND retrieval_status='active'
                 AND review_status IN ('validated','approved','legacy_validated'){private_governance_select}
                 AND (expires_at IS NULL OR julianday(expires_at)>julianday('now'))""",
            (agent_id,),
        )

    collective = "memory_search_collective"
    connection.execute(f"DROP TRIGGER IF EXISTS trg_{collective}_insert")
    connection.execute(f"DROP TRIGGER IF EXISTS trg_{collective}_update")
    connection.execute(f"DROP TRIGGER IF EXISTS trg_{collective}_delete")
    connection.execute(
        f"""CREATE TRIGGER IF NOT EXISTS trg_{collective}_insert AFTER INSERT ON collective_memories
           WHEN NEW.scope='collective' AND NEW.retrieval_status='active'{collective_governance_filter}{collective_expiry_filter}
            AND NEW.review_status='approved' AND NEW.publication_status='published'
           BEGIN INSERT INTO {collective}(memory_id,kind,content,source_ref,uncertainty)
             VALUES (NEW.id,NEW.kind,NEW.content_json,NEW.source_ref,NEW.uncertainty_json); END"""
    )
    connection.execute(
        f"""CREATE TRIGGER IF NOT EXISTS trg_{collective}_update AFTER UPDATE ON collective_memories
           BEGIN DELETE FROM {collective} WHERE memory_id=OLD.id;
             INSERT INTO {collective}(memory_id,kind,content,source_ref,uncertainty)
             SELECT NEW.id,NEW.kind,NEW.content_json,NEW.source_ref,NEW.uncertainty_json
             WHERE NEW.scope='collective' AND NEW.retrieval_status='active'{collective_governance_filter}{collective_expiry_filter}
               AND NEW.review_status='approved' AND NEW.publication_status='published';
           END"""
    )
    connection.execute(
        f"""CREATE TRIGGER IF NOT EXISTS trg_{collective}_delete AFTER DELETE ON collective_memories
           BEGIN DELETE FROM {collective} WHERE memory_id=OLD.id; END"""
    )
    connection.execute(f"DELETE FROM {collective}")
    connection.execute(
        f"""INSERT INTO {collective}(memory_id,kind,content,source_ref,uncertainty)
           SELECT id,kind,content_json,source_ref,uncertainty_json FROM collective_memories
           WHERE scope='collective' AND retrieval_status='active'{collective_governance_select}{collective_expiry_select}
             AND review_status='approved' AND publication_status='published'"""
    )


def _backfill_agent_memories(connection: sqlite3.Connection) -> None:
    """Copy legacy rows without altering them or treating their confidence as calibrated."""
    import hashlib

    rows = connection.execute("SELECT * FROM memories ORDER BY created_at, id").fetchall()
    for row in rows:
        try:
            decoded = json.loads(row["content"])
        except (TypeError, json.JSONDecodeError):
            decoded = {"text": row["content"]}
        if not isinstance(decoded, dict):
            decoded = {"value": decoded}
        label = decoded.get("confidence")
        if not isinstance(label, str) or label not in {"low", "medium", "high"}:
            label = None
        dedupe_material = json.dumps(
            [row["agent_id"], row["kind"], row["id"]], separators=(",", ":")
        )
        dedupe_key = "legacy:" + hashlib.sha256(dedupe_material.encode("utf-8")).hexdigest()
        connection.execute(
            """INSERT OR IGNORE INTO agent_memories
               (id, owner_agent_id, kind, content_json, source_ref, confidence_label,
                confidence_value, confidence_basis, legacy_kind, legacy_confidence_value,
                uncertainty_json, review_status, dedupe_key, legacy_memory_id,
                created_at, updated_at, expires_at)
               VALUES (?, ?, 'episodic', ?, ?, ?, NULL, 'legacy_unverified', ?, ?, ?,
                       'legacy_validated', ?, ?, ?, ?, ?)""",
            (row["id"], row["agent_id"], row["content"], row["source_ref"], label,
             row["kind"], row["confidence"],
             json.dumps(decoded.get("uncertainties", []), ensure_ascii=False), dedupe_key,
             row["id"], row["created_at"], row["created_at"], row["expires_at"]),
        )
        for source_id in decoded.get("source_ids", []) if isinstance(decoded.get("source_ids"), list) else []:
            if isinstance(source_id, str) and source_id:
                connection.execute(
                    """INSERT OR IGNORE INTO agent_memory_evidence
                       (memory_id, source_type, source_id, source_ref, relationship)
                       VALUES (?, 'legacy_evidence', ?, ?, 'supports')""",
                    (row["id"], source_id, row["source_ref"]),
                )


def seed_agents(database_path: Path, definitions: dict) -> None:
    """Create configured agent identities on first boot without replacing local rows."""
    now = datetime.now(timezone.utc).isoformat()
    with connect(database_path) as connection:
        for agent in definitions.values():
            connection.execute(
                """INSERT OR IGNORE INTO agents
                   (id, name, role, lifecycle_state, config_json, permission_profile, created_at, updated_at)
                   VALUES (?, ?, ?, 'REGISTERED', ?, 'capability_policy', ?, ?)""",
                (agent.id, agent.name, agent.role,
                 json.dumps({"system_prompt": agent.system_prompt, "personality": agent.personality}), now, now),
            )
            connection.execute(
                "UPDATE agents SET role=?, config_json=?, permission_profile='capability_policy', updated_at=? "
                "WHERE id=? AND config_json='{}'",
                (agent.role, json.dumps({"system_prompt": agent.system_prompt,
                                         "personality": agent.personality}), now, agent.id),
            )
            connection.execute(
                "UPDATE agents SET permission_profile='capability_policy', updated_at=? "
                "WHERE id=? AND permission_profile='deny_all'",
                (now, agent.id),
            )
