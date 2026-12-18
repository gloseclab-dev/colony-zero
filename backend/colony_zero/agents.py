"""Load fixed agent identities and role-specific prompts from local configuration."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


EXPECTED_AGENTS = {"architect", "sentinel", "analyst", "specter", "mnemos"}


@dataclass(frozen=True, slots=True)
class AgentDefinition:
    id: str
    name: str
    role: str
    system_prompt: str
    personality: dict[str, Any]


def load_agent_definitions(path: Path) -> dict[str, AgentDefinition]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if set(raw) != EXPECTED_AGENTS:
        raise ValueError("Agent configuration must define exactly the five COLONY ZERO agents")
    definitions: dict[str, AgentDefinition] = {}
    for agent_id, config in raw.items():
        prompt = config.get("system_prompt", "").strip()
        if not prompt:
            raise ValueError(f"Agent {agent_id} is missing its role-specific system prompt")
        definitions[agent_id] = AgentDefinition(
            id=agent_id,
            name=config["name"],
            role=config["role"],
            system_prompt=prompt,
            personality=config.get("personality", {}),
        )
    return definitions
