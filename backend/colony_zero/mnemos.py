"""Versioned, evidence-bounded MNEMOS memory synthesis contract."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from colony_zero.settings import ROOT_DIR


class UnsupportedMemoryEntry(ValueError):
    """A proposed memory is not fully supported by prior validated messages."""


class MnemosResponseV1(BaseModel):
    """Compact code-only output; stored prose is authored by the application."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="MnemosResponseV1")

    schema_version: Literal["mnemos.v1"] = Field(alias="v")
    summary_code: Literal["auth_sequence_unattributed"] = Field(alias="s")
    failure_event_id: Literal["SYN-EVT-001"] = Field(alias="b")
    success_event_id: Literal["SYN-EVT-002"] = Field(alias="l")
    advisory_id: Literal["SYN-ADV-001"] = Field(alias="a")
    failure_finding_code: Literal["failure_burst_observed"] = Field(alias="f1")
    success_finding_code: Literal["success_followed"] = Field(alias="f2")
    cause_finding_code: Literal["cause_not_established"] = Field(alias="f3")
    uncertainty_code: Literal["identity_expected_intent_cause_unknown"] = Field(alias="u")
    confidence: Literal["low"] = Field(alias="q")

    @property
    def source_ids(self) -> tuple[str, str, str]:
        return self.failure_event_id, self.success_event_id, self.advisory_id

    @property
    def finding_codes(self) -> tuple[str, str, str]:
        return self.failure_finding_code, self.success_finding_code, self.cause_finding_code


MNEMOS_LITERAL_CONTRACT_V1 = {
    "v": "mnemos.v1",
    "s": "auth_sequence_unattributed",
    "b": "SYN-EVT-001",
    "l": "SYN-EVT-002",
    "a": "SYN-ADV-001",
    "f1": "failure_burst_observed",
    "f2": "success_followed",
    "f3": "cause_not_established",
    "u": "identity_expected_intent_cause_unknown",
    "q": "low",
}


MNEMOS_MOCK_RESPONSE_V1 = {
    "v": "mnemos.v1",
    "s": "auth_sequence_unattributed",
    "b": "SYN-EVT-001",
    "l": "SYN-EVT-002",
    "a": "SYN-ADV-001",
    "f1": "failure_burst_observed",
    "f2": "success_followed",
    "f3": "cause_not_established",
    "u": "identity_expected_intent_cause_unknown",
    "q": "low",
}

MNEMOS_SYSTEM_PROMPT_V1 = (
    ROOT_DIR / "config" / "prompts" / "mnemos_system_v1.txt"
).read_text(encoding="utf-8").strip()


def validate_memory_entry(
    response: MnemosResponseV1,
    *,
    available_evidence_ids: set[str],
    prior_message_evidence_ids: set[str],
    analyst_summary: dict,
) -> None:
    """Validate source provenance and require exact agreement with ANALYST."""
    sources = set(response.source_ids)
    if not sources <= available_evidence_ids:
        raise UnsupportedMemoryEntry("MNEMOS cited evidence absent from the supplied synthetic dataset")
    if not sources <= prior_message_evidence_ids:
        raise UnsupportedMemoryEntry("MNEMOS cited evidence absent from validated prior agent messages")
    findings = analyst_summary.get("findings")
    if not isinstance(findings, list):
        raise UnsupportedMemoryEntry("Validated ANALYST findings are unavailable")
    supported_codes = {finding.get("code") for finding in findings if isinstance(finding, dict)}
    if set(response.finding_codes) != supported_codes or len(supported_codes) != 3:
        raise UnsupportedMemoryEntry("MNEMOS finding references do not match the validated ANALYST result")
    if any(finding.get("confidence") != response.confidence for finding in findings):
        raise UnsupportedMemoryEntry("MNEMOS confidence conflicts with validated ANALYST findings")
    if response.uncertainty_code != "identity_expected_intent_cause_unknown":
        raise UnsupportedMemoryEntry("MNEMOS omitted required uncertainty")


def render_memory_entry(response: MnemosResponseV1, analyst_summary: dict, telemetry: dict) -> dict:
    """Build a provenance-preserving entry from approved codes, never free text."""
    return {
        "schema_version": response.schema_version,
        "summary_code": response.summary_code,
        "summary": (
            "The synthetic authentication failure burst was followed by a later success. "
            "Identity, expected activity, intent, and cause remain unknown; the evidence "
            "does not support attribution."
        ),
        "confidence": response.confidence,
        "uncertainties": list(analyst_summary["unknowns"]),
        "recommendations": list(analyst_summary["recommendations"]),
        "source_ids": list(response.source_ids),
        "source_ref": "synthetic.demo.v1",
        "contributors": ["architect", "sentinel", "analyst", "specter", "mnemos"],
        "analyst_findings": analyst_summary["findings"],
        "inference": telemetry,
    }
