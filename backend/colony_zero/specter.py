"""Versioned, evidence-bounded SPECTER advisory assessment contract."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from colony_zero.settings import ROOT_DIR


class SpecterEvidenceError(ValueError):
    """A SPECTER code is not supported by the supplied synthetic advisory."""


class SpecterResponseV1(BaseModel):
    """Compact advisory-only result; application code renders all prose."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="SpecterResponseV1")

    schema_version: Literal["specter.v1"] = Field(alias="v")
    advisory_id: Literal["SYN-ADV-001"] = Field(alias="e")
    finding_code: Literal["configuration_review_recommended"] = Field(alias="f")
    uncertainty_code: Literal["event_relationship_unestablished"] = Field(alias="u")
    evidence_sufficiency: Literal["insufficient_for_event_attribution"] = Field(alias="s")
    confidence: Literal["low"] = Field(alias="q")


SPECTER_LITERAL_CONTRACT_V1 = {
    "v": "specter.v1",
    "e": "SYN-ADV-001",
    "f": "configuration_review_recommended",
    "u": "event_relationship_unestablished",
    "s": "insufficient_for_event_attribution",
    "q": "low",
}

SPECTER_MOCK_RESPONSE_V1 = dict(SPECTER_LITERAL_CONTRACT_V1)

SPECTER_SYSTEM_PROMPT_V1 = (
    ROOT_DIR / "config" / "prompts" / "specter_system_v1.txt"
).read_text(encoding="utf-8").strip()


def project_relevant_advisories(dataset: dict) -> list[dict]:
    """Return only the selected fictional advisory and allowlisted fields."""
    advisories = dataset.get("advisories", [])
    projected = []
    for advisory in advisories:
        if advisory.get("id") != "SYN-ADV-001":
            continue
        projected.append({
            key: advisory[key]
            for key in ("id", "title", "published", "summary", "affected_product")
            if key in advisory
        })
    return projected


def validate_specter_evidence(response: SpecterResponseV1, advisories: list[dict]) -> None:
    """Require the fixed finding to be supported by the exact supplied fixture."""
    by_id = {
        advisory.get("id"): advisory
        for advisory in advisories
        if isinstance(advisory, dict) and isinstance(advisory.get("id"), str)
    }
    advisory = by_id.get(response.advisory_id)
    if advisory is None:
        raise SpecterEvidenceError("SPECTER cited an advisory absent from supplied evidence")
    title = advisory.get("title")
    summary = advisory.get("summary")
    product = advisory.get("affected_product")
    if (
        not isinstance(title, str)
        or not title.startswith("Fictional Lab Advisory:")
        or not isinstance(summary, str)
        or "recommending review of a fictional service configuration" not in summary.lower()
        or not isinstance(product, str)
        or not product.endswith("(fictional)")
    ):
        raise SpecterEvidenceError("SPECTER finding is not supported by the supplied fictional advisory")


def render_specter_result(
    response: SpecterResponseV1, advisories: list[dict], telemetry: dict
) -> dict:
    """Validate then render safe application-authored text and source provenance."""
    validate_specter_evidence(response, advisories)
    advisory = next(item for item in advisories if item["id"] == response.advisory_id)
    return {
        "schema_version": response.schema_version,
        "advisory_id": response.advisory_id,
        "source_ids": [response.advisory_id],
        "finding_code": response.finding_code,
        "finding": "The fictional advisory recommends reviewing the fictional service configuration.",
        "uncertainty_code": response.uncertainty_code,
        "uncertainty": "The supplied advisory does not establish a relationship to the synthetic events.",
        "evidence_sufficiency": response.evidence_sufficiency,
        "confidence": response.confidence,
        "title": advisory["title"],
        "summary": advisory["summary"],
        "source_type": "synthetic_fixture",
        "relevance": "No relationship to the authentication events is established by the supplied fixture.",
        "inference": telemetry,
    }
