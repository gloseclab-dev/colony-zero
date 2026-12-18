"""Explicit test-only operator credentials for isolated API clients."""
from fastapi.testclient import TestClient

OPERATOR_TOKEN = "test_only_operator_" + "a" * 48


class AuthorizedTestClient(TestClient):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("headers", {"X-Colony-Operator-Token": OPERATOR_TOKEN})
        super().__init__(*args, **kwargs)

    def websocket_connect(self, url, subprotocols=None, **kwargs):
        if subprotocols is None:
            subprotocols = ["colony.v1", "colony.auth." + OPERATOR_TOKEN]
        return super().websocket_connect(url, subprotocols=subprotocols, **kwargs)
