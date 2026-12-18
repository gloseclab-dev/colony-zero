"""Windows-safe SQLite and isolated Groq mission cleanup regression tests."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from colony_zero.llm.errors import ProviderUnavailable
from colony_zero.llm.models import ProviderCapabilities, ProviderOutput, TokenUsage
from colony_zero.llm.gateway import LLMGateway
from colony_zero.llm.registry import ProviderConfiguration, ProviderRegistry
from colony_zero.mnemos import MNEMOS_MOCK_RESPONSE_V1
from colony_zero.analyst import ANALYST_MOCK_RESPONSE_V1
from colony_zero.architect import ARCHITECT_MOCK_RESPONSE_V1
from colony_zero.specter import SPECTER_MOCK_RESPONSE_V1
from colony_zero.sentinel import SENTINEL_MOCK_RESPONSE_V1
from colony_zero.settings import Settings
from colony_zero.storage import connect
from scripts.groq_mission_validation import run_isolated_mission


def test_connection_context_closes_cursor_and_handle_for_windows_deletion(tmp_path: Path):
    database = tmp_path / "validation.sqlite3"
    connection = connect(database)
    with connection as db:
        cursor = db.execute("SELECT 1")
        assert cursor.fetchone()[0] == 1

    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        cursor.fetchone()
    database.unlink()
    assert not database.exists()


class ControlledGroqProvider:
    provider_id = "groq"
    model = "openai/gpt-oss-20b"
    capabilities = ProviderCapabilities(
        structured_json=True, streaming=False, cancellation=True, local=False,
        usage_reporting=True, cost_reporting=False,
    )

    def __init__(self, outcome: str = "success"):
        self.outcome = outcome
        self.started = asyncio.Event()
        self.calls = 0

    async def infer(self, request, *, response_schema):
        self.calls += 1
        self.started.set()
        if self.outcome == "failure":
            raise ProviderUnavailable("controlled provider fixture failure")
        if self.outcome == "timeout":
            await asyncio.sleep(0.2)
        elif self.outcome == "cancel":
            await asyncio.Event().wait()
        title = response_schema.get("title")
        payload = {
            "SentinelResponseV1": SENTINEL_MOCK_RESPONSE_V1,
            "AnalystResponseV1": ANALYST_MOCK_RESPONSE_V1,
            "SpecterResponseV1": SPECTER_MOCK_RESPONSE_V1,
            "MnemosResponseV1": MNEMOS_MOCK_RESPONSE_V1,
            "ArchitectResponseV1": ARCHITECT_MOCK_RESPONSE_V1,
        }[title]
        return ProviderOutput(
            content=payload, provider_id=self.provider_id, model=self.model,
            usage=TokenUsage(input_tokens=12, output_tokens=8),
        )


def settings_for(tmp_path: Path, *, timeout: float = 1.0) -> Settings:
    return Settings(
        _env_file=None, mode="groq", groq_cloud_consent=True,
        llm_local_only=False, llm_timeout_seconds=timeout,
        task_timeout_seconds=20.0, database_path=tmp_path / "unused.sqlite3",
    )


def runtime_factory_for(provider: ControlledGroqProvider, seen_paths: list[Path]):
    def create(settings: Settings):
        from colony_zero.runtime import Runtime

        seen_paths.append(settings.database_path)
        registry = ProviderRegistry()
        registry.register(
            provider,
            ProviderConfiguration("groq", provider.model, False, True, True),
        )
        gateway = LLMGateway(
            registry, provider_id="groq", timeout_seconds=settings.llm_timeout_seconds,
            request_budget=10, max_output_tokens=512, local_only=False,
        )
        return Runtime(settings, llm_gateway=gateway)
    return create


@pytest.mark.parametrize("outcome,expected_code", [("success", 0), ("failure", 1), ("timeout", 1)])
@pytest.mark.asyncio
async def test_isolated_mission_removes_temp_database_after_terminal_outcomes(
    tmp_path: Path, outcome: str, expected_code: int
):
    provider = ControlledGroqProvider(outcome)
    paths: list[Path] = []
    report, code = await run_isolated_mission(
        settings_for(tmp_path, timeout=0.03 if outcome == "timeout" else 1.0),
        runtime_factory=runtime_factory_for(provider, paths),
    )
    assert code == expected_code
    assert paths and paths[0].name == "validation.sqlite3"
    assert not paths[0].parent.exists()
    assert report["cleanup_passed"] is True
    assert (report["mission_result_validated"] is True) == (outcome == "success")


@pytest.mark.asyncio
async def test_cancelled_isolated_mission_stops_runtime_before_temp_cleanup(tmp_path: Path):
    provider = ControlledGroqProvider("cancel")
    paths: list[Path] = []
    mission = asyncio.create_task(run_isolated_mission(
        settings_for(tmp_path), runtime_factory=runtime_factory_for(provider, paths),
    ))
    await asyncio.wait_for(provider.started.wait(), timeout=5)
    mission.cancel()
    with pytest.raises(asyncio.CancelledError):
        await mission
    assert paths
    assert not paths[0].parent.exists()


@pytest.mark.asyncio
async def test_cleanup_failure_does_not_replace_original_mission_exception(tmp_path: Path):
    import tempfile

    class FailingCleanup:
        instance = None

        def __init__(self, **kwargs):
            self.inner = tempfile.TemporaryDirectory(**kwargs)
            self.name = self.inner.name
            FailingCleanup.instance = self

        def cleanup(self):
            raise PermissionError("controlled cleanup failure")

    original = ValueError("controlled mission failure")

    def failing_runtime_factory(settings):
        raise original

    with pytest.raises(ValueError) as captured:
        await run_isolated_mission(
            settings_for(tmp_path), runtime_factory=failing_runtime_factory,
            temporary_directory_factory=FailingCleanup,
        )
    assert captured.value is original
    assert any("temporary_database_cleanup failure: PermissionError" in note
               for note in getattr(original, "__notes__", []))
    FailingCleanup.instance.inner.cleanup()


@pytest.mark.parametrize("response_mode", ["json_schema", "json_object"])
@pytest.mark.asyncio
async def test_groq_full_mission_validation_accepts_explicit_response_modes(
    monkeypatch, capsys, response_mode: str
):
    import scripts.groq_mission_validation as validation

    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-printed")
    configured = Settings(
        _env_file=None, mode="groq", llm_local_only=False,
        groq_cloud_consent=True, groq_response_mode=response_mode,
    )
    monkeypatch.setattr(validation, "Settings", lambda: configured)

    async def completed(settings):
        return ({"status": "fixture", "response_mode": settings.groq_response_mode}, 0)

    monkeypatch.setattr(validation, "run_isolated_mission", completed)
    assert await validation.run() == 0
    output = capsys.readouterr().out
    assert f'"response_mode": "{response_mode}"' in output
    assert "test-key-not-printed" not in output
