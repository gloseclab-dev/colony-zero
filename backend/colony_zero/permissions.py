"""Default-deny capability checks loaded from policy configuration."""

import json
from pathlib import Path


class PermissionDenied(PermissionError):
    pass


class Policy:
    def __init__(self, path: Path):
        config = json.loads(path.read_text(encoding="utf-8"))
        self.allowed: dict[str, set[str]] = {
            agent_id: set(capabilities)
            for agent_id, capabilities in config.get("agents", {}).items()
        }
        self.denied = set(config.get("denied_capabilities", []))

    def allows(self, agent_id: str, action: str) -> bool:
        return action not in self.denied and action in self.allowed.get(agent_id, set())

    def require(self, agent_id: str, action: str) -> None:
        if not self.allows(agent_id, action):
            raise PermissionDenied(f"Agent {agent_id!r} is not allowed to perform {action!r}")
