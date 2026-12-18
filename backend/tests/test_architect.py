import pytest
from pydantic import ValidationError

from colony_zero.architect import (
    ARCHITECT_LITERAL_CONTRACT_V1,
    ArchitectEvidenceError,
    ArchitectResponseV1,
    project_validated_agent_outputs,
    render_architect_result,
    validate_architect_evidence,
)


def summaries():
    unknowns = [
        "Identity context is unavailable in the supplied fixture.",
        "Whether the later success was expected is unknown.",
        "User intent is unknown.",
        "The supplied evidence does not establish a cause.",
    ]
    return {
        "sentinel": {
            "schema_version": "sentinel.v1",
            "observations": [
                {"code": "authentication_failure_burst_observed", "evidence_ids": ["SYN-EVT-001"]},
                {"code": "success_after_failure_burst_observed", "evidence_ids": ["SYN-EVT-001", "SYN-EVT-002"]},
                {"code": "outbound_policy_blocks_observed", "evidence_ids": ["SYN-EVT-003"]},
            ],
            "hypothesis": {"code": "cause_unestablished",
                           "uncertainty_code": "identity_intent_cause_unknown", "confidence": "low"},
        },
        "analyst": {
            "schema_version": "analyst.v1",
            "findings": [
                {"code": "failure_burst_observed", "evidence_ids": ["SYN-EVT-001"], "confidence": "low"},
                {"code": "success_followed", "evidence_ids": ["SYN-EVT-001", "SYN-EVT-002"], "confidence": "low"},
                {"code": "cause_not_established", "evidence_ids": ["SYN-EVT-001", "SYN-EVT-002"], "confidence": "low"},
            ],
            "evidence_ids": ["SYN-EVT-001", "SYN-EVT-002"], "unknowns": unknowns,
        },
        "specter": {
            "schema_version": "specter.v1", "advisory_id": "SYN-ADV-001",
            "source_ids": ["SYN-ADV-001"], "finding_code": "configuration_review_recommended",
            "uncertainty_code": "event_relationship_unestablished",
            "evidence_sufficiency": "insufficient_for_event_attribution", "confidence": "low",
        },
        "mnemos": {
            "schema_version": "mnemos.v1",
            "source_ids": ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"],
            "source_ref": "synthetic.demo.v1", "confidence": "low", "uncertainties": unknowns,
        },
    }


def test_architect_accepts_validated_agent_outputs_and_renders_bounded_summary():
    projection, available_ids = project_validated_agent_outputs(summaries())
    response = ArchitectResponseV1.model_validate(ARCHITECT_LITERAL_CONTRACT_V1)
    rendered = render_architect_result(response, available_ids, {"provider": "mock", "model": "deterministic"})

    assert set(projection) == {"dataset_id", "sentinel", "analyst", "specter", "mnemos"}
    assert projection["dataset_id"] == "synthetic.demo.v1"
    assert available_ids == {"SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001"}
    assert rendered["schema_version"] == "architect.v1"
    assert set(rendered["evidence_ids"]) == available_ids
    assert rendered["confidence"] == "low"
    assert rendered["action_boundary"] == "no_external_action"
    assert len(rendered["recommendations"]) <= 2


def test_standalone_diagnostic_builds_validated_context_from_bundled_fictional_data():
    import json
    from scripts.gemini_architect_diagnostics import build_fictional_validated_inputs
    from colony_zero.settings import Settings

    settings = Settings(_env_file=None)
    dataset = json.loads(settings.synthetic_dataset_path.read_text(encoding="utf-8"))
    fixture_summaries = build_fictional_validated_inputs(dataset)
    projection, evidence_ids = project_validated_agent_outputs(fixture_summaries)
    assert set(projection) == {"dataset_id", "sentinel", "analyst", "specter", "mnemos"}
    assert evidence_ids == {"SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001"}


@pytest.mark.parametrize("agent_id,mutate", [
    ("sentinel", lambda value: value["observations"][0].update(code="confirmed_intruder")),
    ("analyst", lambda value: value["findings"][0].update(code="malicious_actor")),
    ("specter", lambda value: value.update(uncertainty_code="advisory_confirmed_cause")),
    ("mnemos", lambda value: value.update(source_ids=["SYN-EVT-999"])),
])
def test_architect_rejects_unsupported_upstream_claims(agent_id, mutate):
    data = summaries()
    mutate(data[agent_id])
    with pytest.raises(ArchitectEvidenceError):
        project_validated_agent_outputs(data)


def test_architect_rejects_invalid_evidence_and_action_contracts():
    _, available_ids = project_validated_agent_outputs(summaries())
    invalid_reference = {**ARCHITECT_LITERAL_CONTRACT_V1, "e3": "SYN-EVT-999"}
    with pytest.raises(ValidationError):
        ArchitectResponseV1.model_validate(invalid_reference)

    response = ArchitectResponseV1.model_validate(ARCHITECT_LITERAL_CONTRACT_V1)
    with pytest.raises(ArchitectEvidenceError):
        validate_architect_evidence(response, available_ids - {"SYN-ADV-001"})

    with pytest.raises(ValidationError):
        ArchitectResponseV1.model_validate({**ARCHITECT_LITERAL_CONTRACT_V1, "x": "execute_command"})
