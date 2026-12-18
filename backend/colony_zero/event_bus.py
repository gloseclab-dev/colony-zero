"""Persist-first event bus with bounded live subscriber queues."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from colony_zero.storage import connect


class PersistentEventBus:
    def __init__(self, database_path: Path):
        self.database_path = database_path
        self.subscribers: set[asyncio.Queue] = set()
        self._sequence = 0

    async def publish(self, event_type: str, payload: dict, *, task_id: str | None = None,
                      agent_id: str | None = None) -> dict:
        return self.publish_nowait(event_type, payload, task_id=task_id, agent_id=agent_id)

    def publish_nowait(self, event_type: str, payload: dict, *, task_id: str | None = None,
                       agent_id: str | None = None) -> dict:
        """Persist and fan out synchronously for state transitions called from sync code."""
        event = {
            "id": str(uuid4()), "type": event_type, "task_id": task_id,
            "agent_id": agent_id, "payload": payload,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }
        with connect(self.database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO runtime_events(id, event_type, task_id, agent_id, payload_json, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (event["id"], event_type, task_id, agent_id, json.dumps(payload), event["occurred_at"]),
            )
            event["sequence"] = cursor.lastrowid
        self.broadcast_persisted(event)
        return event

    def broadcast_persisted(self, event: dict) -> None:
        """Fan out an event already committed atomically by a domain transaction."""
        self._sequence = event["sequence"]
        for queue in tuple(self.subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(event)

    async def subscribe(self, capacity: int = 64) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=capacity)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.subscribers.discard(queue)

    def history(self, limit: int = 100, after: int = 0, *, task_id: str | None = None,
                agent_id: str | None = None, event_type: str | None = None) -> list[dict]:
        bounded_limit = min(max(limit, 1), 500)
        clauses: list[str] = []
        params: list = []
        if after:
            clauses.append("sequence > ?")
            params.append(after)
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if event_type:
            clauses.append("event_type = ?")
            params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connect(self.database_path) as connection:
            if after:
                rows = connection.execute(
                    f"SELECT * FROM runtime_events {where} ORDER BY sequence ASC LIMIT ?",
                    (*params, bounded_limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    f"SELECT * FROM runtime_events {where} ORDER BY sequence DESC LIMIT ?",
                    (*params, bounded_limit),
                ).fetchall()[::-1]
        return [
            {"sequence": row["sequence"], "id": row["id"], "type": row["event_type"],
             "task_id": row["task_id"], "agent_id": row["agent_id"],
             "payload": json.loads(row["payload_json"]), "occurred_at": row["occurred_at"]}
            for row in rows
        ]
