"""Run three isolated, synthetic Groq API diagnostics without printing content."""

from __future__ import annotations

import asyncio
import os
from time import perf_counter

from pydantic import BaseModel, ConfigDict

from colony_zero.llm.models import InferenceRequest
from colony_zero.llm.registry import build_llm_gateway
from colony_zero.settings import Settings


class TextProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class JsonProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    fictional_count: int


def probe_request() -> InferenceRequest:
    return InferenceRequest(
        system_prompt=(
            "This is an isolated fictional API diagnostic. Follow only the requested output format. "
            "Use no tools, outside information, or real-world facts."
        ),
        user_prompt=(
            "Synthetic record: an imaginary test counter has value 7. Reply concisely that this is "
            "a fictional diagnostic. For JSON use status=ok and fictional_count=7."
        ),
        max_output_tokens=512,
    )


async def run_probe(name: str, mode: str) -> bool:
    settings = Settings(
        _env_file=None,
        llm_local_only=False,
        llm_request_budget=1,
        llm_max_output_tokens=512,
        groq_response_mode=mode if mode != "text" else "json_schema",
    )
    gateway = build_llm_gateway(settings, provider_id="groq")
    started = perf_counter()
    try:
        if mode == "text":
            _, metadata = await gateway.infer_text(probe_request(), TextProbe, cloud_consent=True)
        else:
            _, metadata = await gateway.infer(probe_request(), JsonProbe, cloud_consent=True)
    except Exception as exc:
        # Provider exception messages are sanitized; never print payloads or tracebacks.
        print(f"{name}: FAIL ({type(exc).__name__}: {exc})")
        return False
    elapsed_ms = round((perf_counter() - started) * 1000)
    usage = metadata.usage
    print(
        f"{name}: PASS provider={metadata.provider_id} model={metadata.model} "
        f"latency_ms={metadata.latency_ms or elapsed_ms} input_tokens={usage.input_tokens} "
        f"output_tokens={usage.output_tokens} mode={mode}"
    )
    return True


async def main() -> int:
    if not os.environ.get("GROQ_API_KEY", "").strip():
        print("GROQ_API_KEY is not available to this Python process; no requests sent.")
        return 2
    # Separate gateway/request budget per probe. There is no retry or mode fallback.
    checks = [
        await run_probe("Basic text completion", "text"),
        await run_probe("JSON Object Mode", "json_object"),
        await run_probe("Strict JSON Schema Mode", "json_schema"),
    ]
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
