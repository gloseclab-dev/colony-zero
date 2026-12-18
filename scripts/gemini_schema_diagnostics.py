"""One-shot authenticated Gemini ANALYST-schema validation.

Uses only the bundled fictional event fixture and reports status/metadata, never
prompts, outputs, provider bodies, or credential material.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from colony_zero.analyst import (  # noqa: E402
    ANALYST_SYSTEM_PROMPT_V1,
    AnalystEvidenceError,
    AnalystResponseV1,
    project_relevant_evidence,
    validate_analyst_evidence,
)
from colony_zero.llm.models import InferenceRequest  # noqa: E402
from colony_zero.llm.errors import InvalidProviderResponse  # noqa: E402
from colony_zero.llm.registry import build_llm_gateway  # noqa: E402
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

    fixture_path = ROOT / "config" / "datasets" / "synthetic_events.json"
    dataset = json.loads(fixture_path.read_text(encoding="utf-8"))
    evidence = project_relevant_evidence(dataset)
    request = InferenceRequest(
        system_prompt=ANALYST_SYSTEM_PROMPT_V1,
        user_prompt=json.dumps(
            {"dataset_id": dataset["dataset_id"], "synthetic_evidence": evidence},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        max_output_tokens=192,
    )
    gateway = build_llm_gateway(settings, provider_id="gemini")
    try:
        parsed, result = await gateway.infer(
            request, AnalystResponseV1, cloud_consent=settings.gemini_cloud_consent
        )
        validate_analyst_evidence(parsed, evidence)
    except InvalidProviderResponse as exc:
        # These structured attributes contain only sanitized field names and
        # allowlisted status/error identifiers; never print exception text.
        details = [f"stage={exc.stage or 'unknown'}", f"reason={exc.reason_code or 'unknown'}"]
        if exc.validation_fields:
            details.append("fields=" + ",".join(exc.validation_fields))
        if exc.literal_mismatches:
            details.append(
                "literal_mismatches=" + ",".join(
                    f"{field}[expected={expected};received={received}]"
                    for field, expected, received in exc.literal_mismatches
                )
            )
        if exc.provider_status:
            details.append(f"provider_status={exc.provider_status}")
        if exc.provider_error_code:
            details.append(f"provider_error_code={exc.provider_error_code}")
        if exc.json_position is not None:
            details.append(f"json_position={exc.json_position}")
        print("FAIL: ANALYST validation failed (InvalidProviderResponse; " + " ".join(details) + ").")
        return 1
    except AnalystEvidenceError:
        print("FAIL: ANALYST validation failed (stage=evidence_validation reason=evidence_rejected).")
        return 1
    except Exception as exc:
        # Other exception text may carry SDK transport detail; report class only.
        print(f"FAIL: ANALYST schema inference failed ({type(exc).__name__}; stage=provider_or_runtime).")
        return 1

    print(
        "PASS: ANALYST schema validated "
        f"provider={result.provider_id} model={result.model} "
        f"latency_ms={result.latency_ms} "
        f"input_tokens={result.usage.input_tokens} "
        f"output_tokens={result.usage.output_tokens} "
        f"evidence_references={len(parsed.findings)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
