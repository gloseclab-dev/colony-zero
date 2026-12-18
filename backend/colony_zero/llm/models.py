"""Typed request, capability, and telemetry models for model inference."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system_prompt: str = Field(min_length=1, max_length=12_000)
    user_prompt: str = Field(min_length=1, max_length=24_000)
    max_output_tokens: int = Field(default=512, ge=1, le=2048)

    @field_validator("system_prompt", "user_prompt")
    @classmethod
    def reject_blank_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompts must not be blank")
        return value


class ProviderCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    structured_json: bool
    streaming: bool
    cancellation: bool
    local: bool
    usage_reporting: bool
    cost_reporting: bool


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ProviderTimings(BaseModel):
    """Optional provider-native timings normalized to milliseconds/tokens per second."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    load_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    prompt_eval_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    eval_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    prompt_eval_tokens_per_second: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    eval_tokens_per_second: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    context_window_tokens: int | None = Field(default=None, ge=1)
    input_context_utilization_pct: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ProviderOutput(BaseModel):
    """Untrusted raw provider output; validated again against the caller schema."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    content: Any
    provider_id: str
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    estimated_cost: float | None = Field(default=None, ge=0)
    provider_timings: ProviderTimings = Field(default_factory=ProviderTimings)
    response_status: str | None = Field(default=None, max_length=32)
    response_complete: bool | None = None
    finish_reason: str | None = Field(default=None, max_length=48)
    finish_reason_available: bool | None = None
    output_chars: int | None = Field(default=None, ge=0)


class InferenceAttempt(BaseModel):
    """Safe metadata for one physical provider request within a logical inference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    attempt: int = Field(ge=1, le=2)
    status: str = Field(min_length=1, max_length=24)
    latency_ms: int = Field(ge=0)
    response_status: str | None = Field(default=None, max_length=32)
    response_complete: bool | None = None
    finish_reason: str | None = Field(default=None, max_length=48)
    finish_reason_available: bool | None = None
    output_chars: int | None = Field(default=None, ge=0)
    json_position: int | None = Field(default=None, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    failure_stage: str | None = Field(default=None, max_length=48)
    failure_reason: str | None = Field(default=None, max_length=48)


class InferenceResult(BaseModel):
    """Safe response metadata plus Pydantic-validated structured content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    content: dict[str, Any]
    provider_id: str
    model: str
    latency_ms: int = Field(ge=0)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    estimated_cost: float | None = Field(default=None, ge=0)
    provider_timings: ProviderTimings = Field(default_factory=ProviderTimings)
    attempts: list[InferenceAttempt] = Field(default_factory=list)
    attempt_count: int = Field(default=1, ge=1, le=2)
    retry_count: int = Field(default=0, ge=0, le=1)
    usage_complete: bool = False
