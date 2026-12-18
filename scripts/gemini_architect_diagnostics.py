"""One explicit Gemini ARCHITECT schema check using bundled fictional outputs."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from colony_zero.analyst import (  # noqa: E402
    ANALYST_MOCK_RESPONSE_V1,
    AnalystResponseV1,
    normalize_analyst_result,
    project_relevant_evidence,
    validate_analyst_evidence,
)
from colony_zero.architect import (  # noqa: E402
    ARCHITECT_LITERAL_CONTRACT_V1,
    ARCHITECT_SYSTEM_PROMPT_V1,
    ArchitectResponseV1,
    project_validated_agent_outputs,
    render_architect_result,
)
from colony_zero.llm.errors import InvalidProviderResponse  # noqa: E402
from colony_zero.llm.models import InferenceRequest  # noqa: E402
from colony_zero.llm.registry import build_llm_gateway  # noqa: E402
from colony_zero.mnemos import (  # noqa: E402
    MNEMOS_MOCK_RESPONSE_V1,
    MnemosResponseV1,
    render_memory_entry,
    validate_memory_entry,
)
from colony_zero.settings import Settings  # noqa: E402
from colony_zero.sentinel import (  # noqa: E402
    SENTINEL_MOCK_RESPONSE_V1,
    SentinelResponseV1,
    project_synthetic_telemetry,
    render_sentinel_result,
)
from colony_zero.specter import (  # noqa: E402
    SPECTER_MOCK_RESPONSE_V1,
    SpecterResponseV1,
    project_relevant_advisories,
    render_specter_result,
)


def build_fictional_validated_inputs(dataset: dict) -> dict:
    telemetry = project_synthetic_telemetry(dataset)
    sentinel = render_sentinel_result(
        SentinelResponseV1.model_validate(SENTINEL_MOCK_RESPONSE_V1), telemetry,
        {"provider": "mock-fixture", "model": "synthetic-contract"},
    )
    evidence = project_relevant_evidence(dataset)
    analyst_response = AnalystResponseV1.model_validate(ANALYST_MOCK_RESPONSE_V1)
    validate_analyst_evidence(analyst_response, evidence)
    analyst = normalize_analyst_result(
        analyst_response, evidence, {"provider": "mock-fixture", "model": "synthetic-contract"}
    )
    advisories = project_relevant_advisories(dataset)
    specter = render_specter_result(
        SpecterResponseV1.model_validate(SPECTER_MOCK_RESPONSE_V1), advisories,
        {"provider": "mock-fixture", "model": "synthetic-contract"},
    )
    mnemos_response = MnemosResponseV1.model_validate(MNEMOS_MOCK_RESPONSE_V1)
    available_ids = {
        item["id"] for item in [*dataset.get("events", []), *dataset.get("advisories", [])]
    }
    validate_memory_entry(
        mnemos_response,
        available_evidence_ids=available_ids,
        prior_message_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001"},
        analyst_summary=analyst,
    )
    memory = render_memory_entry(
        mnemos_response, analyst, {"provider": "mock-fixture", "model": "synthetic-contract"}
    )
    mnemos = {
        "schema_version": memory["schema_version"],
        "source_ids": memory["source_ids"],
        "source_ref": memory["source_ref"],
        "confidence": memory["confidence"],
        "uncertainties": memory["uncertainties"],
    }
    return {"sentinel": sentinel, "analyst": analyst, "specter": specter, "mnemos": mnemos}


async def main() -> int:
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        print("BLOCKED: GEMINI_API_KEY is not configured in this process.")
        return 2
    settings = Settings()
    if not settings.gemini_cloud_consent:
        print("BLOCKED: set COLONY_GEMINI_CLOUD_CONSENT=true for this explicit test.")
        return 2
    if settings.llm_local_only:
        print("BLOCKED: set COLONY_LLM_LOCAL_ONLY=false for this explicit cloud test.")
        return 2

    dataset = json.loads(settings.synthetic_dataset_path.read_text(encoding="utf-8"))
    summaries = build_fictional_validated_inputs(dataset)
    projection, available_evidence_ids = project_validated_agent_outputs(summaries)
    request = InferenceRequest(
        system_prompt=ARCHITECT_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps(
            {"validated_agent_outputs": projection,
             "required_output_values": ARCHITECT_LITERAL_CONTRACT_V1},
            ensure_ascii=False, separators=(",", ":"),
        ),
        max_output_tokens=min(settings.llm_max_output_tokens, 192),
    )
    gateway = build_llm_gateway(settings, provider_id="gemini")
    try:
        response, inference = await gateway.infer(
            request, ArchitectResponseV1, cloud_consent=settings.gemini_cloud_consent
        )
        result = render_architect_result(
            response, available_evidence_ids,
            {"provider": inference.provider_id, "model": inference.model},
        )
    except InvalidProviderResponse as exc:
        details = [f"stage={exc.stage or 'unknown'}", f"reason={exc.reason_code or 'unknown'}"]
        if exc.validation_fields:
            details.append("fields=" + ",".join(exc.validation_fields))
        print("FAIL: ARCHITECT response rejected (" + " ".join(details) + ").")
        return 1
    except Exception as exc:
        print(f"FAIL: ARCHITECT inference failed (type={type(exc).__name__}).")
        return 1

    print(
        "PASS: ARCHITECT schema and evidence validated "
        f"provider={inference.provider_id} model={inference.model} "
        f"latency_ms={inference.latency_ms} input_tokens={inference.usage.input_tokens} "
        f"output_tokens={inference.usage.output_tokens} evidence_references={len(result['evidence_ids'])} "
        f"uncertainty={result['uncertainty_code']} action_boundary={result['action_boundary']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
