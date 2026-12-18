"""Versioned, evidence-bounded ANALYST contract and output normalization."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from colony_zero.settings import ROOT_DIR


class FindingCode(StrEnum):
    FAILURE_BURST_OBSERVED = "burst"
    SUCCESS_FOLLOWED = "success_after"
    CAUSE_NOT_ESTABLISHED = "cause_unknown"


class AnalystEvidenceError(ValueError):
    """The structured finding does not match the exact supplied evidence."""


class UncertaintyCode(StrEnum):
    IDENTITY_CONTEXT_MISSING = "identity_missing"
    EXPECTED_ACTIVITY_UNKNOWN = "expected_unknown"
    INTENT_UNKNOWN = "intent_unknown"
    CAUSE_NOT_ESTABLISHED = "cause_unknown"


class RecommendationCode(StrEnum):
    REVIEW_AUTHORIZED_CONTEXT = "review_local"
    AVOID_UNSUPPORTED_ATTRIBUTION = "avoid_attribution"


class AnalystEvidenceFindingV1(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confidence: Literal["low"] = Field(alias="q")


class BurstFindingV1(AnalystEvidenceFindingV1):
    evidence_id: Literal["SYN-EVT-001"] = Field(alias="e")

    @property
    def evidence_ids(self) -> list[str]:
        return [self.evidence_id]


class SequenceFindingV1(AnalystEvidenceFindingV1):
    first_event_id: Literal["SYN-EVT-001"] = Field(alias="e1")
    later_event_id: Literal["SYN-EVT-002"] = Field(alias="e2")

    @property
    def evidence_ids(self) -> list[str]:
        return [self.first_event_id, self.later_event_id]


class AnalystResponseV1(BaseModel):
    """Structured codes only; all user-facing factual prose is rendered locally."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="AnalystResponseV1")

    schema_version: Literal["analyst.v1"] = Field(alias="v")
    failure_burst: BurstFindingV1 = Field(alias="b")
    later_success: SequenceFindingV1 = Field(alias="s")
    cause_not_established: SequenceFindingV1 = Field(alias="n")
    identity_context: Literal["missing"] = Field(alias="i")
    expected_activity: Literal["unknown"] = Field(alias="x")
    intent: Literal["unknown"] = Field(alias="t")
    causality: Literal["unestablished"] = Field(alias="z")
    local_review: Literal["review_local"] = Field(alias="r")
    external_action: Literal["no_external_action"] = Field(alias="a")

    @property
    def findings(self) -> list[tuple[FindingCode, AnalystEvidenceFindingV1]]:
        return [
            (FindingCode.FAILURE_BURST_OBSERVED, self.failure_burst),
            (FindingCode.SUCCESS_FOLLOWED, self.later_success),
            (FindingCode.CAUSE_NOT_ESTABLISHED, self.cause_not_established),
        ]

    @property
    def uncertainties(self) -> tuple[UncertaintyCode, ...]:
        return tuple(UncertaintyCode)

    @property
    def recommendations(self) -> tuple[RecommendationCode, ...]:
        return tuple(RecommendationCode)


# Deliberately narrow diagnostic allowlist. Only these eight rejected literal
# fields may have expected/received values summarized by the Gemini diagnostic.
ANALYST_LITERAL_DIAGNOSTIC_ALLOWLIST: dict[tuple[str, ...], str] = {
    ("v",): "analyst.v1",
    ("b", "q"): "low",
    ("s", "q"): "low",
    ("n", "q"): "low",
    ("i",): "missing",
    ("x",): "unknown",
    ("t",): "unknown",
    ("z",): "unestablished",
}


def safe_analyst_literal_mismatches(payload: object) -> tuple[tuple[str, str, str], ...]:
    """Summarize only allowlisted literal paths; never expose arbitrary output."""
    import re

    safe_value = re.compile(r"[A-Za-z0-9_.:-]{1,48}\Z")
    mismatches: list[tuple[str, str, str]] = []
    for path, expected in ANALYST_LITERAL_DIAGNOSTIC_ALLOWLIST.items():
        current = payload
        for part in path:
            current = current.get(part) if isinstance(current, dict) else None
        if current == expected:
            continue
        received = (
            current if isinstance(current, str) and safe_value.fullmatch(current)
            else "<non-string>" if not isinstance(current, str)
            else "<redacted>"
        )
        mismatches.append((".".join(path), expected, received))
    return tuple(mismatches)


ANALYST_MOCK_RESPONSE_V1 = {
    "v": "analyst.v1",
    "b": {"e": "SYN-EVT-001", "q": "low"},
    "s": {"e1": "SYN-EVT-001", "e2": "SYN-EVT-002", "q": "low"},
    "n": {"e1": "SYN-EVT-001", "e2": "SYN-EVT-002", "q": "low"},
    "i": "missing", "x": "unknown", "t": "unknown", "z": "unestablished",
    "r": "review_local", "a": "no_external_action",
}


ANALYST_SYSTEM_PROMPT_V1 = (
    ROOT_DIR / "config" / "prompts" / "analyst_system_v1.txt"
).read_text(encoding="utf-8").strip()


def project_relevant_evidence(dataset: dict) -> list[dict]:
    """Allowlist the two synthetic authentication events; drop unrelated fields."""
    events = dataset.get("events", [])
    relevant = [event for event in events if event.get("kind") in {"auth_failure_burst", "auth_success"}]
    projected = []
    for event in relevant:
        projected.append({
            key: event[key]
            for key in ("id", "timestamp", "source", "kind", "count", "window_minutes", "severity")
            if key in event
        })
    return projected


def validate_analyst_evidence(response: AnalystResponseV1, evidence: list[dict]) -> None:
    """Reject unknown IDs and code/evidence pairings not supported by this fixture."""
    by_id = {item.get("id"): item for item in evidence if isinstance(item.get("id"), str)}
    if len(by_id) != len(evidence):
        raise AnalystEvidenceError("Supplied evidence contains missing or duplicate identifiers")
    events = list(by_id.values())
    burst = next((event for event in events if event.get("kind") == "auth_failure_burst"), None)
    success = next((event for event in events if event.get("kind") == "auth_success"), None)
    if not burst or not isinstance(burst.get("count"), int) or not isinstance(burst.get("window_minutes"), int):
        raise AnalystEvidenceError("The selected fixture does not support an authentication-burst finding")
    if burst["count"] < 1 or burst["window_minutes"] < 1:
        raise AnalystEvidenceError("The selected fixture has invalid authentication-burst values")
    if not success:
        raise AnalystEvidenceError("The selected fixture does not support a subsequent-success finding")
    try:
        burst_time = datetime.fromisoformat(burst["timestamp"].replace("Z", "+00:00"))
        success_time = datetime.fromisoformat(success["timestamp"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise AnalystEvidenceError("The selected fixture has invalid event timestamps") from exc
    if success_time <= burst_time:
        raise AnalystEvidenceError("The selected fixture does not support chronological ordering")
    if any(event.get(key) not in (None, "", [], {}) for event in events
           for key in ("cause", "attribution", "intent")):
        raise AnalystEvidenceError("The selected fixture contains cause or attribution data")
    required_ids = {
        FindingCode.FAILURE_BURST_OBSERVED: {burst["id"]},
        FindingCode.SUCCESS_FOLLOWED: {burst["id"], success["id"]},
        FindingCode.CAUSE_NOT_ESTABLISHED: {burst["id"], success["id"]},
    }
    if set(response.recommendations) != set(RecommendationCode):
        raise AnalystEvidenceError("ANALYST response omitted an approved defensive recommendation")
    for code, finding in response.findings:
        cited = set(finding.evidence_ids)
        if len(cited) != len(finding.evidence_ids) or not cited <= set(by_id):
            raise AnalystEvidenceError("ANALYST output cited evidence absent from its supplied fixture")
        if not required_ids[code] <= cited:
            raise AnalystEvidenceError("ANALYST finding lacks the evidence required for its supported claim")


def normalize_analyst_result(response: AnalystResponseV1, evidence: list[dict], telemetry: dict) -> dict:
    """Render only server-authored, fixture-derived factual statements."""
    validate_analyst_evidence(response, evidence)
    by_id = {item["id"]: item for item in evidence}
    finding_text = {
        FindingCode.FAILURE_BURST_OBSERVED: (
            lambda: f"The synthetic fixture records {by_id[next(x for x in by_id if by_id[x]['kind'] == 'auth_failure_burst')]['count']} authentication failures within the recorded burst window."
        ),
        FindingCode.SUCCESS_FOLLOWED: (
            lambda: "A synthetic authentication success is timestamped after the recorded failure burst."
        ),
        FindingCode.CAUSE_NOT_ESTABLISHED: (
            lambda: "The supplied synthetic records do not establish the actor, intent, or cause of this sequence."
        ),
    }
    uncertainty_text = {
        UncertaintyCode.IDENTITY_CONTEXT_MISSING: "Identity context is unavailable in the supplied fixture.",
        UncertaintyCode.EXPECTED_ACTIVITY_UNKNOWN: "Whether the later success was expected is unknown.",
        UncertaintyCode.INTENT_UNKNOWN: "User intent is unknown.",
        UncertaintyCode.CAUSE_NOT_ESTABLISHED: "The supplied evidence does not establish a cause.",
    }
    recommendation_text = {
        RecommendationCode.REVIEW_AUTHORIZED_CONTEXT: "Review only additional authorized local context if available.",
        RecommendationCode.AVOID_UNSUPPORTED_ATTRIBUTION: "Do not attribute activity or take external action from this fixture alone.",
    }
    normalized_findings = []
    public_code = {
        FindingCode.FAILURE_BURST_OBSERVED: "failure_burst_observed",
        FindingCode.SUCCESS_FOLLOWED: "success_followed",
        FindingCode.CAUSE_NOT_ESTABLISHED: "cause_not_established",
    }
    for code, finding in response.findings:
        normalized_findings.append({
            "code": public_code[code],
            "statement": finding_text[code](),
            "evidence_ids": finding.evidence_ids,
            "confidence": finding.confidence,
            "uncertainties": [uncertainty_text[item] for item in _finding_uncertainties(code)],
            "recommendations": [recommendation_text[item] for item in _finding_recommendations(code, list(response.recommendations))],
        })
    citations = list(dict.fromkeys(
        evidence_id for _, finding in response.findings for evidence_id in finding.evidence_ids
    ))
    return {
        "schema_version": response.schema_version,
        "assessment": "The synthetic records show an authentication failure burst followed by a later success; the evidence does not establish intent or cause.",
        "confidence": "low",
        "severity": "medium_for_triage_only" if any(item.get("severity") == "medium" for item in evidence) else "unrated_for_triage",
        "evidence_ids": citations,
        "unknowns": [uncertainty_text[item] for item in response.uncertainties],
        "findings": normalized_findings,
        "recommendations": list(dict.fromkeys(
            recommendation_text[item] for item in response.recommendations
        )),
        "inference": telemetry,
    }


def _finding_uncertainties(code: FindingCode) -> tuple[UncertaintyCode, ...]:
    return {
        FindingCode.FAILURE_BURST_OBSERVED: (UncertaintyCode.IDENTITY_CONTEXT_MISSING,),
        FindingCode.SUCCESS_FOLLOWED: (UncertaintyCode.EXPECTED_ACTIVITY_UNKNOWN,),
        FindingCode.CAUSE_NOT_ESTABLISHED: (
            UncertaintyCode.IDENTITY_CONTEXT_MISSING,
            UncertaintyCode.INTENT_UNKNOWN,
            UncertaintyCode.CAUSE_NOT_ESTABLISHED,
        ),
    }[code]


def _finding_recommendations(
    code: FindingCode, selected: list[RecommendationCode]
) -> tuple[RecommendationCode, ...]:
    if code == FindingCode.CAUSE_NOT_ESTABLISHED:
        return tuple(selected)
    return (RecommendationCode.REVIEW_AUTHORIZED_CONTEXT,)
