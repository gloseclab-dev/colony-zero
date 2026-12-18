import pytest
from pydantic import ValidationError

from colony_zero.mnemos import (
    MNEMOS_MOCK_RESPONSE_V1,
    MnemosResponseV1,
    UnsupportedMemoryEntry,
    render_memory_entry,
    validate_memory_entry,
)
from colony_zero.llm.gemini import normalize_gemini_schema


def sample_analyst():
    return {
        "findings": [
            {"code": "failure_burst_observed", "confidence": "low"},
            {"code": "success_followed", "confidence": "low"},
            {"code": "cause_not_established", "confidence": "low"},
        ]
    }


def validate(response=None, *, sources=None, analyst=None):
    entry = MnemosResponseV1.model_validate(response or MNEMOS_MOCK_RESPONSE_V1)
    validate_memory_entry(
        entry,
        available_evidence_ids=sources or {"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
        prior_message_evidence_ids=sources or {"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
        analyst_summary=analyst or sample_analyst(),
    )


def test_mnemos_schema_accepts_compact_versioned_supported_response():
    validate()


def test_gemini_transport_schema_preserves_all_mnemos_literal_values():
    authoritative = MnemosResponseV1.model_json_schema()
    transported = normalize_gemini_schema(authoritative)

    def collect_literals(value):
        found = []
        if isinstance(value, dict):
            if "const" in value:
                found.append(("const", value["const"]))
            if "enum" in value:
                found.append(("enum", value["enum"]))
            for nested in value.values():
                found.extend(collect_literals(nested))
        elif isinstance(value, list):
            for nested in value:
                found.extend(collect_literals(nested))
        return found

    literals = collect_literals(transported)
    expected = set(MNEMOS_MOCK_RESPONSE_V1.values())
    assert all(kind == "enum" and len(values) == 1 for kind, values in literals)
    assert {values[0] for _, values in literals} == expected
    assert "const" in repr(authoritative)  # Original Pydantic schema remains untouched.
    assert "const" not in repr(transported)


def test_mnemos_response_retains_provenance_and_application_authored_memory():
    response = MnemosResponseV1.model_validate(MNEMOS_MOCK_RESPONSE_V1)
    analyst = sample_analyst()
    validate_memory_entry(
        response,
        available_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
        prior_message_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
        analyst_summary=analyst,
    )
    rendered = render_memory_entry(response, {**analyst, "unknowns": [], "recommendations": []}, {})
    assert rendered["source_ids"] == ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]
    assert rendered["source_ref"] == "synthetic.demo.v1"
    assert rendered["summary"].startswith("The synthetic authentication")


@pytest.mark.parametrize(
    "change",
    [
        {"b": "SYN-EVT-999"},
        {"s": "an invented conclusion"},
        {"f3": "confirmed_attacker"},
        {"q": "high"},
    ],
)
def test_mnemos_schema_rejects_fabricated_codes_confidence_and_free_text(change):
    with pytest.raises(ValidationError):
        MnemosResponseV1.model_validate({**MNEMOS_MOCK_RESPONSE_V1, **change})


def test_memory_validator_rejects_sources_absent_from_dataset_or_prior_messages():
    entry = MnemosResponseV1.model_validate(MNEMOS_MOCK_RESPONSE_V1)
    with pytest.raises(UnsupportedMemoryEntry, match="absent from the supplied"):
        validate_memory_entry(
            entry,
            available_evidence_ids={"SYN-EVT-001", "SYN-EVT-002"},
            prior_message_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
            analyst_summary=sample_analyst(),
        )
    with pytest.raises(UnsupportedMemoryEntry, match="absent from validated prior"):
        validate_memory_entry(
            entry,
            available_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
            prior_message_evidence_ids={"SYN-EVT-001", "SYN-EVT-002"},
            analyst_summary=sample_analyst(),
        )


def test_memory_validator_rejects_findings_not_supported_by_analyst():
    with pytest.raises(UnsupportedMemoryEntry, match="do not match"):
        validate(analyst={"findings": [{"code": "made_up", "confidence": "low"}]})
