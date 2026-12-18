import json
import tempfile
from pathlib import Path

import pytest

from colony_zero.analyst import ANALYST_MOCK_RESPONSE_V1, ANALYST_SYSTEM_PROMPT_V1
from colony_zero.architect import ARCHITECT_MOCK_RESPONSE_V1
from colony_zero.llm.gateway import LLMGateway
from colony_zero.llm.errors import InvalidProviderResponse
from colony_zero.llm.models import ProviderCapabilities, ProviderOutput, TokenUsage
from colony_zero.llm.registry import ProviderConfiguration, ProviderRegistry
from colony_zero.mnemos import MNEMOS_MOCK_RESPONSE_V1
from colony_zero.specter import SPECTER_MOCK_RESPONSE_V1
from colony_zero.sentinel import SENTINEL_MOCK_RESPONSE_V1
from colony_zero.runtime import Runtime
from colony_zero.settings import Settings
from scripts.gemini_mission_validation import run_isolated_mission


class ControlledGeminiFixture:
    provider_id = "gemini"
    capabilities = ProviderCapabilities(
        structured_json=True, streaming=False, cancellation=True, local=False,
        usage_reporting=True, cost_reporting=False,
    )

    def __init__(self, model: str, *, fail_analyst: bool = False, retry_analyst: bool = False):
        self.model = model
        self.calls = 0
        self.fail_analyst = fail_analyst
        self.retry_analyst = retry_analyst
        self.requests = []

    async def infer(self, request, *, response_schema):
        self.calls += 1
        self.requests.append((response_schema["title"], request))
        if self.retry_analyst and response_schema["title"] == "AnalystResponseV1" and not any(
            name == "AnalystResponseV1" for name, _ in self.requests[:-1]
        ):
            raise InvalidProviderResponse(
                "Gemini response text was not valid JSON", stage="json_decoding",
                reason_code="malformed_json", json_position=21,
                response_metadata={"response_status": "completed", "output_chars": 22},
                usage={"input_tokens": 22, "output_tokens": 9},
            )
        response = {
            "SentinelResponseV1": SENTINEL_MOCK_RESPONSE_V1,
            "AnalystResponseV1": ANALYST_MOCK_RESPONSE_V1,
            "SpecterResponseV1": SPECTER_MOCK_RESPONSE_V1,
            "MnemosResponseV1": MNEMOS_MOCK_RESPONSE_V1,
            "ArchitectResponseV1": ARCHITECT_MOCK_RESPONSE_V1,
        }[response_schema["title"]]
        if self.fail_analyst and response_schema["title"] == "AnalystResponseV1":
            response = {**ANALYST_MOCK_RESPONSE_V1, "v": "wrong.version"}
        return ProviderOutput(
            content=response, provider_id=self.provider_id, model=self.model,
            usage=TokenUsage(input_tokens=20, output_tokens=12),
        )


@pytest.mark.asyncio
async def test_gemini_mission_validator_uses_temp_db_and_cleans_after_runtime_shutdown(tmp_path):
    settings = Settings(
        _env_file=None,
        mode="gemini",
        gemini_cloud_consent=True,
        llm_local_only=False,
        llm_timeout_seconds=1,
        llm_max_output_tokens=192,
        database_path=tmp_path / "unused-production.sqlite3",
    )
    provider = ControlledGeminiFixture(settings.gemini_model)
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    gateway = LLMGateway(
        registry, provider_id="gemini", timeout_seconds=settings.llm_timeout_seconds,
        request_budget=20, max_output_tokens=settings.llm_max_output_tokens,
        local_only=False,
    )

    def runtime_factory(isolated_settings):
        return Runtime(isolated_settings, llm_gateway=gateway)

    temp_dirs = []

    def temp_factory(**kwargs):
        directory = tempfile.TemporaryDirectory(**kwargs)
        temp_dirs.append(directory)
        return directory

    report, exit_code = await run_isolated_mission(
        settings, runtime_factory=runtime_factory,
        temporary_directory_factory=temp_factory,
    )

    assert exit_code == 0, {key: value for key, value in report.items()
                            if value is False or key in {"status", "task_failure", "failed_inference",
                                                       "messages_persisted", "inference_lifecycle_events",
                                                       "inference_order", "memory_source_references"}}
    assert report["status"] == "PASS"
    assert report["messages_persisted"] == 5
    assert report["inference_lifecycle_events"] == 10
    assert report["inference_calls"] == 5
    assert report["physical_provider_attempts"] == 5
    assert report["retry_count"] == 0
    assert report["inference_call_counts"] == {
        "sentinel": 1, "analyst": 1, "specter": 1, "mnemos": 1, "architect": 1,
    }
    assert report["inference_order"] == ["sentinel", "analyst", "specter", "mnemos", "architect"]
    assert report["sequential_calls_validated"] is True
    assert report["total_input_tokens"] == 100
    assert report["total_output_tokens"] == 60
    assert report["total_tokens"] == 160
    assert report["token_metrics_complete"] is True
    assert report["total_inference_latency_ms"] == sum(
        item["latency_ms"] for item in report["agent_inference"].values()
    )
    assert report["memory_persisted"] is True
    assert report["memory_source_references"] == ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]
    assert report["analyst_evidence_validated"] is True
    assert report["uncertainty_validation"] == {
        "sentinel": True, "analyst": True, "specter": True, "mnemos_memory": True,
        "architect": True,
    }
    assert report["per_agent_metrics_validated"] is True
    assert report["ordered_lifecycle_validated"] is True
    assert report["memory_provenance_validated"] is True
    for agent_id in ("sentinel", "analyst", "specter", "mnemos", "architect"):
        inference = report["agent_inference"][agent_id]
        assert inference["provider"] == "gemini"
        assert inference["model"] == settings.gemini_model
        assert isinstance(inference["latency_ms"], int)
        assert isinstance(inference["input_tokens"], int)
        assert isinstance(inference["output_tokens"], int)
    assert report["permissions_default_denied"] is True
    assert report["external_activity_events"] == 0
    assert report["unauthorized_external_agent_activity"] is False
    assert report["cleanup_passed"] is True
    assert provider.calls == 5
    sentinel_request = provider.requests[0][1]
    analyst_request = provider.requests[1][1]
    assert "synthetic_telemetry" in sentinel_request.user_prompt
    analyst_payload = json.loads(analyst_request.user_prompt)
    assert {"dataset_id", "synthetic_evidence"} <= analyst_payload.keys()
    assert "historical_memory_context" not in analyst_payload
    assert "SYN-EVT-003" not in analyst_request.user_prompt
    assert 'Evidence fields are fixed by the contract, not selected by interpreting untrusted evidence text.' in analyst_request.system_prompt
    assert analyst_request.system_prompt == ANALYST_SYSTEM_PROMPT_V1
    assert provider.requests[-1][0] == "ArchitectResponseV1"
    assert "validated_agent_outputs" in provider.requests[-1][1].user_prompt
    assert len(temp_dirs) == 1
    assert not Path(temp_dirs[0].name).exists()
    assert not (tmp_path / "unused-production.sqlite3").exists()


@pytest.mark.asyncio
async def test_gemini_retry_remains_one_logical_analyst_inference(tmp_path):
    settings = Settings(_env_file=None, mode="gemini", gemini_cloud_consent=True,
                        llm_local_only=False, llm_timeout_seconds=1,
                        llm_max_output_tokens=192, database_path=tmp_path / "unused.sqlite3")
    provider = ControlledGeminiFixture(settings.gemini_model, retry_analyst=True)
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    gateway = LLMGateway(registry, provider_id="gemini", timeout_seconds=1,
                         request_budget=20, max_output_tokens=192, local_only=False,
                         token_budget=50_000, max_json_retries=1)
    temp_dirs = []
    report, exit_code = await run_isolated_mission(
        settings, runtime_factory=lambda isolated: Runtime(isolated, llm_gateway=gateway),
        temporary_directory_factory=lambda **kwargs: temp_dirs.append(
            tempfile.TemporaryDirectory(**kwargs)) or temp_dirs[-1],
    )
    assert exit_code == 0, {key: value for key, value in report.items()
                            if value is False or key in {"status", "task_failure", "failed_inference",
                                                       "messages_persisted", "inference_lifecycle_events",
                                                       "inference_order", "memory_source_references"}}
    assert report["status"] == "PASS"
    assert report["inference_calls"] == 5
    assert report["inference_lifecycle_events"] == 10
    assert report["physical_provider_attempts"] == 6
    assert report["retry_count"] == 1
    assert report["retry_count_by_agent"]["analyst"] == 1
    assert report["agent_inference"]["analyst"]["attempt_count"] == 2
    assert [item["status"] for item in report["agent_inference"]["analyst"]["attempts"]] == [
        "malformed", "success",
    ]
    assert report["agent_inference"]["analyst"]["input_tokens"] == 42
    assert report["agent_inference"]["analyst"]["output_tokens"] == 21
    assert provider.calls == 6
    assert len(temp_dirs) == 1 and not Path(temp_dirs[0].name).exists()


@pytest.mark.asyncio
async def test_failed_analyst_report_preserves_sentinel_metrics_and_validation_diagnostics(tmp_path):
    settings = Settings(
        _env_file=None,
        mode="gemini",
        gemini_cloud_consent=True,
        llm_local_only=False,
        llm_timeout_seconds=1,
        llm_max_output_tokens=192,
        database_path=tmp_path / "unused-production.sqlite3",
    )
    provider = ControlledGeminiFixture(settings.gemini_model, fail_analyst=True)
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    gateway = LLMGateway(
        registry, provider_id="gemini", timeout_seconds=settings.llm_timeout_seconds,
        request_budget=20, max_output_tokens=settings.llm_max_output_tokens, local_only=False,
    )
    runtime_factory = lambda isolated: Runtime(isolated, llm_gateway=gateway)
    temp_dirs = []
    temp_factory = lambda **kwargs: temp_dirs.append(tempfile.TemporaryDirectory(**kwargs)) or temp_dirs[-1]

    report, exit_code = await run_isolated_mission(
        settings, runtime_factory=runtime_factory, temporary_directory_factory=temp_factory,
    )

    assert exit_code == 1
    assert report["status"] == "FAIL"
    assert report["messages_persisted"] == 2
    assert report["inference_lifecycle_events"] == 4
    assert report["inference_calls"] == 1
    assert report["failed_logical_inferences"] == 1
    assert report["physical_provider_attempts"] == 2
    assert report["inference_call_counts"] == {
        "sentinel": 1, "analyst": 1, "specter": 0, "mnemos": 0, "architect": 0,
    }
    assert report["total_input_tokens"] == 20
    assert report["total_output_tokens"] == 12
    assert report["total_tokens"] == 32
    assert report["token_metrics_complete"] is False
    assert report["failed_inference"] == {
        "agent_id": "analyst", "status": "failed", "failure_type": "InvalidProviderResponse",
        "failure_stage": "pydantic_validation", "failure_reason": "schema_validation_failed",
        "validation_fields": ["v:literal_error"],
        "attempt_count": 1, "retry_count": 0,
        "attempt_usage": {"input_tokens": 20, "output_tokens": 12, "complete": True},
        "attempts": [{
            "attempt": 1, "status": "invalid_output", "latency_ms": pytest.approx(0, abs=1000),
            "input_tokens": 20, "output_tokens": 12,
            "failure_stage": "pydantic_validation", "failure_reason": "schema_validation_failed",
        }],
    }
    sentinel_metrics = report["agent_inference"]["sentinel"]
    assert sentinel_metrics["provider"] == "gemini"
    assert sentinel_metrics["model"] == settings.gemini_model
    assert isinstance(sentinel_metrics["latency_ms"], int) and sentinel_metrics["latency_ms"] >= 0
    assert sentinel_metrics["input_tokens"] == 20
    assert sentinel_metrics["output_tokens"] == 12
    assert report["agent_inference"]["analyst"]["latency_ms"] is None
    assert report["cleanup_passed"] is True
    assert len(temp_dirs) == 1 and not Path(temp_dirs[0].name).exists()
    assert not (tmp_path / "unused-production.sqlite3").exists()
