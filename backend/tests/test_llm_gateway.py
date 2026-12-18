import asyncio
import copy
import json

import pytest
from pydantic import BaseModel, ConfigDict

from colony_zero.llm.errors import (
    CloudConsentRequired,
    InvalidProviderResponse,
    ProviderAuthenticationError,
    ProviderRateLimited,
    ProviderRequestRejected,
    ProviderTimeout,
    RequestBudgetExceeded,
)
from colony_zero.llm.gateway import LLMGateway
from colony_zero.llm.gemini import GeminiProvider, normalize_gemini_schema
from colony_zero.llm.models import InferenceRequest, ProviderCapabilities, ProviderOutput, TokenUsage
from colony_zero.llm.providers import GroqProvider, MockProvider, OllamaProvider
from colony_zero.llm.registry import ProviderConfiguration, ProviderRegistry, build_llm_gateway
from colony_zero.settings import Settings


class SmokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    count: int


class FixtureProvider:
    provider_id = "fixture"
    model = "fixture-v1"
    capabilities = ProviderCapabilities(
        structured_json=True, streaming=False, cancellation=True, local=True,
        usage_reporting=True, cost_reporting=True,
    )

    def __init__(self, outcome=None):
        self.outcome = outcome
        self.active = 0
        self.max_active = 0

    async def infer(self, request, *, response_schema):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if isinstance(self.outcome, Exception):
                raise self.outcome
            if callable(self.outcome):
                return await self.outcome(request, response_schema)
            if self.outcome is not None:
                await self.outcome.wait()
            return ProviderOutput(
                content={"status": "ok", "count": 1},
                provider_id=self.provider_id, model=self.model,
            )
        finally:
            self.active -= 1


def gateway(provider, *, budget=10, timeout=1.0, local_only=True):
    registry = ProviderRegistry()
    registry.register(
        provider,
        ProviderConfiguration(provider.provider_id, provider.model, provider.capabilities.local,
                              not provider.capabilities.local, True),
    )
    return LLMGateway(registry, provider_id=provider.provider_id, timeout_seconds=timeout,
                      request_budget=budget, max_output_tokens=128, local_only=local_only)


def request():
    return InferenceRequest(system_prompt="Return validated structured fixture data.",
                            user_prompt="Use no external data.", max_output_tokens=32)


@pytest.mark.asyncio
async def test_mock_provider_is_deterministic_and_schema_validated():
    settings = Settings(_env_file=None)
    service = build_llm_gateway(settings)
    first, first_meta = await service.infer(request(), SmokeResult)
    second, second_meta = await service.infer(request(), SmokeResult)
    assert first == second == SmokeResult(status="", count=0)
    assert first_meta.model == "deterministic-mock-v1"
    assert first_meta.provider_id == "mock"
    assert first_meta.estimated_cost is None
    assert second_meta.latency_ms >= 0


@pytest.mark.asyncio
async def test_structured_output_validation_rejects_malformed_provider_data():
    async def malformed(req, schema):
        return ProviderOutput(content={"status": "ok", "count": "not-an-int", "secret": "x"},
                              provider_id="fixture", model="fixture-v1")

    with pytest.raises(InvalidProviderResponse, match="Pydantic schema"):
        await gateway(FixtureProvider(malformed)).infer(request(), SmokeResult)


@pytest.mark.asyncio
async def test_gateway_reports_only_sanitized_pydantic_field_paths():
    async def malformed(req, schema):
        return ProviderOutput(
            content={"status": "ok", "count": "sensitive-input-value", "private secret": "hidden"},
            provider_id="fixture", model="fixture-v1",
        )

    with pytest.raises(InvalidProviderResponse) as caught:
        await gateway(FixtureProvider(malformed)).infer(request(), SmokeResult)
    assert caught.value.stage == "pydantic_validation"
    assert caught.value.reason_code == "schema_validation_failed"
    assert "count:int_parsing" in caught.value.validation_fields
    assert "unrecognized_field:extra_forbidden" in caught.value.validation_fields
    assert "sensitive-input-value" not in str(caught.value)
    assert "private secret" not in " ".join(caught.value.validation_fields)


@pytest.mark.asyncio
async def test_analyst_literal_mismatch_diagnostics_cover_all_eight_allowlisted_fields():
    from colony_zero.analyst import ANALYST_MOCK_RESPONSE_V1, AnalystResponseV1

    invalid = copy.deepcopy(ANALYST_MOCK_RESPONSE_V1)
    invalid.update({
        "v": "analyst.v99",
        "b": {**invalid["b"], "q": "medium"},
        "s": {**invalid["s"], "q": "medium"},
        "n": {**invalid["n"], "q": "medium"},
        "i": "present", "x": "known", "t": "benign", "z": "established",
    })
    original_invalid = copy.deepcopy(invalid)

    async def response(req, schema):
        return ProviderOutput(content=invalid, provider_id="fixture", model="fixture-v1")

    with pytest.raises(InvalidProviderResponse) as caught:
        await gateway(FixtureProvider(response)).infer(request(), AnalystResponseV1)

    assert caught.value.stage == "pydantic_validation"
    assert {field for field, _, _ in caught.value.literal_mismatches} == {
        "v", "b.q", "s.q", "n.q", "i", "x", "t", "z",
    }
    assert len(caught.value.literal_mismatches) == 8
    assert {field: expected for field, expected, _ in caught.value.literal_mismatches} == {
        "v": "analyst.v1", "b.q": "low", "s.q": "low", "n.q": "low",
        "i": "missing", "x": "unknown", "t": "unknown", "z": "unestablished",
    }
    assert {field: received for field, _, received in caught.value.literal_mismatches} == {
        "v": "analyst.v99", "b.q": "medium", "s.q": "medium", "n.q": "medium",
        "i": "present", "x": "known", "t": "benign", "z": "established",
    }
    assert invalid == original_invalid  # no value is repaired or replaced


def test_gemini_schema_normalizes_const_to_singleton_enums_without_mutating_pydantic_schema():
    from colony_zero.analyst import AnalystResponseV1

    original = AnalystResponseV1.model_json_schema()
    normalized = normalize_gemini_schema(original)
    assert original["properties"]["v"]["const"] == "analyst.v1"
    assert normalized["properties"]["v"]["enum"] == ["analyst.v1"]
    assert "const" not in normalized["properties"]["v"]
    assert normalized["properties"]["b"]["$ref"] == "#/$defs/BurstFindingV1"
    assert normalized["properties"]["s"]["$ref"] == "#/$defs/SequenceFindingV1"
    assert normalized["$defs"]["BurstFindingV1"]["properties"]["q"]["enum"] == ["low"]
    assert normalized["$defs"]["SequenceFindingV1"]["properties"]["e1"]["enum"] == ["SYN-EVT-001"]
    assert normalized["$defs"]["SequenceFindingV1"]["properties"]["e2"]["enum"] == ["SYN-EVT-002"]

    def all_const_removed(node):
        if isinstance(node, dict):
            assert "const" not in node
            for value in node.values():
                all_const_removed(value)
        elif isinstance(node, list):
            for value in node:
                all_const_removed(value)

    all_const_removed(normalized)


@pytest.mark.asyncio
async def test_provider_unavailable_does_not_silently_fallback_to_mock():
    from colony_zero.llm.errors import ProviderUnavailable

    selected = FixtureProvider(ProviderUnavailable("offline"))
    with pytest.raises(ProviderUnavailable):
        await gateway(selected).infer(request(), SmokeResult)
    assert selected.active == 0


@pytest.mark.asyncio
async def test_gateway_timeout_and_cancellation_release_single_request_slot():
    async def slow(req, schema):
        await asyncio.sleep(2)

    service = gateway(FixtureProvider(slow), timeout=0.02)
    with pytest.raises(ProviderTimeout):
        await service.infer(request(), SmokeResult)
    assert service.registry.get("fixture").active == 0

    started = asyncio.Event()

    async def cancellable(req, schema):
        started.set()
        await asyncio.Event().wait()

    service = gateway(FixtureProvider(cancellable))
    pending = asyncio.create_task(service.infer(request(), SmokeResult))
    await started.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert service.registry.get("fixture").active == 0


@pytest.mark.asyncio
async def test_gateway_serializes_concurrent_calls_and_enforces_request_budget():
    provider = FixtureProvider()
    service = gateway(provider, budget=2)
    await asyncio.gather(*(service.infer(request(), SmokeResult) for _ in range(2)))
    assert provider.max_active == 1
    assert service.requests_remaining == 0
    with pytest.raises(RequestBudgetExceeded):
        await service.infer(request(), SmokeResult)


def test_ollama_provider_rejects_non_loopback_urls():
    with pytest.raises(ValueError, match="loopback"):
        OllamaProvider("https://example.invalid:11434", "model", 4096, 10)
    with pytest.raises(ValueError, match="loopback"):
        OllamaProvider("http://192.0.2.1:11434", "model", 4096, 10)


@pytest.mark.asyncio
async def test_ollama_transport_unavailable_is_reported_without_fallback(monkeypatch):
    import httpx
    from colony_zero.llm.errors import ProviderUnavailable
    from colony_zero.llm import providers

    transport = httpx.MockTransport(
        lambda request: (_ for _ in ()).throw(httpx.ConnectError("offline", request=request))
    )
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: client_class(transport=transport, **kwargs))
    adapter = OllamaProvider("http://127.0.0.1:11434", "fixture-model", 4096, 1)
    with pytest.raises(ProviderUnavailable, match="unavailable"):
        await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())


@pytest.mark.asyncio
async def test_ollama_provider_captures_native_timings_keep_alive_and_context_usage(monkeypatch):
    import json
    import httpx
    from colony_zero.llm import providers

    captured = {}

    def respond(req):
        captured.update(json.loads(req.content))
        return httpx.Response(200, json={
            "model": "fixture-model",
            "message": {"content": '{"status":"ok","count":1}'},
            "prompt_eval_count": 8,
            "eval_count": 4,
            "total_duration": 2_000_000_000,
            "load_duration": 500_000_000,
            "prompt_eval_duration": 1_000_000_000,
            "eval_duration": 500_000_000,
        })

    transport = httpx.MockTransport(respond)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    adapter = OllamaProvider("http://127.0.0.1:11434", "fixture-model", 4096, 10, "5m")
    output = await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())
    assert captured["keep_alive"] == "5m"
    assert output.usage.input_tokens == 8 and output.usage.output_tokens == 4
    assert output.provider_timings.total_duration_ms == 2000
    assert output.provider_timings.load_duration_ms == 500
    assert output.provider_timings.prompt_eval_duration_ms == 1000
    assert output.provider_timings.eval_duration_ms == 500
    assert output.provider_timings.prompt_eval_tokens_per_second == 8
    assert output.provider_timings.eval_tokens_per_second == 8
    assert output.provider_timings.context_window_tokens == 4096
    assert output.provider_timings.input_context_utilization_pct == pytest.approx(8 * 100 / 4096)


def test_cloud_registry_requires_explicit_consent_and_local_only_rejects_remote():
    remote = FixtureProvider()
    remote.provider_id = "future-cloud"
    remote.capabilities = ProviderCapabilities(
        structured_json=True, streaming=True, cancellation=True, local=False,
        usage_reporting=True, cost_reporting=True,
    )
    registry = ProviderRegistry()
    registry.register(remote, ProviderConfiguration("future-cloud", remote.model, False, True, True))
    with pytest.raises(CloudConsentRequired):
        registry.get("future-cloud")
    with pytest.raises(ValueError, match="Local-only"):
        asyncio.run(LLMGateway(registry, provider_id="future-cloud", timeout_seconds=1,
                               request_budget=1, local_only=True)
                    .infer(request(), SmokeResult, cloud_consent=True))
    with pytest.raises(CloudConsentRequired):
        asyncio.run(LLMGateway(registry, provider_id="future-cloud", timeout_seconds=1,
                               request_budget=1, local_only=False)
                    .infer(request(), SmokeResult))


def test_explicit_ollama_mode_selects_ollama_without_fallback():
    settings = Settings(_env_file=None, mode="ollama")
    service = build_llm_gateway(settings)
    assert service.provider_id == "ollama"
    assert service.registry.get("ollama").model == "llama3:8b-instruct-q4_K_M"
    assert service.registry.get("ollama").keep_alive == "5m"
    assert settings.llm_timeout_seconds == 180
    assert service.max_output_tokens == 512


def test_keep_alive_setting_accepts_bounded_duration_and_rejects_invalid_values():
    assert Settings(_env_file=None, ollama_keep_alive="10m").ollama_keep_alive == "10m"
    with pytest.raises(ValueError, match="KEEP_ALIVE"):
        Settings(_env_file=None, ollama_keep_alive="forever")


@pytest.mark.asyncio
async def test_groq_provider_uses_fixed_https_strict_schema_and_safe_usage(monkeypatch):
    import httpx
    import json
    from colony_zero.llm import providers

    captured = {}
    monkeypatch.setenv("GROQ_API_KEY", "test-secret-value")

    def respond(req):
        captured["url"] = str(req.url)
        captured["authorization"] = req.headers.get("authorization")
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": '{"status":"ok","count":1}'}}],
            "usage": {
                "prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17,
                "prompt_time": 0.2, "completion_time": 0.5, "total_time": 0.7,
            },
        })

    transport = httpx.MockTransport(respond)
    client_class = httpx.AsyncClient

    def build_client(**kwargs):
        captured["trust_env"] = kwargs.get("trust_env")
        captured["follow_redirects"] = kwargs.get("follow_redirects")
        return client_class(transport=transport, **kwargs)

    monkeypatch.setattr(providers.httpx, "AsyncClient", build_client)
    adapter = GroqProvider("openai/gpt-oss-20b", timeout_seconds=10)
    output = await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())

    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["trust_env"] is False and captured["follow_redirects"] is False
    assert captured["authorization"] == "Bearer test-secret-value"
    assert captured["body"]["response_format"]["type"] == "json_schema"
    assert captured["body"]["response_format"]["json_schema"]["strict"] is True
    assert captured["body"]["max_completion_tokens"] == 32
    assert captured["body"]["reasoning_effort"] == "low"
    assert captured["body"]["include_reasoning"] is False
    assert "reasoning_format" not in captured["body"]
    assert "temperature" not in captured["body"]
    assert "n" not in captured["body"]
    schema_sent = captured["body"]["response_format"]["json_schema"]["schema"]
    assert "title" not in schema_sent
    assert "title" not in schema_sent["properties"]["status"]
    assert "tools" not in captured["body"]
    assert output.provider_id == "groq" and output.model == "openai/gpt-oss-20b"
    assert output.usage.input_tokens == 12 and output.usage.output_tokens == 5
    assert output.provider_timings.total_duration_ms == 700
    assert output.provider_timings.prompt_eval_tokens_per_second == 60
    assert output.provider_timings.eval_tokens_per_second == 10
    assert output.estimated_cost is None
    assert "test-secret-value" not in repr(output)


@pytest.mark.asyncio
async def test_groq_missing_key_and_http_errors_are_sanitized(monkeypatch, caplog):
    import httpx
    from colony_zero.llm.errors import ProviderUnavailable
    from colony_zero.llm import providers

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    adapter = GroqProvider()
    with pytest.raises(ProviderUnavailable, match="not configured") as missing:
        await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())
    assert "test-secret-value" not in str(missing.value)

    monkeypatch.setenv("GROQ_API_KEY", "fake-secret-echo")
    transport = httpx.MockTransport(
        lambda req: httpx.Response(401, json={"error": "fake-secret-echo rejected"})
    )
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    with pytest.raises(ProviderAuthenticationError) as rejected:
        await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())
    assert "fake-secret-echo" not in str(rejected.value)
    assert "fake-secret-echo" not in caplog.text


@pytest.mark.asyncio
async def test_groq_rate_limit_and_timeout_are_classified_without_remote_details(monkeypatch):
    import httpx
    from colony_zero.llm.errors import ProviderRateLimited, ProviderUnavailable
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-rate-limit-key")
    client_class = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(429, json={
        "error": {"message": "private account details fake-rate-limit-key"},
    }))
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    with pytest.raises(ProviderRateLimited, match="HTTP 429") as limited:
        await GroqProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    assert "private account details" not in str(limited.value)

    async def timeout_transport(req):
        raise httpx.ReadTimeout("private prompt/key timeout detail", request=req)

    transport = httpx.MockTransport(timeout_transport)
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    with pytest.raises(ProviderUnavailable, match="timed out") as timed_out:
        await GroqProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    assert "private prompt" not in str(timed_out.value)


@pytest.mark.asyncio
async def test_groq_400_is_request_rejected_with_safe_schema_diagnostics(monkeypatch, caplog):
    import httpx
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-test-key-400")
    raw_private_message = "schema rejected while processing secret-prompt-fragment fake-test-key-400"
    transport = httpx.MockTransport(lambda req: httpx.Response(400, json={
        "error": {
            "message": raw_private_message,
            "type": "invalid_request_error",
            "code": "invalid_json_schema",
            "param": "response_format.json_schema",
        }
    }))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    adapter = GroqProvider()
    with pytest.raises(ProviderRequestRejected) as rejected:
        await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())

    diagnostic = str(rejected.value)
    assert "HTTP 400" in diagnostic
    assert "category=structured_output_schema" in diagnostic
    assert "type=invalid_request_error" in diagnostic
    assert "code=invalid_json_schema" in diagnostic
    assert "param=response_format.json_schema" in diagnostic
    assert raw_private_message not in diagnostic
    assert "secret-prompt-fragment" not in diagnostic
    assert "fake-test-key-400" not in diagnostic
    assert raw_private_message not in caplog.text
    assert "fake-test-key-400" not in caplog.text


@pytest.mark.asyncio
async def test_groq_json_validate_failed_is_classified_without_failed_generation(monkeypatch, caplog):
    import httpx
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-validation-key")
    secret_echo = "private generated text fake-validation-key"
    transport = httpx.MockTransport(lambda req: httpx.Response(400, json={
        "error": {
            "message": secret_echo,
            "type": "invalid_request_error",
            "code": "json_validate_failed",
            "failed_generation": secret_echo,
        }
    }))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    with pytest.raises(ProviderRequestRejected) as rejected:
        await GroqProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    diagnostic = str(rejected.value)
    assert "category=generated_json_validation" in diagnostic
    assert "code=json_validate_failed" in diagnostic
    assert "private generated text" not in diagnostic
    assert "private generated text" not in caplog.text
    assert "fake-validation-key" not in diagnostic + caplog.text


@pytest.mark.asyncio
async def test_groq_output_parse_failed_is_classified_without_failed_generation(monkeypatch, caplog):
    import httpx
    from colony_zero.llm import providers
    from colony_zero.llm.errors import ProviderRequestRejected

    monkeypatch.setenv("GROQ_API_KEY", "fake-output-parse-key")
    secret_echo = "secret raw completion fake-output-parse-key"
    transport = httpx.MockTransport(lambda req: httpx.Response(400, json={
        "error": {
            "message": "safe provider summary", "type": "invalid_request_error",
            "code": "output_parse_failed", "param": "response_format",
            "failed_generation": secret_echo,
        }
    }))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    with pytest.raises(ProviderRequestRejected) as rejected:
        await GroqProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    diagnostic = str(rejected.value)
    assert "category=generated_output_parse" in diagnostic
    assert "code=output_parse_failed" in diagnostic
    assert "secret raw completion" not in diagnostic + caplog.text
    assert "fake-output-parse-key" not in diagnostic + caplog.text


@pytest.mark.asyncio
async def test_groq_malformed_response_is_rejected_and_cancellation_propagates(monkeypatch):
    import httpx
    from colony_zero.llm.errors import InvalidProviderResponse
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-test-key")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={
        "choices": [{"message": {"content": "not-json"}}], "usage": {},
    }))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    adapter = GroqProvider()
    with pytest.raises(InvalidProviderResponse, match="structured JSON"):
        await adapter.infer(request(), response_schema=SmokeResult.model_json_schema())

    entered = asyncio.Event()

    async def wait_forever(req):
        entered.set()
        await asyncio.Event().wait()

    transport = httpx.MockTransport(wait_forever)
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    pending = asyncio.create_task(adapter.infer(request(), response_schema=SmokeResult.model_json_schema()))
    await entered.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending


@pytest.mark.asyncio
async def test_groq_gateway_requires_both_cloud_consent_and_local_only_opt_out(monkeypatch):
    from colony_zero.llm.errors import CloudConsentRequired

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    local_settings = Settings(_env_file=None, llm_local_only=True)
    blocked = build_llm_gateway(local_settings, provider_id="groq")
    with pytest.raises(ValueError, match="Local-only"):
        await blocked.infer(request(), SmokeResult, cloud_consent=True)

    cloud_settings = Settings(_env_file=None, llm_local_only=False)
    selected = build_llm_gateway(cloud_settings, provider_id="groq")
    assert selected.provider_id == "groq"
    with pytest.raises(CloudConsentRequired):
        await selected.infer(request(), SmokeResult)
    assert build_llm_gateway(Settings(_env_file=None)).provider_id == "mock"


def test_groq_smoke_schema_uses_strict_mode_compatible_required_enums():
    from scripts.groq_smoke import GroqSmokeResponse

    schema = GroqSmokeResponse.model_json_schema()
    assert set(schema["required"]) == {"status", "evidence_ids", "confidence"}
    assert schema["additionalProperties"] is False
    assert schema["properties"]["status"]["enum"] == ["ok"]
    assert schema["properties"]["confidence"]["enum"] == ["low"]
    assert "const" not in schema["properties"]["status"]


def test_groq_mode_and_reasoning_effort_are_explicitly_configurable():
    assert Settings(_env_file=None).groq_response_mode == "json_schema"
    assert Settings(_env_file=None).groq_reasoning_effort == "low"
    assert Settings(_env_file=None, groq_response_mode="json_object").groq_response_mode == "json_object"
    with pytest.raises(ValueError):
        Settings(_env_file=None, groq_response_mode="automatic_fallback")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,expected_format", [
    ("json_schema", "json_schema"),
    ("json_object", "json_object"),
])
async def test_groq_response_mode_is_explicit_and_gateway_validates_pydantic(
    monkeypatch, mode, expected_format,
):
    import httpx
    import json
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-mode-test-key")
    captured = {}

    def respond(req):
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": '{"status":"ok","count":1}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8},
        })

    transport = httpx.MockTransport(respond)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    configured = Settings(_env_file=None, llm_local_only=False, groq_response_mode=mode)
    service = build_llm_gateway(configured, provider_id="groq")
    parsed, metadata = await service.infer(request(), SmokeResult, cloud_consent=True)

    assert parsed == SmokeResult(status="ok", count=1)
    assert metadata.provider_id == "groq"
    assert captured["body"]["response_format"]["type"] == expected_format
    if mode == "json_schema":
        assert captured["body"]["response_format"]["json_schema"]["strict"] is True
    else:
        assert captured["body"]["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_groq_json_object_mode_still_rejects_wrong_pydantic_shape(monkeypatch):
    import httpx
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-mode-test-key")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={
        "model": "openai/gpt-oss-20b",
        "choices": [{"message": {"content": '{"status":"ok","count":"wrong"}'}}],
        "usage": {},
    }))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    service = build_llm_gateway(
        Settings(_env_file=None, llm_local_only=False, groq_response_mode="json_object"),
        provider_id="groq",
    )
    with pytest.raises(InvalidProviderResponse, match="Pydantic schema"):
        await service.infer(request(), SmokeResult, cloud_consent=True)


@pytest.mark.asyncio
async def test_groq_text_diagnostic_has_no_response_format_and_is_schema_validated(monkeypatch):
    import httpx
    import json
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-text-test-key")
    captured = {}

    def respond(req):
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": "Fictional diagnostic response."}}],
            "usage": {},
        })

    transport = httpx.MockTransport(respond)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    from scripts.groq_diagnostics import TextProbe

    service = build_llm_gateway(
        Settings(_env_file=None, llm_local_only=False), provider_id="groq"
    )
    parsed, metadata = await service.infer_text(request(), TextProbe, cloud_consent=True)
    assert parsed.text == "Fictional diagnostic response."
    assert metadata.provider_id == "groq"
    assert "response_format" not in captured["body"]


def test_actual_intelligent_agent_schemas_expand_refs_and_normalize_to_groq_subset():
    from colony_zero.architect import ArchitectResponseV1
    from colony_zero.analyst import AnalystResponseV1
    from colony_zero.mnemos import MnemosResponseV1
    from colony_zero.specter import SpecterResponseV1
    from colony_zero.sentinel import SentinelResponseV1
    from colony_zero.llm.providers import _groq_normalize_schema

    def inspect(node):
        if isinstance(node, dict):
            assert "const" not in node
            assert "$ref" not in node
            assert "$defs" not in node
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
                assert set(node.get("required", [])) == set(node.get("properties", {}))
            for value in node.values():
                inspect(value)
        elif isinstance(node, list):
            for value in node:
                inspect(value)

    for response_model in (SentinelResponseV1, AnalystResponseV1, SpecterResponseV1, MnemosResponseV1, ArchitectResponseV1):
        normalized = _groq_normalize_schema(response_model.model_json_schema())
        inspect(normalized)
        assert "enum" in str(normalized)

    analyst = _groq_normalize_schema(AnalystResponseV1.model_json_schema())
    assert analyst["properties"]["b"]["properties"]["e"]["enum"] == ["SYN-EVT-001"]
    assert analyst["properties"]["s"]["properties"]["e2"]["enum"] == ["SYN-EVT-002"]


@pytest.mark.asyncio
async def test_groq_emits_actual_agent_schemas_in_strict_compatible_format(monkeypatch):
    import httpx
    import json
    from colony_zero.analyst import AnalystResponseV1
    from colony_zero.architect import ArchitectResponseV1
    from colony_zero.mnemos import MnemosResponseV1
    from colony_zero.specter import SpecterResponseV1
    from colony_zero.sentinel import SentinelResponseV1
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-agent-schema-key")
    captured = []

    def respond(req):
        captured.append(json.loads(req.content))
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": "{}"}}], "usage": {},
        })

    transport = httpx.MockTransport(respond)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=transport, **kwargs))
    adapter = GroqProvider("openai/gpt-oss-20b", response_mode="json_schema")
    for response_model in (SentinelResponseV1, AnalystResponseV1, SpecterResponseV1, MnemosResponseV1, ArchitectResponseV1):
        await adapter.infer(request(), response_schema=response_model.model_json_schema())

    assert [item["response_format"]["json_schema"]["name"] for item in captured] == [
        "SentinelResponseV1", "AnalystResponseV1", "SpecterResponseV1", "MnemosResponseV1",
        "ArchitectResponseV1",
    ]
    for item, version in zip(captured, ("sentinel.v1", "analyst.v1", "specter.v1", "mnemos.v1", "architect.v1"), strict=True):
        schema = item["response_format"]["json_schema"]["schema"]
        assert item["response_format"]["json_schema"]["strict"] is True
        assert "const" not in json.dumps(schema)
        assert "$ref" not in json.dumps(schema)
        assert "$defs" not in json.dumps(schema)
        assert schema["properties"]["v"]["enum"] == [version]


@pytest.mark.asyncio
async def test_groq_json_object_adds_actual_schema_contract_to_prompt(monkeypatch):
    import httpx
    import json
    from colony_zero.analyst import AnalystResponseV1
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-object-contract-key")
    captured = {}

    def respond(req):
        captured["body"] = json.loads(req.content)
        content = {
            "v": "analyst.v1", "b": {"e": "SYN-EVT-001", "q": "low"},
            "s": {"e1": "SYN-EVT-001", "e2": "SYN-EVT-002", "q": "low"},
            "n": {"e1": "SYN-EVT-001", "e2": "SYN-EVT-002", "q": "low"},
            "i": "missing", "x": "unknown", "t": "unknown", "z": "unestablished",
            "r": "review_local", "a": "no_external_action",
        }
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": json.dumps(content)}}], "usage": {},
        })

    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(respond), **kwargs
    ))
    adapter = GroqProvider("openai/gpt-oss-20b", response_mode="json_object")
    output = await adapter.infer(request(), response_schema=AnalystResponseV1.model_json_schema())
    assert output.content["v"] == "analyst.v1"
    body = captured["body"]
    assert body["response_format"] == {"type": "json_object"}
    assert "exact output contract" in body["messages"][0]["content"]
    assert '"e2":{"type":"string","enum":["SYN-EVT-002"]}' in body["messages"][0]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["json_schema", "json_object"])
async def test_actual_agent_schemas_validate_evidence_and_provenance_in_each_mode(monkeypatch, mode):
    import json
    import httpx
    from colony_zero.analyst import (
        ANALYST_MOCK_RESPONSE_V1, ANALYST_SYSTEM_PROMPT_V1, AnalystResponseV1,
        normalize_analyst_result, project_relevant_evidence, validate_analyst_evidence,
    )
    from colony_zero.mnemos import (
        MNEMOS_MOCK_RESPONSE_V1, MNEMOS_SYSTEM_PROMPT_V1, MnemosResponseV1,
        validate_memory_entry,
    )
    from colony_zero.llm import providers

    monkeypatch.setenv("GROQ_API_KEY", "fake-actual-schema-key")
    dataset = json.loads(Settings(_env_file=None).synthetic_dataset_path.read_text(encoding="utf-8"))
    analyst_evidence = project_relevant_evidence(dataset)
    responses = [ANALYST_MOCK_RESPONSE_V1, MNEMOS_MOCK_RESPONSE_V1]
    captured = []

    def respond(req):
        captured.append(json.loads(req.content))
        payload = responses.pop(0)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 24, "completion_tokens": 18},
        })

    client_class = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(respond), **kwargs
    ))
    settings = Settings(
        _env_file=None, mode="groq", llm_local_only=False, groq_cloud_consent=True,
        groq_response_mode=mode, llm_request_budget=2,
    )
    service = build_llm_gateway(settings)
    analyst, _ = await service.infer(InferenceRequest(
        system_prompt=ANALYST_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps({"dataset_id": dataset["dataset_id"], "synthetic_evidence": analyst_evidence}),
        max_output_tokens=128,
    ), AnalystResponseV1, cloud_consent=True)
    validate_analyst_evidence(analyst, analyst_evidence)
    analyst_summary = normalize_analyst_result(analyst, analyst_evidence, {})

    available_ids = {"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"}
    mnemos, _ = await service.infer(InferenceRequest(
        system_prompt=MNEMOS_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps({
            "dataset_id": dataset["dataset_id"],
            "evidence": [{"id": evidence_id} for evidence_id in sorted(available_ids)],
            "previous_messages": [{"source_ids": sorted(available_ids)}],
        }),
        max_output_tokens=128,
    ), MnemosResponseV1, cloud_consent=True)
    validate_memory_entry(
        mnemos, available_evidence_ids=available_ids,
        prior_message_evidence_ids=available_ids, analyst_summary=analyst_summary,
    )
    assert not responses
    assert [item["response_format"]["type"] for item in captured] == [mode, mode]
    if mode == "json_object":
        assert all("exact output contract" in item["messages"][0]["content"] for item in captured)


@pytest.mark.asyncio
async def test_gemini_provider_uses_explicit_key_schema_and_safe_usage(monkeypatch):
    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")
    captured = {}

    class Models:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {
                "output_text": '{"status":"ok","count":1}',
                "status": "completed",
                "steps": [type("Step", (), {"type": "model_output", "content": [
                    type("Block", (), {"type": "text", "text": '{"status":"ok","count":1}'})(),
                ]})()],
                    "usage": type("Usage", (), {
                    "total_input_tokens": 17, "total_output_tokens": 6,
                })(),
            })()

    class AsyncClient:
        interactions = Models()
        async def aclose(self):
            captured["async_closed"] = True

    class Client:
        def __init__(self, **kwargs):
            captured["client_kwargs"] = kwargs
            self.aio = AsyncClient()
        def close(self):
            captured["sync_closed"] = True

    monkeypatch.setattr(genai, "Client", Client)
    configured = Settings(
        _env_file=None, llm_local_only=False, gemini_cloud_consent=True,
        gemini_model="gemini-3.5-flash-lite",
    )
    service = build_llm_gateway(configured, provider_id="gemini")
    parsed, metadata = await service.infer(request(), SmokeResult, cloud_consent=True)

    assert parsed == SmokeResult(status="ok", count=1)
    assert metadata.provider_id == "gemini"
    assert metadata.model == "gemini-3.5-flash-lite"
    assert metadata.usage.input_tokens == 17
    assert metadata.usage.output_tokens == 6
    assert captured["client_kwargs"]["api_key"] == "gemini-test-secret"
    assert captured["client_kwargs"]["enterprise"] is False
    assert captured["client_kwargs"]["http_options"].api_version == "v1"
    assert captured["client_kwargs"]["http_options"].client_args == {"trust_env": False}
    assert captured["client_kwargs"]["http_options"].retry_options.attempts == 1
    assert captured["model"] == "gemini-3.5-flash-lite"
    assert captured["input"] == request().user_prompt
    assert captured["system_instruction"] == request().system_prompt
    assert captured["store"] is False
    assert captured["background"] is False
    assert captured["tools"] == []
    assert captured["response_format"] == {
        "type": "text", "mime_type": "application/json",
        "schema": SmokeResult.model_json_schema(),
    }
    assert captured["generation_config"] == {
        "max_output_tokens": 32, "tool_choice": "none", "thinking_level": "minimal",
    }
    assert captured["async_closed"] is True
    assert captured["sync_closed"] is True


@pytest.mark.asyncio
async def test_gemini_requires_api_key_cloud_consent_and_non_local_opt_in(monkeypatch):
    from colony_zero.llm.errors import ProviderUnavailable

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    configured = Settings(_env_file=None, llm_local_only=False, gemini_cloud_consent=True)
    service = build_llm_gateway(configured, provider_id="gemini")
    with pytest.raises(CloudConsentRequired):
        await service.infer(request(), SmokeResult)
    with pytest.raises(ProviderUnavailable, match="GEMINI_API_KEY"):
        await service.infer(request(), SmokeResult, cloud_consent=True)
    with pytest.raises(CloudConsentRequired):
        build_llm_gateway(Settings(_env_file=None), provider_id="gemini")
    with pytest.raises(ValueError, match="Local-only mode"):
        await build_llm_gateway(configured.model_copy(update={"llm_local_only": True}), provider_id="gemini").infer(
            request(), SmokeResult, cloud_consent=True
        )


@pytest.mark.asyncio
async def test_gemini_malformed_json_is_rejected_without_mock_fallback(monkeypatch):
    from google import genai
    from colony_zero.llm.errors import InvalidProviderResponse

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")

    class Models:
        async def create(self, **kwargs):
            from google.genai._gaos.types import interactions as sdk_interactions
            return sdk_interactions.Interaction.model_validate({
                "status": "completed", "model": "gemini-3.5-flash-lite",
                "steps": [{"type": "model_output", "content": [
                    {"type": "text", "text": "not-json"},
                ]}],
            })

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {
                "interactions": Models(), "aclose": _async_noop,
            })()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    settings = Settings(_env_file=None, llm_local_only=False, gemini_cloud_consent=True)
    service = build_llm_gateway(settings, provider_id="gemini")
    with pytest.raises(InvalidProviderResponse, match="valid JSON") as caught:
        await service.infer(request(), SmokeResult, cloud_consent=True)
    assert caught.value.stage == "json_decoding"
    assert caught.value.reason_code == "malformed_json"
    assert caught.value.json_position == 0
    assert caught.value.attempt_count == 2
    assert caught.value.retry_count == 1
    assert [attempt["failure_reason"] for attempt in caught.value.attempts] == [
        "malformed_json", "malformed_json",
    ]
    assert service.provider_id == "gemini"


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["malformed_json", "incomplete"])
async def test_gemini_retries_one_malformed_or_truncated_response(reason):
    class GeminiFixture(FixtureProvider):
        provider_id = "gemini"
        model = "gemini-test-model"
        capabilities = ProviderCapabilities(
            structured_json=True, streaming=False, cancellation=True, local=False,
            usage_reporting=True, cost_reporting=False,
        )
        def __init__(self):
            super().__init__()
            self.calls = 0
        async def infer(self, request, *, response_schema):
            self.calls += 1
            if self.calls == 1:
                raise InvalidProviderResponse(
                    "invalid provider output", stage=("json_decoding" if reason == "malformed_json" else "response_status"),
                    reason_code=reason, provider_status=("completed" if reason == "malformed_json" else "incomplete"),
                    response_metadata={"output_chars": 17},
                    usage={"input_tokens": 11, "output_tokens": 5},
                )
            return ProviderOutput(content={"status": "ok", "count": 2}, provider_id=self.provider_id,
                                  model=self.model, usage=TokenUsage(input_tokens=13, output_tokens=7))

    provider = GeminiFixture()
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    service = LLMGateway(registry, provider_id="gemini", timeout_seconds=1, request_budget=2,
                         max_output_tokens=128, local_only=False, max_json_retries=1, token_budget=10_000)
    parsed, result = await service.infer(request(), SmokeResult, cloud_consent=True)
    assert parsed == SmokeResult(status="ok", count=2)
    assert provider.calls == 2
    assert result.attempt_count == 2 and result.retry_count == 1
    assert [attempt.status for attempt in result.attempts] == [
        "malformed" if reason == "malformed_json" else "incomplete", "success",
    ]
    assert result.usage.input_tokens == 24 and result.usage.output_tokens == 12
    assert result.usage_complete is True


@pytest.mark.asyncio
async def test_gemini_retry_stops_when_request_or_token_budget_is_exhausted():
    class GeminiFixture(FixtureProvider):
        provider_id = "gemini"
        model = "gemini-test-model"
        capabilities = ProviderCapabilities(
            structured_json=True, streaming=False, cancellation=True, local=False,
            usage_reporting=True, cost_reporting=False,
        )
        def __init__(self, input_tokens, output_tokens):
            super().__init__()
            self.calls = 0
            self.input_tokens, self.output_tokens = input_tokens, output_tokens
        async def infer(self, request, *, response_schema):
            self.calls += 1
            raise InvalidProviderResponse(
                "invalid provider output", stage="json_decoding", reason_code="malformed_json",
                usage={"input_tokens": self.input_tokens, "output_tokens": self.output_tokens},
            )

    for request_budget, token_budget, usage in ((1, 10_000, (10, 4)), (2, 5000, (3000, 2000))):
        provider = GeminiFixture(*usage)
        registry = ProviderRegistry()
        registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
        service = LLMGateway(registry, provider_id="gemini", timeout_seconds=1,
                             request_budget=request_budget, max_output_tokens=128, local_only=False,
                             max_json_retries=1, token_budget=token_budget)
        with pytest.raises(RequestBudgetExceeded) as caught:
            await service.infer(request(), SmokeResult, cloud_consent=True)
        assert provider.calls == 1
        assert caught.value.attempt_count == 1 and caught.value.retry_count == 0


@pytest.mark.asyncio
async def test_gemini_retry_cancellation_preserves_physical_attempts():
    class GeminiFixture(FixtureProvider):
        provider_id = "gemini"
        model = "gemini-test-model"
        capabilities = ProviderCapabilities(
            structured_json=True, streaming=False, cancellation=True, local=False,
            usage_reporting=True, cost_reporting=False,
        )
        def __init__(self):
            super().__init__()
            self.calls = 0
            self.second_started = asyncio.Event()
        async def infer(self, request, *, response_schema):
            self.calls += 1
            if self.calls == 1:
                raise InvalidProviderResponse("invalid", stage="json_decoding", reason_code="malformed_json")
            self.second_started.set()
            await asyncio.Event().wait()

    provider = GeminiFixture()
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    service = LLMGateway(registry, provider_id="gemini", timeout_seconds=10, request_budget=2,
                         max_output_tokens=128, local_only=False, max_json_retries=1)
    pending = asyncio.create_task(service.infer(request(), SmokeResult, cloud_consent=True))
    await provider.second_started.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError) as caught:
        await pending
    assert caught.value.attempt_count == 2 and caught.value.retry_count == 1
    assert [attempt["status"] for attempt in caught.value.attempts] == ["malformed", "cancelled"]


@pytest.mark.asyncio
async def test_gemini_authentication_failure_is_never_retried():
    class GeminiFixture(FixtureProvider):
        provider_id = "gemini"
        model = "gemini-test-model"
        capabilities = ProviderCapabilities(
            structured_json=True, streaming=False, cancellation=True, local=False,
            usage_reporting=True, cost_reporting=False,
        )
        def __init__(self):
            super().__init__(ProviderAuthenticationError("denied"))
            self.calls = 0
        async def infer(self, request, *, response_schema):
            self.calls += 1
            raise ProviderAuthenticationError("denied")

    provider = GeminiFixture()
    registry = ProviderRegistry()
    registry.register(provider, ProviderConfiguration("gemini", provider.model, False, True, True))
    service = LLMGateway(registry, provider_id="gemini", timeout_seconds=1, request_budget=2,
                         max_output_tokens=128, local_only=False, max_json_retries=1)
    with pytest.raises(ProviderAuthenticationError):
        await service.infer(request(), SmokeResult, cloud_consent=True)
    assert provider.calls == 1


@pytest.mark.asyncio
async def test_gemini_accepts_actual_analyst_schema_and_validates_fictional_evidence(monkeypatch):
    from google import genai
    from colony_zero.analyst import (
        ANALYST_MOCK_RESPONSE_V1,
        ANALYST_SYSTEM_PROMPT_V1,
        AnalystResponseV1,
        project_relevant_evidence,
        validate_analyst_evidence,
    )

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")
    captured = {}
    dataset = json.loads(Settings(_env_file=None).synthetic_dataset_path.read_text(encoding="utf-8"))
    evidence = project_relevant_evidence(dataset)

    class Models:
        async def create(self, **kwargs):
            captured.update(kwargs)
            from google.genai._gaos.types import interactions as sdk_interactions
            return sdk_interactions.Interaction.model_validate({
                "status": "completed", "model": "gemini-3.5-flash-lite",
                "steps": [{"type": "model_output", "content": [
                    {"type": "text", "text": json.dumps(ANALYST_MOCK_RESPONSE_V1)},
                ]}],
                "usage": {"total_input_tokens": 24, "total_output_tokens": 18},
            })

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {"interactions": Models(), "aclose": _async_noop})()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    settings = Settings(_env_file=None, llm_local_only=False, gemini_cloud_consent=True)
    service = build_llm_gateway(settings, provider_id="gemini")
    parsed, _ = await service.infer(InferenceRequest(
        system_prompt=ANALYST_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps({"dataset_id": dataset["dataset_id"], "synthetic_evidence": evidence}),
        max_output_tokens=192,
    ), AnalystResponseV1, cloud_consent=True)
    validate_analyst_evidence(parsed, evidence)
    original_schema = AnalystResponseV1.model_json_schema()
    assert captured["response_format"]["schema"] == normalize_gemini_schema(original_schema)
    assert original_schema["properties"]["v"]["const"] == "analyst.v1"
    assert captured["store"] is False
    assert parsed.schema_version == "analyst.v1"
    assert set(parsed.findings[0][1].evidence_ids) <= {event["id"] for event in evidence}


@pytest.mark.asyncio
async def test_gemini_accepts_architect_schema_and_fixed_synthetic_contract(monkeypatch):
    from google import genai
    from colony_zero.architect import (
        ARCHITECT_MOCK_RESPONSE_V1,
        ARCHITECT_SYSTEM_PROMPT_V1,
        ArchitectResponseV1,
    )

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")
    captured = {}

    class Models:
        async def create(self, **kwargs):
            captured.update(kwargs)
            from google.genai._gaos.types import interactions as sdk_interactions
            return sdk_interactions.Interaction.model_validate({
                "status": "completed", "model": "gemini-3.5-flash-lite",
                "steps": [{"type": "model_output", "content": [
                    {"type": "text", "text": json.dumps(ARCHITECT_MOCK_RESPONSE_V1)},
                ]}],
                "usage": {"total_input_tokens": 32, "total_output_tokens": 16},
            })

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {"interactions": Models(), "aclose": _async_noop})()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    settings = Settings(_env_file=None, llm_local_only=False, gemini_cloud_consent=True)
    service = build_llm_gateway(settings, provider_id="gemini")
    parsed, _ = await service.infer(InferenceRequest(
        system_prompt=ARCHITECT_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps({"validated_agent_outputs": {"dataset_id": "synthetic.demo.v1"}}),
        max_output_tokens=192,
    ), ArchitectResponseV1, cloud_consent=True)
    assert parsed.schema_version == "architect.v1"
    assert captured["response_format"]["schema"] == normalize_gemini_schema(
        ArchitectResponseV1.model_json_schema()
    )
    assert captured["store"] is False


@pytest.mark.asyncio
async def test_gemini_no_text_reports_safe_interaction_status_and_error_code(monkeypatch):
    from google import genai
    from colony_zero.llm.errors import InvalidProviderResponse

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")

    class Models:
        async def create(self, **kwargs):
            return type("Response", (), {
                "output_text": "",
                "status": "failed",
                "errors": [type("Error", (), {
                    "code": "https://google.rpc/INVALID_ARGUMENT",
                    "message": "private diagnostic text must not escape",
                })()],
                "usage": None,
            })()

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {"interactions": Models(), "aclose": _async_noop})()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    with pytest.raises(InvalidProviderResponse) as caught:
        await GeminiProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    assert caught.value.stage == "response_status"
    assert caught.value.reason_code == "failed"
    assert caught.value.provider_status == "failed"
    assert caught.value.provider_error_code == "invalid_argument"
    assert "private diagnostic text" not in str(caught.value)
    assert "gemini-test-secret" not in str(caught.value)


async def _async_noop():
    return None


@pytest.mark.asyncio
async def test_gemini_timeout_and_cancellation_are_bounded(monkeypatch):
    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")
    started = asyncio.Event()

    class Models:
        async def create(self, **kwargs):
            started.set()
            await asyncio.Event().wait()

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {
                "interactions": Models(), "aclose": _async_noop,
            })()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    settings = Settings(
        _env_file=None, llm_local_only=False, gemini_cloud_consent=True,
        llm_timeout_seconds=0.02,
    )
    service = build_llm_gateway(settings, provider_id="gemini")
    with pytest.raises(ProviderTimeout):
        await service.infer(request(), SmokeResult, cloud_consent=True)

    settings = settings.model_copy(update={"llm_timeout_seconds": 10})
    service = build_llm_gateway(settings, provider_id="gemini")
    pending = asyncio.create_task(service.infer(request(), SmokeResult, cloud_consent=True))
    await started.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, ProviderAuthenticationError), (429, ProviderRateLimited), (400, ProviderRequestRejected)],
)
async def test_gemini_provider_errors_are_classified_without_raw_payload(monkeypatch, status, expected):
    from google import genai
    from google.genai import errors

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")

    class Models:
        async def create(self, **kwargs):
            raise errors.APIError(
                code=status,
                response_json={"error": {"message": "sensitive payload should not escape"}},
            )

    class Client:
        def __init__(self, **kwargs):
            self.aio = type("AsyncClient", (), {"interactions": Models(), "aclose": _async_noop})()
        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    with pytest.raises(expected) as caught:
        await GeminiProvider().infer(request(), response_schema=SmokeResult.model_json_schema())
    assert "sensitive payload" not in str(caught.value)
    assert "gemini-test-secret" not in str(caught.value)
