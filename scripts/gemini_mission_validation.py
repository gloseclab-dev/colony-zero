"""Run one consent-gated Gemini five-agent mission in a disposable SQLite DB."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Callable

from colony_zero.runtime import Runtime
from colony_zero.settings import Settings


async def run_mission(runtime: Runtime, model: str) -> tuple[dict, bool]:
    started = perf_counter()
    submitted = await runtime.submit_task(title="Gemini synthetic five-agent defensive mission")
    async with asyncio.timeout(runtime.task_deadline_seconds + 5):
        while True:
            task = runtime.get_task(submitted["id"])
            if task and task["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            await asyncio.sleep(0.05)

    total_seconds = round(perf_counter() - started, 3)
    events = runtime.events.history(limit=200, task_id=submitted["id"])
    inference = [event for event in events if event["type"] == "llm.inference"]
    failed_inference = next(
        (event for event in inference if event["payload"].get("status") in {"failed", "rejected"}),
        None,
    )
    task_failure = next((event for event in events if event["type"] == "task.failed"), None)
    forbidden_event_types = {"external.activity", "network.request", "shell.execute", "external.modify"}
    no_external_events = not any(event["type"] in forbidden_event_types for event in events)
    forbidden_capabilities = (
        "network.arbitrary", "shell.execute", "filesystem.arbitrary", "external.modify",
        "unlisted.capability",
    )
    base_capabilities = {
        "task.execute", "message.send", "dataset.read.synthetic", "world.update",
        "memory.read", "memory.collective.read",
    }
    expected_capabilities = {
        agent_id: base_capabilities | ({"memory.write", "memory.publish.request"} if agent_id == "mnemos" else set())
        for agent_id in runtime.agents
    }
    permissions_default_denied = all(
        not runtime.policy.allows(agent_id, capability)
        for agent_id in runtime.agents
        for capability in forbidden_capabilities
    ) and all(runtime.policy.allowed.get(agent_id, set()) == capabilities
              for agent_id, capabilities in expected_capabilities.items())
    messages = runtime.list_messages(limit=10, correlation_id=submitted["id"])
    memories = runtime.list_memories(agent_id="mnemos", source_ref="synthetic.demo.v1")
    result = task.get("result")
    summaries = result.get("summaries", {}) if isinstance(result, dict) else {}
    source_ids = []
    memory_content = {}
    if len(memories) == 1:
        content = memories[0].get("content")
        memory_content = content if isinstance(content, dict) else {}
        source_ids = memory_content.get("source_ids", [])

    expected_senders = ["architect", "sentinel", "analyst", "specter", "mnemos"]
    expected_routes = [
        ("architect", "sentinel"), ("sentinel", "analyst"),
        ("analyst", "specter"), ("specter", "mnemos"),
        ("mnemos", "architect"),
    ]
    inference_order = [
        "sentinel", "sentinel", "analyst", "analyst", "specter", "specter", "mnemos", "mnemos",
        "architect", "architect",
    ]
    expected_agent_calls = ["sentinel", "analyst", "specter", "mnemos", "architect"]
    expected_statuses = ["started", "success"] * 5
    event_sequences = [event.get("sequence") for event in inference]
    lifecycle_valid = (
        len(inference) == 10
        and [event.get("agent_id") for event in inference] == inference_order
        and [event["payload"].get("status") for event in inference] == expected_statuses
        and all(isinstance(seq, int) for seq in event_sequences)
        and event_sequences == sorted(set(event_sequences))
        and all(event["payload"].get("provider") == "gemini" for event in inference)
        and all(event["payload"].get("model") == model for event in inference)
    )
    call_counts = Counter(
        event.get("agent_id") for event in inference
        if event.get("payload", {}).get("status") == "started"
    )
    successful_agents = [
        event.get("agent_id") for event in inference
        if event.get("payload", {}).get("status") == "success"
    ]
    sequential_calls_valid = (
        lifecycle_valid
        and call_counts == Counter({agent_id: 1 for agent_id in expected_agent_calls})
        and successful_agents == expected_agent_calls
    )

    agent_inference: dict[str, dict] = {}
    metrics_valid = lifecycle_valid
    for agent_id in ("sentinel", "analyst", "specter", "mnemos", "architect"):
        summary_metadata = summaries.get(agent_id, {}).get("inference", {})
        success_events = [
            event for event in inference
            if event.get("agent_id") == agent_id and event["payload"].get("status") == "success"
        ]
        event_metadata = success_events[0]["payload"] if len(success_events) == 1 else {}
        # Failed tasks have no final task.result. Keep already completed inference
        # measurements from persistent success events instead of replacing them with null.
        metadata = event_metadata or summary_metadata
        telemetry = {key: metadata.get(key) for key in ("latency_ms", "input_tokens", "output_tokens")}
        attempts = metadata.get("attempts", [])
        attempt_count = metadata.get("attempt_count", 1 if success_events else 0)
        retry_count = metadata.get("retry_count", max(0, attempt_count - 1))
        agent_inference[agent_id] = {
            "provider": metadata.get("provider"),
            "model": metadata.get("model"),
            **telemetry,
            "attempt_count": attempt_count,
            "retry_count": retry_count,
            "attempts": attempts,
            "usage_complete": metadata.get("usage_complete", False),
        }
        telemetry_valid = all(
            isinstance(telemetry[key], int) and not isinstance(telemetry[key], bool) and telemetry[key] >= 0
            for key in ("latency_ms", "input_tokens", "output_tokens")
        )
        if success_events:
            metrics_valid = metrics_valid and telemetry_valid and all(
                metadata.get(key) == event_metadata.get(key)
                for key in ("provider", "model", "latency_ms", "input_tokens", "output_tokens")
            ) and attempt_count in {1, 2} and retry_count == attempt_count - 1 \
                and len(attempts) == attempt_count and all(
                    item.get("status") == "success" if index == attempt_count - 1
                    else item.get("status") in {"malformed", "incomplete"}
                    for index, item in enumerate(attempts)
                )
        else:
            metrics_valid = False

    successful_payloads = [
        event["payload"] for event in inference if event["payload"].get("status") == "success"
    ]

    def total_known_metric(field: str) -> int:
        return sum(
            payload[field] for payload in successful_payloads
            if isinstance(payload.get(field), int) and not isinstance(payload.get(field), bool)
        )

    token_metrics_complete = all(
        isinstance(payload.get(field), int) and not isinstance(payload.get(field), bool)
        for payload in successful_payloads
        for field in ("input_tokens", "output_tokens")
    ) and all(payload.get("usage_complete") is True for payload in successful_payloads) \
        and len(successful_payloads) == len(expected_agent_calls)
    total_input_tokens = total_known_metric("input_tokens")
    total_output_tokens = total_known_metric("output_tokens")
    total_inference_latency_ms = total_known_metric("latency_ms")
    terminal_inference_events = [
        event["payload"] for event in inference
        if event.get("payload", {}).get("status") in {"success", "failed", "rejected", "cancelled"}
    ]
    physical_provider_attempts = sum(
        payload.get("attempt_count", 1) for payload in terminal_inference_events
        if isinstance(payload.get("attempt_count", 1), int)
    )
    total_retry_count = sum(
        payload.get("retry_count", 0) for payload in terminal_inference_events
        if isinstance(payload.get("retry_count", 0), int)
    )

    analyst = summaries.get("analyst", {})
    analyst_findings = analyst.get("findings", [])
    expected_finding_evidence = {
        "failure_burst_observed": {"SYN-EVT-001"},
        "success_followed": {"SYN-EVT-001", "SYN-EVT-002"},
        "cause_not_established": {"SYN-EVT-001", "SYN-EVT-002"},
    }
    analyst_evidence_valid = (
        {finding.get("code") for finding in analyst_findings} == set(expected_finding_evidence)
        and all(set(finding.get("evidence_ids", [])) == expected_finding_evidence.get(finding.get("code"))
                for finding in analyst_findings)
        and set(analyst.get("evidence_ids", [])) == {"SYN-EVT-001", "SYN-EVT-002"}
    )
    expected_unknowns = {
        "Identity context is unavailable in the supplied fixture.",
        "Whether the later success was expected is unknown.",
        "User intent is unknown.",
        "The supplied evidence does not establish a cause.",
    }
    analyst_uncertainty_valid = set(analyst.get("unknowns", [])) == expected_unknowns

    sentinel = summaries.get("sentinel", {})
    sentinel_observations = sentinel.get("observations", [])
    sentinel_uncertainty_valid = (
        sentinel.get("schema_version") == "sentinel.v1"
        and sentinel.get("event_ids") == ["SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003"]
        and [item.get("code") for item in sentinel_observations]
        == ["authentication_failure_burst_observed", "success_after_failure_burst_observed",
            "outbound_policy_blocks_observed"]
        and [item.get("evidence_ids") for item in sentinel_observations]
        == [["SYN-EVT-001"], ["SYN-EVT-001", "SYN-EVT-002"], ["SYN-EVT-003"]]
        and sentinel.get("hypothesis", {}).get("code") == "cause_unestablished"
        and sentinel.get("hypothesis", {}).get("uncertainty_code") == "identity_intent_cause_unknown"
        and sentinel.get("hypothesis", {}).get("confidence") == "low"
    )

    specter = summaries.get("specter", {})
    specter_uncertainty_valid = (
        specter.get("schema_version") == "specter.v1"
        and specter.get("advisory_id") == "SYN-ADV-001"
        and specter.get("source_ids") == ["SYN-ADV-001"]
        and specter.get("finding_code") == "configuration_review_recommended"
        and specter.get("uncertainty_code") == "event_relationship_unestablished"
        and specter.get("evidence_sufficiency") == "insufficient_for_event_attribution"
        and specter.get("confidence") == "low"
        and "does not establish a relationship" in specter.get("uncertainty", "")
    )
    mnemos = summaries.get("mnemos", {})
    mnemos_provenance_valid = (
        mnemos.get("schema_version") == "mnemos.v1"
        and mnemos.get("source_ids") == ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]
        and mnemos.get("memory_id") == result.get("memory_id")
    )
    architect = summaries.get("architect", {})
    architect_synthesis_valid = (
        architect.get("schema_version") == "architect.v1"
        and architect.get("summary_code") == "fictional_defensive_review_unattributed"
        and architect.get("evidence_ids") == [
            "SYN-EVT-001", "SYN-EVT-002", "SYN-EVT-003", "SYN-ADV-001",
        ]
        and architect.get("uncertainty_code") == "cause_and_advisory_relationship_unestablished"
        and architect.get("uncertainty") == (
            "The evidence does not establish identity, intent, cause, or a relationship between the advisory and telemetry."
        )
        and architect.get("confidence") == "low"
        and architect.get("action_boundary") == "no_external_action"
        and isinstance(architect.get("recommendations"), list)
        and len(architect["recommendations"]) == 2
        and result.get("mission_synthesis") == architect
        and result.get("conclusion") == architect.get("summary")
    )
    memory_valid = (
        len(memories) == 1
        and memories[0].get("source_ref") == "synthetic.demo.v1"
        and source_ids == ["SYN-EVT-001", "SYN-EVT-002", "SYN-ADV-001"]
        and memory_content.get("source_ref") == "synthetic.demo.v1"
        and memory_content.get("source_ids") == source_ids
        and memory_content.get("confidence") == "low"
        and set(memory_content.get("uncertainties", [])) == expected_unknowns
        and {finding.get("code") for finding in memory_content.get("analyst_findings", [])}
        == set(expected_finding_evidence)
    )
    valid = bool(
        task["status"] == "COMPLETED"
        and result
        and result.get("dataset_id") == "synthetic.demo.v1"
        and result.get("agent_order") == expected_senders
        and result.get("external_activity") is False
        and no_external_events
        and permissions_default_denied
        and lifecycle_valid
        and sequential_calls_valid
        and metrics_valid
        and token_metrics_complete
        and analyst_evidence_valid
        and analyst_uncertainty_valid
        and sentinel_uncertainty_valid
        and specter_uncertainty_valid
        and mnemos_provenance_valid
        and architect_synthesis_valid
        and memory_valid
        and len(messages) == 5
        and [message["sender_id"] for message in messages] == expected_senders
        and [(message["sender_id"], message["recipient_id"]) for message in messages] == expected_routes
    )

    return {
        "status": "PASS" if valid else "FAIL",
        "provider": "gemini",
        "model": model,
        "dataset_id": "synthetic.demo.v1",
        "mission_duration_seconds": total_seconds,
        "inference_calls": len(successful_agents),
        "failed_logical_inferences": sum(
            payload.get("status") in {"failed", "rejected", "cancelled"}
            for payload in terminal_inference_events
        ),
        "inference_call_counts": {agent_id: call_counts.get(agent_id, 0) for agent_id in expected_agent_calls},
        "sequential_calls_validated": sequential_calls_valid,
        "total_inference_latency_ms": total_inference_latency_ms,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_tokens": total_input_tokens + total_output_tokens,
        "token_metrics_complete": token_metrics_complete,
        "task_failure": task_failure["payload"] if task_failure else None,
        "failed_inference": ({
            "agent_id": failed_inference.get("agent_id"),
            "status": failed_inference["payload"].get("status"),
            "failure_type": failed_inference["payload"].get("failure_type"),
            "failure_stage": failed_inference["payload"].get("failure_stage"),
            "failure_reason": failed_inference["payload"].get("failure_reason"),
            "validation_fields": failed_inference["payload"].get("validation_fields", []),
            "attempt_count": failed_inference["payload"].get("attempt_count", 0),
            "retry_count": failed_inference["payload"].get("retry_count", 0),
            "attempts": failed_inference["payload"].get("attempts", []),
            "attempt_usage": failed_inference["payload"].get("attempt_usage", {}),
        } if failed_inference else None),
        "agent_inference": agent_inference,
        "physical_provider_attempts": physical_provider_attempts,
        "retry_count": total_retry_count,
        "retry_count_by_agent": {key: value["retry_count"] for key, value in agent_inference.items()},
        "messages_persisted": len(messages),
        "inference_lifecycle_events": len(inference),
        "inference_order": expected_agent_calls if sequential_calls_valid else [
            event.get("agent_id") for event in inference if event.get("payload", {}).get("status") == "started"
        ],
        "memory_persisted": len(memories) == 1,
        "memory_source_references": source_ids,
        "analyst_evidence_validated": analyst_evidence_valid,
        "uncertainty_validation": {
            "sentinel": sentinel_uncertainty_valid,
            "analyst": analyst_uncertainty_valid,
            "specter": specter_uncertainty_valid,
            "mnemos_memory": memory_valid and set(memory_content.get("uncertainties", [])) == expected_unknowns,
            "architect": architect_synthesis_valid,
        },
        "per_agent_metrics_validated": metrics_valid,
        "ordered_lifecycle_validated": lifecycle_valid,
        "sequential_calls_validated": sequential_calls_valid,
        "memory_provenance_validated": mnemos_provenance_valid and memory_valid,
        "architect_synthesis_validated": architect_synthesis_valid,
        "mission_result_validated": valid,
        "permissions_default_denied": permissions_default_denied,
        "external_activity_events": 0 if no_external_events else None,
        "unauthorized_external_agent_activity": False if valid else None,
    }, valid


async def run_isolated_mission(
    settings: Settings,
    *,
    runtime_factory: Callable[[Settings], Runtime] | None = None,
    temporary_directory_factory=None,
) -> tuple[dict, int]:
    """Shutdown the runtime before temporary SQLite cleanup; preserve primary errors."""
    runtime_factory = runtime_factory or Runtime
    temporary_directory_factory = temporary_directory_factory or tempfile.TemporaryDirectory
    temporary_directory = temporary_directory_factory(prefix="colony-zero-gemini-mission-")
    runtime = None
    report: dict | None = None
    valid = False
    primary_error: BaseException | None = None
    cleanup_errors: list[tuple[str, BaseException]] = []

    try:
        isolated_settings = settings.model_copy(
            update={"database_path": Path(temporary_directory.name) / "validation.sqlite3"}
        )
        runtime = runtime_factory(isolated_settings)
        await runtime.start()
        report, valid = await run_mission(runtime, settings.gemini_model)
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
            primary_error.add_note(f"Additional {resource} failure: {type(cleanup_error).__name__}")
        raise primary_error.with_traceback(primary_error.__traceback__)
    if report is None:
        raise RuntimeError("Gemini mission ended without a result report")
    report["cleanup_passed"] = not cleanup_errors
    if cleanup_errors:
        report["status"] = "FAIL"
        report["cleanup_errors"] = [
            {"resource": resource, "error_type": type(error).__name__}
            for resource, error in cleanup_errors
        ]
    return report, 0 if valid and not cleanup_errors else 1


async def run() -> int:
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        print("GEMINI_API_KEY is not available to this Python process; no request sent.")
        return 2
    settings = Settings()
    if settings.mode != "gemini":
        print("Refusing mission: COLONY_MODE must explicitly be gemini.")
        return 2
    if settings.llm_local_only:
        print("Refusing mission: COLONY_LLM_LOCAL_ONLY must explicitly be false.")
        return 2
    if not settings.gemini_cloud_consent:
        print("Refusing mission: COLONY_GEMINI_CLOUD_CONSENT must explicitly be true.")
        return 2
    if settings.gemini_model != "gemini-3.5-flash-lite":
        print("Refusing mission: COLONY_GEMINI_MODEL must explicitly be gemini-3.5-flash-lite.")
        return 2

    try:
        report, exit_code = await run_isolated_mission(settings)
    except Exception as exc:
        # Provider exceptions are sanitized by the gateway; never echo their text.
        print(f"Gemini isolated mission failed (type={type(exc).__name__}); temporary DB cleanup was attempted.")
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
