"""Deterministic development responses; this module does not call an LLM."""

import hashlib

from colony_zero.agents import AgentDefinition


def mock_response(agent: AgentDefinition, request_text: str) -> dict[str, str]:
    digest = hashlib.sha256(f"{agent.id}\0{request_text}".encode("utf-8")).hexdigest()[:12]
    return {
        "agent_id": agent.id,
        "mode": "mock",
        "summary": f"{agent.name} received the request in deterministic mock mode.",
        "request_fingerprint": digest,
        "note": "No model inference or external activity was performed.",
    }
