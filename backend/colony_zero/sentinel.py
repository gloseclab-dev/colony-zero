"""Versioned, evidence-bounded SENTINEL synthetic telemetry assessment."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from colony_zero.settings import ROOT_DIR


class SentinelEvidenceError(ValueError):
    """A SENTINEL observation or hypothesis is unsupported by its fixture."""


class SentinelObservationsV1(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    failure_burst_code: Literal["authentication_failure_burst_observed"] = Field(alias="fb")
    failure_burst_event_id: Literal["SYN-EVT-001"] = Field(alias="fe")
    later_success_code: Literal["success_after_failure_burst_observed"] = Field(alias="sc")
    later_success_event_id: Literal["SYN-EVT-002"] = Field(alias="se")
    policy_blocks_code: Literal["outbound_policy_blocks_observed"] = Field(alias="pc")
    policy_event_id: Literal["SYN-EVT-003"] = Field(alias="pe")


class SentinelHypothesesV1(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    hypothesis_code: Literal["cause_unestablished"] = Field(alias="c")
    uncertainty_code: Literal["identity_intent_cause_unknown"] = Field(alias="u")
    confidence: Literal["low"] = Field(alias="q")


class SentinelResponseV1(BaseModel):
    """Structured observations and hypotheses; application renders all prose."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="SentinelResponseV1")

    schema_version: Literal["sentinel.v1"] = Field(alias="v")
    observations: SentinelObservationsV1 = Field(alias="o")
    hypotheses: SentinelHypothesesV1 = Field(alias="h")


SENTINEL_LITERAL_CONTRACT_V1 = {
    "v": "sentinel.v1",
    "o": {
        "fb": "authentication_failure_burst_observed",
        "fe": "SYN-EVT-001",
        "sc": "success_after_failure_burst_observed",
        "se": "SYN-EVT-002",
        "pc": "outbound_policy_blocks_observed",
        "pe": "SYN-EVT-003",
    },
    "h": {
        "c": "cause_unestablished",
        "u": "identity_intent_cause_unknown",
        "q": "low",
    },
}

SENTINEL_MOCK_RESPONSE_V1 = {
    "v": "sentinel.v1",
    "o": dict(SENTINEL_LITERAL_CONTRACT_V1["o"]),
    "h": dict(SENTINEL_LITERAL_CONTRACT_V1["h"]),
}

SENTINEL_SYSTEM_PROMPT_V1 = (
    ROOT_DIR / "config" / "prompts" / "sentinel_system_v1.txt"
).read_text(encoding="utf-8").strip()


def project_synthetic_telemetry(dataset: dict) -> list[dict]:
    """Allowlist only the three bundled synthetic security event records."""
    events = dataset.get("events", [])
    projected = []
    expected_ids = {"SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003"}
    for event in events:
        if event.get("id") not in expected_ids:
            continue
        projected.append({
            key: event[key]
            for key in ("id", "timestamp", "kind", "count", "window_minutes", "severity")
            if key in event
        })
    return projected


def validate_sentinel_evidence(response: SentinelResponseV1, telemetry: list[dict]) -> None:
    """Validate observation codes against the cited event contents and ordering."""
    by_id = {
        event.get("id"): event
        for event in telemetry
        if isinstance(event, dict) and isinstance(event.get("id"), str)
    }
    if len(by_id) != len(telemetry) or set(by_id) != {
        "SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003",
    }:
        raise SentinelEvidenceError("SENTINEL requires the complete bounded synthetic event set")

    burst = by_id[response.observations.failure_burst_event_id]
    success = by_id[response.observations.later_success_event_id]
    policy_event = by_id[response.observations.policy_event_id]
    if burst.get("kind") != "auth_failure_burst":
        raise SentinelEvidenceError("Failure-burst observation does not match its cited event")
    count, window = burst.get("count"), burst.get("window_minutes")
    if not isinstance(count, int) or isinstance(count, bool) or count < 5:
        raise SentinelEvidenceError("Supplied event does not meet the configured burst threshold")
    if not isinstance(window, int) or isinstance(window, bool) or not 1 <= window <= 5:
        raise SentinelEvidenceError("Supplied event has an unsupported burst window")
    if success.get("kind") != "auth_success":
        raise SentinelEvidenceError("Success observation does not match its cited event")
    if policy_event.get("kind") != "outbound_policy_block":
        raise SentinelEvidenceError("Policy-block observation does not match its cited event")
    policy_count = policy_event.get("count")
    if not isinstance(policy_count, int) or isinstance(policy_count, bool) or policy_count < 1:
        raise SentinelEvidenceError("Policy-block observation has no supporting event count")
    try:
        burst_timestamp = burst["timestamp"]
        success_timestamp = success["timestamp"]
        if not isinstance(burst_timestamp, str) or not isinstance(success_timestamp, str):
            raise TypeError
        burst_time = datetime.fromisoformat(burst_timestamp.replace("Z", "+00:00"))
        success_time = datetime.fromisoformat(success_timestamp.replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise SentinelEvidenceError("Synthetic telemetry timestamps are invalid") from exc
    if success_time <= burst_time:
        raise SentinelEvidenceError("Later-success observation is not chronologically supported")
    if any("cause" in event or "actor" in event or "intent" in event for event in telemetry):
        raise SentinelEvidenceError("Synthetic telemetry does not support attribution or causal hypotheses")


def render_sentinel_result(
    response: SentinelResponseV1, telemetry: list[dict], inference: dict
) -> dict:
    """Validate and render application-authored observations/hypothesis prose."""
    validate_sentinel_evidence(response, telemetry)
    by_id = {event["id"]: event for event in telemetry}
    burst = by_id[response.observations.failure_burst_event_id]
    policy = by_id[response.observations.policy_event_id]
    return {
        "schema_version": response.schema_version,
        "event_ids": [
            response.observations.failure_burst_event_id,
            response.observations.later_success_event_id,
            response.observations.policy_event_id,
        ],
        "observations": [
            {
                "code": response.observations.failure_burst_code,
                "statement": (
                    f"The synthetic fixture records {burst['count']} authentication failures "
                    f"within {burst['window_minutes']} minutes."
                ),
                "evidence_ids": [response.observations.failure_burst_event_id],
            },
            {
                "code": response.observations.later_success_code,
                "statement": "A synthetic authentication success is timestamped after the failure burst.",
                "evidence_ids": [response.observations.failure_burst_event_id,
                                 response.observations.later_success_event_id],
            },
            {
                "code": response.observations.policy_blocks_code,
                "statement": f"The synthetic fixture records {policy['count']} outbound policy blocks.",
                "evidence_ids": [response.observations.policy_event_id],
            },
        ],
        "hypothesis": {
            "code": response.hypotheses.hypothesis_code,
            "statement": "The available records do not establish identity, intent, or cause.",
            "uncertainty_code": response.hypotheses.uncertainty_code,
            "confidence": response.hypotheses.confidence,
        },
        "inference": inference,
    }
