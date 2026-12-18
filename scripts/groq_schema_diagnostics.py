"""Validate actual ANALYST and MNEMOS contracts with one explicitly selected Groq mode."""

from __future__ import annotations

import asyncio
import json
import os
from time import perf_counter

from colony_zero.analyst import (
    ANALYST_SYSTEM_PROMPT_V1,
    AnalystResponseV1,
    ANALYST_MOCK_RESPONSE_V1,
    normalize_analyst_result,
    project_relevant_evidence,
    validate_analyst_evidence,
)
from colony_zero.llm.models import InferenceRequest
from colony_zero.llm.errors import ProviderRequestRejected
from colony_zero.llm.registry import build_llm_gateway
from colony_zero.mnemos import (
    MNEMOS_SYSTEM_PROMPT_V1,
    MnemosResponseV1,
    validate_memory_entry,
)
from colony_zero.settings import Settings


async def main() -> int:
    if not os.environ.get("GROQ_API_KEY", "").strip():
        print("GROQ_API_KEY is not available to this Python process; no requests sent.")
        return 2
    settings = Settings()
    if settings.mode != "groq" or settings.llm_local_only or not settings.groq_cloud_consent:
        print("Refusing diagnostics: select Groq, disable local-only mode, and explicitly enable cloud consent.")
        return 2
    if settings.groq_response_mode not in {"json_schema", "json_object"}:
        print("Refusing diagnostics: response mode must be explicitly json_schema or json_object.")
        return 2

    dataset = json.loads(settings.synthetic_dataset_path.read_text(encoding="utf-8"))
    evidence = project_relevant_evidence(dataset)
    gateway = build_llm_gateway(settings, provider_id="groq")
    analyst_request = InferenceRequest(
        system_prompt=ANALYST_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps(
            {"dataset_id": dataset["dataset_id"], "synthetic_evidence": evidence},
            separators=(",", ":"),
        ),
        max_output_tokens=min(settings.llm_max_output_tokens, 512),
    )

    started = perf_counter()
    try:
        analyst, analyst_meta = await gateway.infer(
            analyst_request, AnalystResponseV1, cloud_consent=True
        )
        validate_analyst_evidence(analyst, evidence)
        analyst_result = normalize_analyst_result(analyst, evidence, {})

        # Synthetic projections mirror the safe, provenance-limited mission inputs.
        prior_messages = [
            {"sender": "architect", "recipient": "sentinel", "type": "task.propose", "payload": {}},
            {"sender": "sentinel", "recipient": "analyst", "type": "task.progress",
             "payload": {"source_ids": ["SYN-EVT-001", "SYN-EVT-002"]}},
            {"sender": "analyst", "recipient": "specter", "type": "task.progress",
             "payload": {"findings": [
                 {"code": "failure_burst_observed", "source_ids": ["SYN-EVT-001"], "confidence": "low"},
                 {"code": "success_followed", "source_ids": ["SYN-EVT-001", "SYN-EVT-002"], "confidence": "low"},
                 {"code": "cause_not_established", "source_ids": ["SYN-EVT-001", "SYN-EVT-002"], "confidence": "low"},
             ]}},
            {"sender": "specter", "recipient": "mnemos", "type": "task.progress",
             "payload": {"source_ids": ["SYN-ADV-001"], "relation_to_events": "not_established"}},
        ]
        mnemos_evidence = [
            {key: record[key] for key in ("id", "timestamp", "kind", "count", "window_minutes") if key in record}
            for record in dataset["events"] if record["id"] in {"SYN-EVT-001", "SYN-EVT-002"}
        ] + [{"id": "SYN-ADV-001", "record_type": "fictional_advisory"}]
        mnemos_request = InferenceRequest(
            system_prompt=MNEMOS_SYSTEM_PROMPT_V1,
            user_prompt=json.dumps({
                "dataset_id": dataset["dataset_id"], "evidence": mnemos_evidence,
                "previous_messages": prior_messages,
                "uncertainty_codes": [
                    "identity_missing", "expected_unknown", "intent_unknown", "cause_unknown",
                ],
            }, separators=(",", ":")),
            max_output_tokens=min(settings.llm_max_output_tokens, 512),
        )
        mnemos, mnemos_meta = await gateway.infer(
            mnemos_request, MnemosResponseV1, cloud_consent=True
        )
        validate_memory_entry(
            mnemos,
            available_evidence_ids={item["id"] for item in mnemos_evidence},
            prior_message_evidence_ids={"SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"},
            analyst_summary=analyst_result,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # No raw prompts, response bodies, auth data, or tracebacks are emitted.
        safe_error = str(exc) if isinstance(exc, ProviderRequestRejected) else type(exc).__name__
        print(
            f"Actual-schema diagnostics: FAIL mode={settings.groq_response_mode} "
            f"error_type={type(exc).__name__} detail={safe_error}"
        )
        return 1

    print(
        f"Actual-schema diagnostics: PASS mode={settings.groq_response_mode} "
        f"model={settings.groq_model} reasoning_effort={settings.groq_reasoning_effort} "
        f"analyst_ms={analyst_meta.latency_ms} analyst_tokens="
        f"{analyst_meta.usage.input_tokens}/{analyst_meta.usage.output_tokens} "
        f"mnemos_ms={mnemos_meta.latency_ms} mnemos_tokens="
        f"{mnemos_meta.usage.input_tokens}/{mnemos_meta.usage.output_tokens} "
        f"total_ms={round((perf_counter() - started) * 1000)} "
        "evidence_validation=PASS memory_provenance=PASS"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
