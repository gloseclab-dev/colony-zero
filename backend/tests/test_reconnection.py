"""Exercise persistent replay across a disconnected WebSocket using an isolated DB."""
from security_helpers import AuthorizedTestClient as TestClient


def test_websocket_reconnect_resyncs_missed_lifecycle_events(monkeypatch, tmp_path):
    from colony_zero import main

    monkeypatch.setattr(main.settings, "database_path", tmp_path / "reconnect.sqlite3")
    headers = {"origin": "http://127.0.0.1:5173", "host": "127.0.0.1:5173"}
    with TestClient(main.app, base_url="http://127.0.0.1:8000",
                    client=("127.0.0.1", 51000)) as client:
        with client.websocket_connect("/ws/v1/colony", headers=headers) as socket:
            initial = socket.receive_json()
            assert initial["type"] == "resync"
            cursor = max((event["sequence"] for event in initial["events"]), default=0)
        assert not main.get_runtime().events.subscribers
        assert client.post("/api/v1/agents/analyst/pause").status_code == 200
        assert client.post("/api/v1/agents/analyst/resume").status_code == 200
        with client.websocket_connect("/ws/v1/colony", headers=headers) as socket:
            recovered = socket.receive_json()
        assert not main.get_runtime().events.subscribers
        assert recovered["type"] == "resync"
        missed = client.get(f"/api/v1/events?after={cursor}&limit=500").json()
        assert [e["sequence"] for e in missed] == sorted({e["sequence"] for e in missed})
        assert {e["payload"].get("state") for e in missed if e["type"] == "agent.state"} >= {"PAUSED", "IDLE"}
        assert {e["id"] for e in missed} <= {e["id"] for e in recovered["events"]}
        assert next(a for a in client.get("/api/v1/agents").json()
                    if a["id"] == "analyst")["lifecycle_state"] == "IDLE"
