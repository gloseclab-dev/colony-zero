"""One authenticated Gemini schema check for bundled synthetic telemetry."""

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
from colony_zero.sentinel import (  # noqa: E402
    SENTINEL_LITERAL_CONTRACT_V1,
    SENTINEL_SYSTEM_PROMPT_V1,
    SentinelResponseV1,
    project_synthetic_telemetry,
    render_sentinel_result,
)
from colony_zero.settings import Settings  # noqa: E402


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

    dataset = json.loads(
        (ROOT / "config" / "datasets" / "synthetic_events.json").read_text(encoding="utf-8")
    )
    telemetry = project_synthetic_telemetry(dataset)
    request = InferenceRequest(
        system_prompt=SENTINEL_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps(
            {"dataset_id": dataset["dataset_id"], "synthetic_telemetry": telemetry,
             "required_output_values": SENTINEL_LITERAL_CONTRACT_V1},
            ensure_ascii=False, separators=(",", ":"),
        ),
        max_output_tokens=192,
    )
    gateway = build_llm_gateway(settings, provider_id="gemini")
    try:
        parsed, result = await gateway.infer(
            request, SentinelResponseV1, cloud_consent=settings.gemini_cloud_consent
        )
    except InvalidProviderResponse as exc:
        details = [f"stage={exc.stage or 'unknown'}", f"reason={exc.reason_code or 'unknown'}"]
        if exc.validation_fields:
            details.append("fields=" + ",".join(exc.validation_fields))
        if exc.provider_status:
            details.append(f"provider_status={exc.provider_status}")
        if exc.provider_error_code:
            details.append(f"provider_error_code={exc.provider_error_code}")
        print("FAIL: SENTINEL schema rejected (" + " ".join(details) + ").")
        return 1
    except Exception as exc:
        print(f"FAIL: SENTINEL inference failed (type={type(exc).__name__}; stage=provider_inference).")
        return 1

    try:
        rendered = render_sentinel_result(
            parsed, telemetry, {"provider": result.provider_id, "model": result.model}
        )
    except Exception as exc:
        print(f"FAIL: SENTINEL evidence validation failed (type={type(exc).__name__}; stage=evidence_validation).")
        return 1

    print(
        "PASS: SENTINEL schema and evidence validated "
        f"provider={result.provider_id} model={result.model} latency_ms={result.latency_ms} "
        f"input_tokens={result.usage.input_tokens} output_tokens={result.usage.output_tokens} "
        f"observation_references={len(rendered['event_ids'])} "
        f"hypothesis={rendered['hypothesis']['code']} "
        f"uncertainty={rendered['hypothesis']['uncertainty_code']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
