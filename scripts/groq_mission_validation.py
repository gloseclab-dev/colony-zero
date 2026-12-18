"""Run one consent-gated Groq mission using only the bundled synthetic fixture."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Callable

from colony_zero.runtime import Runtime
from colony_zero.settings import Settings


OLLAMA_REFERENCE_SECONDS = {
    "analyst": 64.714,
    "mnemos": 134.297,
    "total_mission": 200.892,
}


async def run_mission(runtime: Runtime, model: str) -> tuple[dict, bool]:
    started = perf_counter()
    submitted = await runtime.submit_task(title="Groq synthetic five-agent defensive mission")
    async with asyncio.timeout(runtime.task_deadline_seconds + 5):
        while True:
            task = runtime.get_task(submitted["id"])
            if task and task["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            await asyncio.sleep(0.05)

    total_seconds = round(perf_counter() - started, 3)
    events = runtime.events.history(limit=200, task_id=submitted["id"])
    inference = [event for event in events if event["type"] == "llm.inference"]
    messages = runtime.list_messages(limit=10, correlation_id=submitted["id"])
    memories = runtime.list_memories(agent_id="mnemos", source_ref="synthetic.demo.v1")
    result = task["result"]

    valid = (
        task["status"] == "COMPLETED"
        and result is not None
        and result.get("dataset_id") == "synthetic.demo.v1"
        and result.get("agent_order") == ["architect", "sentinel", "analyst", "specter", "mnemos"]
        and len(messages) == 5
        and [message["sender_id"] for message in messages]
        == ["architect", "sentinel", "analyst", "specter", "mnemos"]
        and [event.get("agent_id") for event in inference]
        == ["sentinel", "sentinel", "analyst", "analyst", "specter", "specter", "mnemos", "mnemos",
            "architect", "architect"]
        and all(event["payload"].get("provider") == "groq" for event in inference)
        and all(
            event["payload"].get("status") == expected
            for event, expected in zip(
                inference,
                ("started", "success", "started", "success", "started", "success", "started", "success",
                 "started", "success"),
                strict=True,
            )
        )
        and len(memories) == 1
        and memories[0].get("source_ref") == "synthetic.demo.v1"
        and result.get("summaries", {}).get("analyst", {}).get("inference", {}).get("model") == model
        and result.get("summaries", {}).get("mnemos", {}).get("inference", {}).get("model") == model
        and result.get("summaries", {}).get("specter", {}).get("inference", {}).get("model") == model
        and result.get("summaries", {}).get("sentinel", {}).get("inference", {}).get("model") == model
        and result.get("summaries", {}).get("architect", {}).get("inference", {}).get("model") == model
        and result.get("mission_synthesis", {}).get("schema_version") == "architect.v1"
    )

    summaries = result.get("summaries", {}) if result else {}
    report = {
        "status": "PASS" if valid else task["status"],
        "provider": "groq",
        "model": model,
        "reasoning_effort": runtime.settings.groq_reasoning_effort,
        "response_mode": runtime.settings.groq_response_mode,
        "dataset_id": "synthetic.demo.v1",
        "mission_duration_seconds": total_seconds,
        "agent_inference": {
            agent_id: summaries.get(agent_id, {}).get("inference", {})
            for agent_id in ("sentinel", "analyst", "specter", "mnemos", "architect")
        },
        "messages_persisted": len(messages),
        "inference_events": len(inference),
        "memory_persisted": len(memories) == 1,
        "ollama_reference_seconds": OLLAMA_REFERENCE_SECONDS,
        "mission_result_validated": bool(valid),
        "external_activity": False if valid else None,
    }
    return report, valid


async def run_isolated_mission(
    settings: Settings,
    *,
    runtime_factory: Callable[[Settings], Runtime] | None = None,
    temporary_directory_factory=None,
) -> tuple[dict, int]:
    """Run a mission with explicit shutdown before deleting its temporary DB.

    Cleanup failures are surfaced in the returned report and nonzero exit code.
    If mission execution raises, that original exception remains primary and any
    shutdown/deletion failures are attached as safe exception notes.
    """
    runtime_factory = runtime_factory or Runtime
    temporary_directory_factory = temporary_directory_factory or tempfile.TemporaryDirectory
    temporary_directory = temporary_directory_factory(prefix="colony-zero-groq-mission-")
    runtime = None
    report: dict | None = None
    valid = False
    primary_error: BaseException | None = None
    cleanup_errors: list[tuple[str, BaseException]] = []

    try:
        runtime_settings = settings.model_copy(
            update={"database_path": Path(temporary_directory.name) / "validation.sqlite3"}
        )
        runtime = runtime_factory(runtime_settings)
        await runtime.start()
        report, valid = await run_mission(runtime, settings.groq_model)
    except BaseException as exc:
        primary_error = exc
    finally:
        if runtime is not None:
            try:
                await runtime.stop()
            except BaseException as exc:
                cleanup_errors.append(("runtime_shutdown", exc))
        try:
            temporary_directory.cleanup()
        except BaseException as exc:
            cleanup_errors.append(("temporary_database_cleanup", exc))

    if primary_error is not None:
        for resource, cleanup_error in cleanup_errors:
            primary_error.add_note(
                f"Additional {resource} failure: {type(cleanup_error).__name__}"
            )
        raise primary_error.with_traceback(primary_error.__traceback__)

    if report is None:
        raise RuntimeError("Groq mission ended without a result report")
    report["cleanup_passed"] = not cleanup_errors
    if cleanup_errors:
        report["cleanup_errors"] = [
            {"resource": resource, "error_type": type(error).__name__}
            for resource, error in cleanup_errors
        ]
    return report, 0 if valid and not cleanup_errors else 1


async def run() -> int:
    if not os.environ.get("GROQ_API_KEY", "").strip():
        print("GROQ_API_KEY is not available to this Python process; no request sent.")
        return 2

    settings = Settings()
    if settings.mode != "groq":
        print("Refusing mission: COLONY_MODE must explicitly be groq.")
        return 2
    if settings.llm_local_only:
        print("Refusing mission: COLONY_LLM_LOCAL_ONLY must explicitly be false.")
        return 2
    if not settings.groq_cloud_consent:
        print("Refusing mission: COLONY_GROQ_CLOUD_CONSENT must explicitly be true.")
        return 2
    if settings.groq_response_mode not in {"json_schema", "json_object"}:
        print("Refusing mission: COLONY_GROQ_RESPONSE_MODE must explicitly select json_schema or json_object.")
        return 2
    if settings.groq_model != "openai/gpt-oss-20b":
        print("Refusing mission: COLONY_GROQ_MODEL must explicitly be openai/gpt-oss-20b.")
        return 2
    if settings.groq_reasoning_effort != "low":
        print("Refusing mission: COLONY_GROQ_REASONING_EFFORT must explicitly be low.")
        return 2

    report, exit_code = await run_isolated_mission(settings)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
