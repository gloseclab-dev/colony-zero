"""Central inference scheduler, schema validation, and telemetry boundary."""

from __future__ import annotations

import asyncio
import json
import logging
from time import perf_counter
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from colony_zero.llm.errors import InvalidProviderResponse, ProviderTimeout, RequestBudgetExceeded
from colony_zero.llm.models import InferenceAttempt, InferenceRequest, InferenceResult, TokenUsage
from colony_zero.llm.registry import ProviderRegistry

logger = logging.getLogger(__name__)
SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMGateway:
    def __init__(self, registry: ProviderRegistry, *, provider_id: str, timeout_seconds: float,
                 request_budget: int, max_output_tokens: int = 512,
                 local_only: bool = True, token_budget: int = 50_000,
                 max_json_retries: int = 0):
        if request_budget < 1:
            raise ValueError("request_budget must be at least one")
        if token_budget < 1:
            raise ValueError("token_budget must be at least one")
        if max_json_retries not in {0, 1}:
            raise ValueError("max_json_retries must be zero or one")
        self.registry = registry
        self.provider_id = provider_id
        self.timeout_seconds = timeout_seconds
        self.request_budget = request_budget
        self.max_output_tokens = max_output_tokens
        self.token_budget = token_budget
        self.max_json_retries = max_json_retries
        self.local_only = local_only
        self._semaphore = asyncio.Semaphore(1)
        self._used_requests = 0
        self._used_tokens = 0

    @property
    def requests_remaining(self) -> int:
        return self.request_budget - self._used_requests

    @property
    def tokens_remaining(self) -> int:
        return max(0, self.token_budget - self._used_tokens)

    async def infer(self, request: InferenceRequest, response_model: type[SchemaT], *,
                    cloud_consent: bool = False) -> tuple[SchemaT, InferenceResult]:
        return await self._infer(request, response_model, cloud_consent=cloud_consent, text_mode=False)

    async def infer_text(self, request: InferenceRequest, response_model: type[SchemaT], *,
                         cloud_consent: bool = False) -> tuple[SchemaT, InferenceResult]:
        """Run a provider's explicit plain-text probe through the same bounded/security gates."""
        return await self._infer(request, response_model, cloud_consent=cloud_consent, text_mode=True)

    async def _infer(self, request: InferenceRequest, response_model: type[SchemaT], *,
                     cloud_consent: bool, text_mode: bool) -> tuple[SchemaT, InferenceResult]:
        if request.max_output_tokens > self.max_output_tokens:
            raise ValueError("Requested output token limit exceeds the configured gateway maximum")
        provider = self.registry.get(self.provider_id, cloud_consent=cloud_consent)
        if self.local_only and not provider.capabilities.local:
            raise ValueError("Local-only mode rejects non-local providers")
        if not text_mode and not provider.capabilities.structured_json:
            raise ValueError("Selected provider does not support structured JSON")
        inference_method = getattr(provider, "infer_text", None) if text_mode else provider.infer
        if not callable(inference_method):
            raise ValueError("Selected provider does not support the explicitly requested output mode")
        schema = None if text_mode else response_model.model_json_schema()
        reserve_tokens = _estimate_attempt_tokens(request, schema)
        async with self._semaphore:
            attempts: list[InferenceAttempt] = []
            attempt_usages: list[TokenUsage] = []
            logical_started = perf_counter()
            retry_count = 0
            while True:
                if self._used_requests >= self.request_budget:
                    error = RequestBudgetExceeded("LLM request budget has been exhausted")
                    _attach_attempts(error, attempts)
                    raise error
                if self._used_tokens + reserve_tokens > self.token_budget:
                    error = RequestBudgetExceeded("LLM token budget has been exhausted")
                    _attach_attempts(error, attempts)
                    raise error

                self._used_requests += 1
                self._used_tokens += reserve_tokens
                attempt_started = perf_counter()
                try:
                    raw = await asyncio.wait_for(
                        inference_method(
                            request,
                            **({} if text_mode else {"response_schema": schema}),
                        ),
                        timeout=self.timeout_seconds,
                    )
                except asyncio.CancelledError as exc:
                    attempts.append(InferenceAttempt(
                        attempt=len(attempts) + 1, status="cancelled",
                        latency_ms=round((perf_counter() - attempt_started) * 1000),
                    ))
                    _attach_attempts(exc, attempts)
                    raise
                except TimeoutError as exc:
                    attempt = InferenceAttempt(
                        attempt=len(attempts) + 1, status="timeout",
                        latency_ms=round((perf_counter() - attempt_started) * 1000),
                        failure_stage="provider_request", failure_reason="timeout",
                    )
                    attempts.append(attempt)
                    error = ProviderTimeout("LLM inference exceeded its configured timeout")
                    _attach_attempts(error, attempts)
                    raise error from exc
                except InvalidProviderResponse as exc:
                    elapsed = round((perf_counter() - attempt_started) * 1000)
                    usage = _usage_from_error(exc)
                    if usage is not None:
                        _settle_token_reservation(self, reserve_tokens, usage)
                    attempt_usages.append(usage or TokenUsage())
                    attempts.append(_invalid_response_attempt(len(attempts) + 1, elapsed, exc))
                    exc.attempts = tuple(_attempt_dict(item) for item in attempts)
                    exc.attempt_count = len(attempts)
                    exc.retry_count = retry_count
                    if (
                        provider.provider_id == "gemini"
                        and retry_count < self.max_json_retries
                        and _is_retryable_gemini_json_failure(exc)
                    ):
                        retry_count += 1
                        continue
                    raise
                except Exception as exc:
                    attempts.append(InferenceAttempt(
                        attempt=len(attempts) + 1, status="failed",
                        latency_ms=round((perf_counter() - attempt_started) * 1000),
                        failure_stage="provider_request", failure_reason=type(exc).__name__,
                    ))
                    _attach_attempts(exc, attempts)
                    # Do not log prompt, model output, authorization, or transport payloads.
                    logger.warning("LLM provider request failed provider=%s", provider.provider_id)
                    raise

                elapsed = round((perf_counter() - attempt_started) * 1000)
                try:
                    if raw.provider_id != provider.provider_id or raw.model != provider.model:
                        raise InvalidProviderResponse(
                            "Provider identity did not match configured selection",
                            stage="provider_identity", reason_code="identity_mismatch",
                        )
                    parsed = response_model.model_validate(raw.content)
                except (ValidationError, ValueError, TypeError) as exc:
                    validation_fields: tuple[str, ...] = ()
                    literal_mismatches: tuple[tuple[str, str, str], ...] = ()
                    if isinstance(exc, ValidationError):
                        validation_fields = _safe_validation_fields(exc)
                        if response_model.__name__ == "AnalystResponseV1":
                            from colony_zero.analyst import safe_analyst_literal_mismatches
                            literal_mismatches = safe_analyst_literal_mismatches(raw.content)
                    _settle_token_reservation(self, reserve_tokens, raw.usage)
                    attempt_usages.append(raw.usage)
                    failed_attempt = InferenceAttempt(
                        attempt=len(attempts) + 1, status="invalid_output", latency_ms=elapsed,
                        response_status=raw.response_status, response_complete=raw.response_complete,
                        finish_reason=raw.finish_reason,
                        finish_reason_available=raw.finish_reason_available,
                        output_chars=raw.output_chars, input_tokens=raw.usage.input_tokens,
                        output_tokens=raw.usage.output_tokens,
                        failure_stage="pydantic_validation", failure_reason="schema_validation_failed",
                    )
                    attempts.append(failed_attempt)
                    error = InvalidProviderResponse(
                        "Provider output failed the requested Pydantic schema",
                        stage="pydantic_validation", reason_code="schema_validation_failed",
                        validation_fields=validation_fields,
                        literal_mismatches=literal_mismatches,
                        usage=_usage_dict(raw.usage),
                        attempts=tuple(_attempt_dict(item) for item in attempts),
                    )
                    error.attempt_count = len(attempts)
                    error.retry_count = retry_count
                    raise error from None

                _settle_token_reservation(self, reserve_tokens, raw.usage)
                attempt_usages.append(raw.usage)
                attempts.append(InferenceAttempt(
                    attempt=len(attempts) + 1, status="success", latency_ms=elapsed,
                    response_status=raw.response_status, response_complete=raw.response_complete,
                    finish_reason=raw.finish_reason,
                    finish_reason_available=raw.finish_reason_available,
                    output_chars=raw.output_chars,
                    input_tokens=raw.usage.input_tokens, output_tokens=raw.usage.output_tokens,
                ))
                usage, usage_complete = _aggregate_usage(attempt_usages)
                latency_ms = round((perf_counter() - logical_started) * 1000)
                return parsed, InferenceResult(
                    content=json.loads(parsed.model_dump_json()), provider_id=raw.provider_id,
                    model=raw.model, latency_ms=latency_ms, usage=usage,
                    estimated_cost=raw.estimated_cost, provider_timings=raw.provider_timings,
                    attempts=attempts, attempt_count=len(attempts), retry_count=retry_count,
                    usage_complete=usage_complete,
                )


def _safe_validation_fields(exc: ValidationError) -> tuple[str, ...]:
    """Return bounded field paths and error types, never rejected input values."""
    import re

    path_pattern = re.compile(r"[A-Za-z0-9_.\[\]-]{1,64}\Z")
    fields: list[str] = []
    for error in exc.errors(include_input=False, include_context=False)[:8]:
        location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
        error_type = str(error.get("type", "invalid"))
        if not path_pattern.fullmatch(location):
            location = "unrecognized_field"
        if not path_pattern.fullmatch(error_type):
            error_type = "invalid"
        item = f"{location}:{error_type}"
        if item not in fields:
            fields.append(item)
    return tuple(fields)


def _estimate_attempt_tokens(request: InferenceRequest, schema: dict | None) -> int:
    """Conservative character-based reservation before provider usage is known."""
    material = len(request.system_prompt) + len(request.user_prompt)
    if schema is not None:
        material += len(json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    estimated_input = (material + 1) // 2
    return estimated_input + request.max_output_tokens


def _usage_dict(usage: TokenUsage) -> dict[str, int | None]:
    return {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}


def _usage_from_error(exc: InvalidProviderResponse) -> TokenUsage | None:
    usage = exc.usage
    if not isinstance(usage, dict):
        return None
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    if input_tokens is None and output_tokens is None:
        return None
    try:
        return TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
    except (TypeError, ValueError):
        return None


def _settle_token_reservation(gateway: LLMGateway, reserved: int, usage: TokenUsage) -> None:
    """Replace the prompt/output reservation when complete provider usage is known."""
    if usage.input_tokens is None or usage.output_tokens is None:
        return
    gateway._used_tokens = max(0, gateway._used_tokens - reserved + usage.input_tokens + usage.output_tokens)


def _aggregate_usage(usages: list[TokenUsage]) -> tuple[TokenUsage, bool]:
    inputs = [item.input_tokens for item in usages]
    outputs = [item.output_tokens for item in usages]
    complete = bool(usages) and all(value is not None for value in (*inputs, *outputs))
    input_total = sum(value for value in inputs if value is not None) if any(
        value is not None for value in inputs
    ) else None
    output_total = sum(value for value in outputs if value is not None) if any(
        value is not None for value in outputs
    ) else None
    return TokenUsage(input_tokens=input_total, output_tokens=output_total), complete


def _invalid_response_attempt(
    attempt_number: int, latency_ms: int, exc: InvalidProviderResponse
) -> InferenceAttempt:
    metadata = exc.response_metadata if isinstance(exc.response_metadata, dict) else {}
    usage = exc.usage if isinstance(exc.usage, dict) else {}
    status = "incomplete" if exc.reason_code == "incomplete" else "malformed"
    return InferenceAttempt(
        attempt=attempt_number,
        status=status,
        latency_ms=latency_ms,
        response_status=exc.provider_status or metadata.get("response_status"),
        response_complete=metadata.get("response_complete"),
        finish_reason=metadata.get("finish_reason"),
        finish_reason_available=metadata.get("finish_reason_available"),
        output_chars=metadata.get("output_chars"),
        json_position=exc.json_position,
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        failure_stage=exc.stage,
        failure_reason=exc.reason_code,
    )


def _attempt_dict(attempt: InferenceAttempt) -> dict:
    return attempt.model_dump(exclude_none=True)


def _attach_attempts(exc: BaseException, attempts: list[InferenceAttempt]) -> None:
    serialized = tuple(_attempt_dict(item) for item in attempts)
    try:
        setattr(exc, "attempts", serialized)
        setattr(exc, "attempt_count", len(attempts))
        setattr(exc, "retry_count", max(0, len(attempts) - 1))
    except Exception:
        pass


def _is_retryable_gemini_json_failure(exc: InvalidProviderResponse) -> bool:
    return (
        (exc.stage == "json_decoding" and exc.reason_code == "malformed_json")
        or (exc.stage == "response_extraction" and exc.reason_code in {
            "no_text_output", "output_text_mismatch",
        })
        or (exc.stage == "response_status" and exc.reason_code == "incomplete")
    )
