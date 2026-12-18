"""Provider interface and built-in local/mock implementations."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import re
from typing import Protocol

import httpx

from colony_zero.llm.errors import (
    InvalidProviderResponse,
    ProviderAuthenticationError,
    ProviderRateLimited,
    ProviderRequestRejected,
    ProviderUnavailable,
)
from colony_zero.llm.models import (
    InferenceRequest, ProviderCapabilities, ProviderOutput, ProviderTimings, TokenUsage,
)

logger = logging.getLogger(__name__)


class LLMProvider(Protocol):
    """A single provider adapter. Adapters are only called by LLMGateway."""

    provider_id: str
    model: str
    capabilities: ProviderCapabilities

    async def infer(self, request: InferenceRequest, *, response_schema: dict) -> ProviderOutput: ...


class MockProvider:
    provider_id = "mock"
    model = "deterministic-mock-v1"
    capabilities = ProviderCapabilities(
        structured_json=True, streaming=False, cancellation=True, local=True,
        usage_reporting=False, cost_reporting=False,
    )

    def __init__(self, responses_by_schema: dict[str, dict] | None = None):
        self.responses_by_schema = copy.deepcopy(responses_by_schema or {})

    async def infer(self, request: InferenceRequest, *, response_schema: dict) -> ProviderOutput:
        # Stable schema-shaped output, independent of runtime/agent context.
        fixture = self.responses_by_schema.get(response_schema.get("title"))
        return ProviderOutput(
            content=copy.deepcopy(fixture) if fixture is not None else _schema_example(response_schema),
            provider_id=self.provider_id,
            model=self.model,
        )


def _schema_example(schema: dict, root: dict | None = None) -> object:
    """Build deterministic values for common JSON Schema constructs."""
    root = root or schema
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "$ref" in schema:
        ref = schema["$ref"]
        target: object = root
        for part in ref.removeprefix("#/").split("/"):
            target = target[part]  # type: ignore[index]
        return _schema_example(target, root)  # type: ignore[arg-type]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        required = set(schema.get("required", properties))
        return {
            key: _schema_example(value, root)
            for key, value in properties.items()
            if key in required
        }
    if kind == "array":
        minimum = schema.get("minItems", 0)
        return [_schema_example(schema.get("items", {}), root) for _ in range(minimum)]
    if kind == "string":
        return "x" * schema.get("minLength", 0)
    if kind == "integer":
        return int(schema.get("minimum", 0))
    if kind == "number":
        return float(schema.get("minimum", 0))
    if kind == "boolean":
        return False
    return None


class OllamaProvider:
    provider_id = "ollama"

    def __init__(self, base_url: str, model: str, context_window: int, timeout_seconds: float,
                 keep_alive: str = "5m"):
        parsed = httpx.URL(base_url)
        if parsed.scheme != "http" or parsed.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Ollama URL must use HTTP on a loopback address")
        if parsed.port != 11434:
            raise ValueError("Ollama URL must use the configured local port 11434")
        if (parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or parsed.username or parsed.password):
            raise ValueError("Ollama URL must be a plain local base URL")
        self.base_url = str(parsed).rstrip("/")
        self.model = model
        self.context_window = context_window
        self.timeout_seconds = timeout_seconds
        self.keep_alive = keep_alive
        self.capabilities = ProviderCapabilities(
            structured_json=True, streaming=False, cancellation=True, local=True,
            usage_reporting=True, cost_reporting=False,
        )

    async def infer(self, request: InferenceRequest, *, response_schema: dict) -> ProviderOutput:
        payload = {
            "model": self.model,
            "keep_alive": self.keep_alive,
            "stream": False,
            "format": response_schema,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "options": {
                "num_ctx": self.context_window,
                "num_predict": request.max_output_tokens,
            },
        }
        timeout = httpx.Timeout(self.timeout_seconds, connect=min(3.0, self.timeout_seconds))
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
        except asyncio.CancelledError:
            raise
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise ProviderUnavailable("Ollama request timed out or is unavailable") from exc
        except httpx.HTTPStatusError as exc:
            logger.warning("Ollama returned HTTP status %s", exc.response.status_code)
            raise ProviderUnavailable(f"Ollama returned HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailable("Ollama is unavailable or returned invalid transport data") from exc

        try:
            content_text = body["message"]["content"]
            content = json.loads(content_text)
            usage = TokenUsage(
                input_tokens=body.get("prompt_eval_count"),
                output_tokens=body.get("eval_count"),
            )
            timing_values = {}
            for source, target in (
                ("total_duration", "total_duration_ms"),
                ("load_duration", "load_duration_ms"),
                ("prompt_eval_duration", "prompt_eval_duration_ms"),
                ("eval_duration", "eval_duration_ms"),
            ):
                value = body.get(source)
                if isinstance(value, int) and value >= 0:
                    timing_values[target] = value / 1_000_000
            prompt_ns = body.get("prompt_eval_duration")
            eval_ns = body.get("eval_duration")
            prompt_count = body.get("prompt_eval_count")
            output_count = body.get("eval_count")
            if isinstance(prompt_ns, int) and prompt_ns > 0 and isinstance(prompt_count, int):
                timing_values["prompt_eval_tokens_per_second"] = prompt_count * 1_000_000_000 / prompt_ns
            if isinstance(eval_ns, int) and eval_ns > 0 and isinstance(output_count, int):
                timing_values["eval_tokens_per_second"] = output_count * 1_000_000_000 / eval_ns
            timing_values["context_window_tokens"] = self.context_window
            if isinstance(prompt_count, int) and self.context_window:
                timing_values["input_context_utilization_pct"] = prompt_count * 100 / self.context_window
            return ProviderOutput(
                content=content, provider_id=self.provider_id,
                model=body.get("model", self.model), usage=usage,
                provider_timings=ProviderTimings(**timing_values),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidProviderResponse("Ollama response was not valid structured JSON") from exc


class GroqProvider:
    """Cloud adapter for Groq's fixed HTTPS API, callable only through the gateway."""

    provider_id = "groq"
    base_url = "https://api.groq.com/openai/v1/chat/completions"
    capabilities = ProviderCapabilities(
        structured_json=True, streaming=False, cancellation=True, local=False,
        usage_reporting=True, cost_reporting=False,
    )

    def __init__(self, model: str = "openai/gpt-oss-20b", timeout_seconds: float = 60, *,
                 response_mode: str = "json_schema", reasoning_effort: str = "low"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", model):
            raise ValueError("Groq model ID contains unsupported characters")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if response_mode not in {"json_schema", "json_object"}:
            raise ValueError("Groq response_mode must be explicitly json_schema or json_object")
        if reasoning_effort not in {"low", "medium", "high"}:
            raise ValueError("Groq reasoning_effort must be low, medium, or high")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.response_mode = response_mode
        self.reasoning_effort = reasoning_effort

    async def infer(self, request: InferenceRequest, *, response_schema: dict) -> ProviderOutput:
        payload = self._payload(request)
        if self.response_mode == "json_schema":
            normalized_schema = _groq_expand_and_normalize_schema(response_schema)
            schema_title = str(response_schema.get("title", "response"))
            schema_name = re.sub(r"[^A-Za-z0-9_-]", "_", schema_title)[:64] or "response"
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": normalized_schema},
            }
        else:
            payload["response_format"] = {"type": "json_object"}
            contract = _groq_expand_and_normalize_schema(response_schema)
            payload["messages"][0]["content"] += (
                "\nReturn exactly one JSON object, with no Markdown or surrounding text. "
                "Include every required key, use only the allowed enum values, and add no "
                "other keys. This is the exact output contract; application code will "
                "validate it independently:\n" + json.dumps(contract, separators=(",", ":"))
            )
        body = await self._chat(payload)
        try:
            content = json.loads(body["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise InvalidProviderResponse("Groq response was not valid structured JSON") from None
        return self._provider_output(body, content)

    async def infer_text(self, request: InferenceRequest) -> ProviderOutput:
        """Plain-text diagnostic, routed through LLMGateway.infer_text and never app-selected."""
        body = await self._chat(self._payload(request))
        try:
            content_text = body["choices"][0]["message"]["content"]
            if not isinstance(content_text, str):
                raise TypeError("text completion missing")
        except (KeyError, IndexError, TypeError) as exc:
            raise InvalidProviderResponse("Groq text completion was malformed") from None
        return self._provider_output(body, {"text": content_text})

    def _payload(self, request: InferenceRequest) -> dict:
        payload = {
            "model": self.model,
            "stream": False,
            "max_completion_tokens": request.max_output_tokens,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        # GPT-OSS consumes a substantial portion of completion tokens for reasoning.
        # Use its documented effort control and suppress returning hidden reasoning text.
        if self.model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}:
            payload["reasoning_effort"] = self.reasoning_effort
            payload["include_reasoning"] = False
        return payload

    async def _chat(self, payload: dict) -> dict:
        # Read the key at call time so a long-lived mock process never snapshots or logs it.
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            raise ProviderUnavailable("GROQ_API_KEY is not configured for this process")
        timeout = httpx.Timeout(self.timeout_seconds, connect=min(5.0, self.timeout_seconds))
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                response = await client.post(
                    self.base_url,
                    json=payload,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                )
                response.raise_for_status()
                body = response.json()
        except asyncio.CancelledError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable("Groq request timed out") from None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 400:
                category, error_type, error_code, param = _groq_safe_error_diagnostics(exc.response)
                logger.warning(
                    "Groq rejected request status=400 category=%s type=%s code=%s param=%s",
                    category, error_type or "unknown", error_code or "unknown", param or "unknown",
                )
                detail = f"Groq rejected request HTTP 400 (category={category}"
                if error_type:
                    detail += f", type={error_type}"
                if error_code:
                    detail += f", code={error_code}"
                if param:
                    detail += f", param={param}"
                raise ProviderRequestRejected(detail + ")") from None
            if status in {401, 403}:
                logger.warning("Groq authentication/access rejected HTTP status %s", status)
                raise ProviderAuthenticationError(f"Groq authentication/access rejected (HTTP {status})") from None
            if status == 429:
                logger.warning("Groq rate limit returned HTTP 429")
                raise ProviderRateLimited("Groq rate limit reached (HTTP 429)") from None
            if 400 <= status < 500:
                logger.warning("Groq rejected request HTTP status %s", status)
                raise ProviderRequestRejected(f"Groq rejected request HTTP {status}") from None
            logger.warning("Groq provider returned HTTP status %s", status)
            raise ProviderUnavailable(f"Groq returned HTTP {status}") from None
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailable("Groq is unavailable or returned invalid transport data") from None
        return body

    def _provider_output(self, body: dict, content: dict) -> ProviderOutput:
        usage_body = body.get("usage") or {}
        usage = TokenUsage(
            input_tokens=usage_body.get("prompt_tokens"),
            output_tokens=usage_body.get("completion_tokens"),
        )
        timing_values = {}
        timing_map = (
            ("total_time", "total_duration_ms", None),
            ("prompt_time", "prompt_eval_duration_ms", "prompt_tokens"),
            ("completion_time", "eval_duration_ms", "completion_tokens"),
        )
        for source, target, token_field in timing_map:
            seconds = usage_body.get(source)
            if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds >= 0:
                timing_values[target] = seconds * 1000
                tokens = usage_body.get(token_field) if token_field else usage_body.get("total_tokens")
                if token_field and isinstance(tokens, int) and seconds > 0:
                    rate_name = "prompt_eval_tokens_per_second" if token_field == "prompt_tokens" else "eval_tokens_per_second"
                    timing_values[rate_name] = tokens / seconds
        return ProviderOutput(
            content=content, provider_id=self.provider_id,
            model=body.get("model", self.model), usage=usage,
            provider_timings=ProviderTimings(**timing_values),
        )


def _groq_expand_and_normalize_schema(value: object) -> object:
    """Inline local Pydantic refs and normalize to Groq's documented subset.

    Groq's published strict-schema subset documents objects, arrays, primitive
    types, enums, and ``anyOf`` but not JSON Schema ``$ref``/``$defs``. Pydantic
    emits local refs for nested models, so inline them before sending a schema.
    """
    root = value

    def resolve_ref(ref: str) -> object:
        if not ref.startswith("#/"):
            raise ValueError("Groq schema may use only local JSON Schema references")
        target = root
        for part in ref[2:].split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or key not in target:
                raise ValueError("Groq schema contains an unresolved local reference")
            target = target[key]
        return target

    def normalize(node: object, active: frozenset[str] = frozenset()) -> object:
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                if not isinstance(ref, str) or ref in active:
                    raise ValueError("Groq schema contains an invalid or recursive reference")
                target = resolve_ref(ref)
                if not isinstance(target, dict):
                    raise ValueError("Groq schema reference must resolve to an object")
                siblings = {key: item for key, item in node.items() if key != "$ref"}
                merged = {**target, **siblings}
                return normalize(merged, active | {ref})
            normalized = {
                key: normalize(item, active)
                for key, item in node.items()
                if key not in {"title", "$defs", "definitions", "const", "description"}
            }
            # Groq documents `enum`, while Pydantic uses `const` for Literal fields.
            if "const" in node:
                normalized["enum"] = [node["const"]]
            return normalized
        if isinstance(node, list):
            return [normalize(item, active) for item in node]
        return node

    return normalize(value)


# Private compatibility alias retained for earlier provider regression tests.
_groq_normalize_schema = _groq_expand_and_normalize_schema


_SAFE_GROQ_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")
_SAFE_GROQ_PARAM = re.compile(r"[A-Za-z0-9_.\[\]-]{1,96}\Z")


def _groq_safe_error_diagnostics(response: httpx.Response) -> tuple[str, str | None, str | None, str | None]:
    """Extract only bounded identifier fields. Never return or log provider messages/body text."""
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        error = {}

    def safe_value(name: str, pattern: re.Pattern[str]) -> str | None:
        value = error.get(name)
        if isinstance(value, str) and pattern.fullmatch(value):
            return value
        return None

    error_type = safe_value("type", _SAFE_GROQ_IDENTIFIER)
    error_code = safe_value("code", _SAFE_GROQ_IDENTIFIER)
    param = safe_value("param", _SAFE_GROQ_PARAM)
    if error_code == "output_parse_failed":
        # Groq reports that it could not parse the generated structured output.
        # The failed-generation field, if present, is deliberately never read.
        category = "generated_output_parse"
    elif error_code == "json_validate_failed":
        # The request reached generation; Groq rejected the generated JSON against
        # its structured-output contract. Never include failed_generation text.
        category = "generated_json_validation"
    elif param and "response_format" in param:
        category = "structured_output_schema"
    elif param == "model" or error_code and "model" in error_code.lower():
        category = "model_configuration"
    elif param in {"temperature", "max_completion_tokens", "messages"}:
        category = "request_parameter"
    else:
        category = "invalid_request"
    return category, error_type, error_code, param
