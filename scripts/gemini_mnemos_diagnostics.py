"""One-shot authenticated Gemini MNEMOS-schema validation.

Uses only the bundled fictional defensive fixture and synthetic, validated
upstream message projections. It performs no mission execution or database
writes and reports no prompts, model output, provider bodies, or credentials.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from colony_zero.llm.errors import InvalidProviderResponse  # noqa: E402
from colony_zero.llm.models import InferenceRequest  # noqa: E402
from colony_zero.llm.registry import build_llm_gateway  # noqa: E402
from colony_zero.mnemos import (  # noqa: E402
    MNEMOS_LITERAL_CONTRACT_V1,
    MNEMOS_SYSTEM_PROMPT_V1,
    MnemosResponseV1,
    render_memory_entry,
    validate_memory_entry,
)
from colony_zero.settings import Settings  # noqa: E402


def build_synthetic_inputs() -> tuple[dict, dict, set[str]]:
    """Construct the bounded synthetic evidence and validated upstream result."""
    dataset = json.loads(
        (ROOT / "config" / "datasets" / "synthetic_events.json").read_text(encoding="utf-8")
    )
    evidence = [
        {key: event[key] for key in ("id", "timestamp", "source", "kind", "count", "window_minutes", "severity")
         if key in event}
        for event in dataset["events"]
        if event.get("id") in {"SYN-EVT-001", "SYN-EVT-002"}
    ]
    advisory = next(item for item in dataset["advisories"] if item.get("id") == "SYN-ADV-001")
    evidence.append({key: advisory[key] for key in ("id", "title", "published", "summary", "affected_product")})

    analyst_summary = {
        "findings": [
            {"code": "failure_burst_observed", "confidence": "low"},
            {"code": "success_followed", "confidence": "low"},
            {"code": "cause_not_established", "confidence": "low"},
        ],
        "unknowns": [
            "Identity context is unavailable in the supplied fixture.",
            "Whether the later success was expected is unknown.",
            "User intent is unknown.",
            "The supplied evidence does not establish a cause.",
        ],
        "recommendations": ["review_local", "avoid_attribution"],
    }
    prior_messages = [
        {"sender": "architect", "recipient": "sentinel", "type": "task.propose", "payload": {"source_ids": []}},
        {"sender": "sentinel", "recipient": "analyst", "type": "task.progress", "payload": {"source_ids": ["SYN-EVT-001", "SYN-EVT-002"]}},
        {"sender": "analyst", "recipient": "specter", "type": "task.progress", "payload": {"findings": analyst_summary["findings"]}},
        {"sender": "specter", "recipient": "mnemos", "type": "task.progress", "payload": {"source_ids": ["SYN-ADV-001"], "relation_to_events": "not_established"}},
    ]
    uncertainty_codes = ["identity_missing", "expected_unknown", "intent_unknown", "cause_unknown"]
    payload = {
        "dataset_id": dataset["dataset_id"],
        "evidence": evidence,
        "previous_messages": prior_messages,
        "uncertainty_codes": uncertainty_codes,
    }
    return payload, analyst_summary, {item["id"] for item in evidence}


def _safe_provider_failure(exc: InvalidProviderResponse) -> str:
    details = [f"stage={exc.stage or 'unknown'}", f"reason={exc.reason_code or 'unknown'}"]
    if exc.validation_fields:
        details.append("fields=" + ",".join(exc.validation_fields))
    if exc.provider_status:
        details.append(f"provider_status={exc.provider_status}")
    if exc.provider_error_code:
        details.append(f"provider_error_code={exc.provider_error_code}")
    if exc.json_position is not None:
        details.append(f"json_position={exc.json_position}")
    return " ".join(details)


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

    payload, analyst_summary, evidence_ids = build_synthetic_inputs()
    request = InferenceRequest(
        system_prompt=MNEMOS_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps(
            {"validated_synthetic_inputs": payload,
             "required_output_values": MNEMOS_LITERAL_CONTRACT_V1},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        max_output_tokens=192,
    )
    gateway = build_llm_gateway(settings, provider_id="gemini")
    try:
        parsed, result = await gateway.infer(
            request, MnemosResponseV1, cloud_consent=settings.gemini_cloud_consent
        )
    except InvalidProviderResponse as exc:
        print("FAIL: MNEMOS provider output rejected (" + _safe_provider_failure(exc) + ").")
        return 1
    except Exception as exc:
        # Exception text may contain provider details or untrusted content.
        print(f"FAIL: MNEMOS inference failed (type={type(exc).__name__}; stage=provider_inference).")
        return 1

    try:
        validate_memory_entry(
            parsed,
            available_evidence_ids=evidence_ids,
            prior_message_evidence_ids=evidence_ids,
            analyst_summary=analyst_summary,
        )
        memory_projection = render_memory_entry(
            parsed,
            analyst_summary,
            {"provider": result.provider_id, "model": result.model, "status": "success",
             "latency_ms": result.latency_ms,
             "input_tokens": result.usage.input_tokens,
             "output_tokens": result.usage.output_tokens},
        )
        if memory_projection["source_ids"] != ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]:
            raise ValueError("memory provenance projection mismatch")
    except Exception as exc:
        print(f"FAIL: MNEMOS provenance validation failed (type={type(exc).__name__}; stage=provenance_validation).")
        return 1

    print(
        "PASS: MNEMOS schema and provenance validated "
        f"provider={result.provider_id} model={result.model} "
        f"latency_ms={result.latency_ms} "
        f"input_tokens={result.usage.input_tokens} "
        f"output_tokens={result.usage.output_tokens} "
        f"source_references={len(parsed.source_ids)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
