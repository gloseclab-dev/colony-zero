import pytest

from security_helpers import OPERATOR_TOKEN


@pytest.fixture(autouse=True)
def isolated_operator_credential(monkeypatch):
    monkeypatch.setenv("COLONY_OPERATOR_TOKEN", OPERATOR_TOKEN)
