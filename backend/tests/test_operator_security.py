import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from security_helpers import OPERATOR_TOKEN


def test_startup_without_operator_token_does_not_touch_database(monkeypatch, tmp_path):
    from colony_zero import main

    path = tmp_path / "not-created.sqlite3"
    monkeypatch.setattr(main.settings, "database_path", path)
    monkeypatch.delenv("COLONY_OPERATOR_TOKEN")
    with pytest.raises(RuntimeError, match="COLONY_OPERATOR_TOKEN"):
        with TestClient(main.app):
            pass
    assert not path.exists()


def test_operator_boundary_http_websocket_and_reviewer(monkeypatch, tmp_path):
    from colony_zero import main

    monkeypatch.setattr(main.settings, "database_path", tmp_path / "security.sqlite3")
    headers = {"X-Colony-Operator-Token": OPERATOR_TOKEN}
    origin = {"origin": "http://127.0.0.1:5173", "host": "127.0.0.1:5173"}
    with TestClient(main.app, base_url="http://127.0.0.1:8000",
                    client=("127.0.0.1", 51000)) as client:
        assert client.get("/health").status_code == 200
        for path in ("/api/v1/agents", "/api/v1/memories", "/api/v1/events",
                     "/api/v1/messages", "/api/v1/session"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers=headers).status_code == 200
        assert client.post("/api/v1/demo/run").status_code == 401
        assert client.post("/api/v1/memories/search", json={}).status_code == 401
        assert client.get("/api/v1/agents", headers={**headers, "origin": "http://evil.example"}).status_code == 403
        assert client.get("/api/v1/agents", headers={**headers, "host": "localhost?evil"}).status_code == 400
        preflight = client.options("/api/v1/agents", headers={
            "origin": "http://127.0.0.1:5173", "access-control-request-method": "GET",
            "access-control-request-headers": "x-colony-operator-token",
        })
        assert preflight.status_code == 200
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/v1/colony", headers=origin.copy()):
                pass
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/v1/colony", headers=origin.copy(),
                                          subprotocols=["colony.v1", "colony.auth.wrong"]):
                pass
        with client.websocket_connect("/ws/v1/colony", headers=origin.copy(),
                                      subprotocols=["colony.v1", "colony.auth." + OPERATOR_TOKEN]) as ws:
            assert ws.accepted_subprotocol == "colony.v1"
            assert ws.receive_json()["type"] == "resync"
            ws.send_text("unexpected client command")
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1008
        assert client.portal.call(lambda: len(main.app.state.runtime.events.subscribers)) == 0
        reviewer = "reviewer_test_" + "b" * 48
        for invalid in (OPERATOR_TOKEN, " " * 48, "r" * 129):
            monkeypatch.setenv("COLONY_MEMORY_REVIEW_TOKEN", invalid)
            assert client.get("/api/v1/memory-publications", headers={
                **headers, "X-Colony-Reviewer-Token": invalid
            }).status_code == 503
        monkeypatch.setenv("COLONY_MEMORY_REVIEW_TOKEN", reviewer)
        assert client.get("/api/v1/memory-publications",
                          headers={"X-Colony-Reviewer-Token": reviewer}).status_code == 401
        assert client.get("/api/v1/memory-publications", headers=headers).status_code == 403
        assert client.get("/api/v1/memory-publications",
                          headers={**headers, "X-Colony-Reviewer-Token": reviewer}).status_code == 200
        monkeypatch.delenv("COLONY_OPERATOR_TOKEN")
        assert client.get("/api/v1/agents", headers=headers).status_code == 503
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/v1/colony", headers=origin.copy(),
                                          subprotocols=["colony.v1", "colony.auth." + OPERATOR_TOKEN]):
                pass
