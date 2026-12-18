"""Versioned, evidence-bounded final ARCHITECT mission synthesis."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from colony_zero.settings import ROOT_DIR


class ArchitectEvidenceError(ValueError):
    """The synthesis input or output is not supported by validated agent results."""


class ArchitectResponseV1(BaseModel):
    """Compact code-only mission synthesis; prose is rendered by application code."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="ArchitectResponseV1")

    schema_version: Literal["architect.v1"] = Field(alias="v")
    synthesis_code: Literal["fictional_defensive_review_unattributed"] = Field(alias="s")
    failure_event_id: Literal["SYN-EVT-001"] = Field(alias="e1")
    later_success_event_id: Literal["SYN-EVT-002"] = Field(alias="e2")
    policy_event_id: Literal["SYN-EVT-003"] = Field(alias="e3")
    advisory_id: Literal["SYN-ADV-001"] = Field(alias="a")
    uncertainty_code: Literal["cause_and_advisory_relationship_unestablished"] = Field(alias="u")
    confidence: Literal["low"] = Field(alias="q")
    recommendation_code: Literal["review_authorized_local_context"] = Field(alias="r")
    action_boundary: Literal["no_external_action"] = Field(alias="x")


ARCHITECT_LITERAL_CONTRACT_V1 = {
    "v": "architect.v1",
    "s": "fictional_defensive_review_unattributed",
    "e1": "SYN-EVT-001",
    "e2": "SYN-EVT-002",
    "e3": "SYN-EVT-003",
    "a": "SYN-ADV-001",
    "u": "cause_and_advisory_relationship_unestablished",
    "q": "low",
    "r": "review_authorized_local_context",
    "x": "no_external_action",
}

ARCHITECT_MOCK_RESPONSE_V1 = dict(ARCHITECT_LITERAL_CONTRACT_V1)

ARCHITECT_SYSTEM_PROMPT_V1 = (
    ROOT_DIR / "config" / "prompts" / "architect_system_v1.txt"
).read_text(encoding="utf-8").strip()

_ANALYST_UNKNOWNS = [
    "Identity context is unavailable in the supplied fixture.",
    "Whether the later success was expected is unknown.",
    "User intent is unknown.",
    "The supplied evidence does not establish a cause.",
]


def project_validated_agent_outputs(summaries: dict[str, dict]) -> tuple[dict, set[str]]:
    """Validate prior application results and project only bounded codes and references."""
    try:
        sentinel = summaries["sentinel"]
        analyst = summaries["analyst"]
        specter = summaries["specter"]
        mnemos = summaries["mnemos"]
    except (KeyError, TypeError) as exc:
        raise ArchitectEvidenceError("ARCHITECT requires all four validated agent results") from exc
    if any(not isinstance(item, dict) for item in (sentinel, analyst, specter, mnemos)):
        raise ArchitectEvidenceError("ARCHITECT received a malformed agent result")
    hypothesis = sentinel.get("hypothesis")

    expected_sentinel = [
        ("authentication_failure_burst_observed", ["SYN-EVT-001"]),
        ("success_after_failure_burst_observed", ["SYN-EVT-001", "SYN-EVT-002"]),
        ("outbound_policy_blocks_observed", ["SYN-EVT-003"]),
    ]
    sentinel_observations = sentinel.get("observations")
    if (
        sentinel.get("schema_version") != "sentinel.v1"
        or not isinstance(sentinel_observations, list)
        or [(item.get("code"), item.get("evidence_ids")) for item in sentinel_observations
            if isinstance(item, dict)] != expected_sentinel
        or len(sentinel_observations) != 3
        or not isinstance(hypothesis, dict)
        or hypothesis.get("code") != "cause_unestablished"
        or hypothesis.get("uncertainty_code") != "identity_intent_cause_unknown"
        or hypothesis.get("confidence") != "low"
    ):
        raise ArchitectEvidenceError("ARCHITECT received an invalid SENTINEL summary")

    expected_analyst = {
        "failure_burst_observed": ["SYN-EVT-001"],
        "success_followed": ["SYN-EVT-001", "SYN-EVT-002"],
        "cause_not_established": ["SYN-EVT-001", "SYN-EVT-002"],
    }
    findings = analyst.get("findings")
    if (
        analyst.get("schema_version") != "analyst.v1"
        or not isinstance(findings, list)
        or len(findings) != 3
        or any(not isinstance(item, dict) for item in findings)
        or {item.get("code") for item in findings if isinstance(item, dict)} != set(expected_analyst)
        or any(item.get("evidence_ids") != expected_analyst.get(item.get("code"))
               or item.get("confidence") != "low" for item in findings if isinstance(item, dict))
        or analyst.get("evidence_ids") != ["SYN-EVT-001", "SYN-EVT-002"]
        or analyst.get("unknowns") != _ANALYST_UNKNOWNS
    ):
        raise ArchitectEvidenceError("ARCHITECT received an invalid ANALYST summary")

    if (
        specter.get("schema_version") != "specter.v1"
        or specter.get("advisory_id") != "SYN-ADV-001"
        or specter.get("source_ids") != ["SYN-ADV-001"]
        or specter.get("finding_code") != "configuration_review_recommended"
        or specter.get("uncertainty_code") != "event_relationship_unestablished"
        or specter.get("evidence_sufficiency") != "insufficient_for_event_attribution"
        or specter.get("confidence") != "low"
    ):
        raise ArchitectEvidenceError("ARCHITECT received an invalid SPECTER summary")

    if (
        mnemos.get("schema_version") != "mnemos.v1"
        or mnemos.get("source_ids") != ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]
        or mnemos.get("source_ref") != "synthetic.demo.v1"
        or mnemos.get("confidence") != "low"
        or mnemos.get("uncertainties") != _ANALYST_UNKNOWNS
    ):
        raise ArchitectEvidenceError("ARCHITECT received an invalid MNEMOS summary")

    allowed_evidence = {
        "SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001",
    }
    projection = {
        "dataset_id": "synthetic.demo.v1",
        "sentinel": {
            "observations": [
                {"code": code, "evidence_ids": ids} for code, ids in expected_sentinel
            ],
            "hypothesis": "cause_unestablished",
            "uncertainty": "identity_intent_cause_unknown",
            "confidence": "low",
        },
        "analyst": {
            "findings": [
                {"code": code, "evidence_ids": ids, "confidence": "low"}
                for code, ids in expected_analyst.items()
            ],
            "uncertainty": "identity_expected_intent_cause_unknown",
        },
        "specter": {
            "finding": "configuration_review_recommended",
            "evidence_ids": ["SYN-ADV-001"],
            "uncertainty": "event_relationship_unestablished",
            "confidence": "low",
        },
        "mnemos": {
            "source_ids": ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"],
            "uncertainty": "identity_expected_intent_cause_unknown",
            "confidence": "low",
        },
    }
    return projection, allowed_evidence


def validate_architect_evidence(
    response: ArchitectResponseV1, available_evidence_ids: set[str]
) -> None:
    """Require each fixed citation to exist among the four validated summaries."""
    cited = {
        response.failure_event_id,
        response.later_success_event_id,
        response.policy_event_id,
        response.advisory_id,
    }
    if not cited <= available_evidence_ids:
        raise ArchitectEvidenceError("ARCHITECT cited evidence absent from validated agent outputs")
    if cited != {
        "SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001",
    }:
        raise ArchitectEvidenceError("ARCHITECT omitted evidence required for mission synthesis")


def render_architect_result(
    response: ArchitectResponseV1, available_evidence_ids: set[str], inference: dict
) -> dict:
    """Render a safe application-authored synthesis from the closed response codes."""
    validate_architect_evidence(response, available_evidence_ids)
    return {
        "schema_version": response.schema_version,
        "summary_code": response.synthesis_code,
        "summary": (
            "The fictional telemetry records an authentication failure burst followed by a later success "
            "and separate outbound policy blocks. The supplied advisory does not establish a relationship "
            "to these events; identity, intent, and cause remain unknown."
        ),
        "evidence_ids": [
            response.failure_event_id, response.later_success_event_id,
            response.policy_event_id, response.advisory_id,
        ],
        "uncertainty_code": response.uncertainty_code,
        "uncertainty": "The evidence does not establish identity, intent, cause, or a relationship between the advisory and telemetry.",
        "confidence": response.confidence,
        "recommendations": [
            "Review additional authorized local context if available.",
            "Do not attribute activity or take external action from these records alone.",
        ],
        "action_boundary": response.action_boundary,
        "inference": inference,
    }
