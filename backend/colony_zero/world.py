"""Persistent non-3D virtual laboratory state abstractions."""

from datetime import datetime, timezone
from pathlib import Path

from colony_zero.lifecycle import AgentState
from colony_zero.storage import connect

STATIONS = {
    "architect": {"name": "Command Nexus", "x": -4.0, "z": 0.0},
    "sentinel": {"name": "Signal Observatory", "x": -2.0, "z": -2.0},
    "analyst": {"name": "Analysis Bay", "x": 0.0, "z": 0.0},
    "specter": {"name": "Advisory Archive", "x": 2.0, "z": -2.0},
    "mnemos": {"name": "Memory Core", "x": 4.0, "z": 0.0},
}


def upsert_world_state(database_path: Path, agent_id: str, state: AgentState, activity: str) -> dict:
    station = STATIONS[agent_id]
    now = datetime.now(timezone.utc).isoformat()
    result = {
        "agent_id": agent_id,
        "state": state.value,
        "activity": activity[:160],
        "workstation": station["name"],
        "position": {"x": station["x"], "y": 0.0, "z": station["z"]},
        "updated_at": now,
    }
    with connect(database_path) as connection:
        connection.execute(
            """INSERT INTO world_states(agent_id, state, activity, workstation, x, y, z, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(agent_id) DO UPDATE SET state=excluded.state,
               activity=excluded.activity, workstation=excluded.workstation, x=excluded.x,
               y=excluded.y, z=excluded.z, updated_at=excluded.updated_at""",
            (agent_id, state.value, activity[:160], station["name"], station["x"], 0.0, station["z"], now),
        )
    return result


def list_world_states(database_path: Path) -> list[dict]:
    with connect(database_path) as connection:
        rows = connection.execute("SELECT * FROM world_states ORDER BY agent_id").fetchall()
    return [
        {
            "agent_id": row["agent_id"],
            "state": row["state"],
            "activity": row["activity"],
            "workstation": row["workstation"],
            "position": {"x": row["x"], "y": row["y"], "z": row["z"]},
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]
