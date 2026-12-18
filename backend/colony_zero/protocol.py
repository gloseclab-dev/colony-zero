"""Typed inter-agent message envelope and size/recipient validation."""

import json
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MessageType(StrEnum):
    TASK_PROPOSE = "task.propose"
    TASK_ACCEPT = "task.accept"
    TASK_PROGRESS = "task.progress"
    TASK_RESULT = "task.result"
    TASK_FAIL = "task.fail"
    MEMORY_QUERY = "memory.query"
    MEMORY_STORE = "memory.store"
    APPROVAL_REQUEST = "approval.request"
    AGENT_STATUS = "agent.status"


class AgentMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID = Field(default_factory=uuid4)
    version: str = "1"
    type: MessageType
    sender: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_-]*$")
    recipient: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_-]*$")
    correlation_id: UUID
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict = Field(default_factory=dict)
    requires_approval: bool = False

    @field_validator("version")
    @classmethod
    def supported_version(cls, value: str) -> str:
        if value != "1":
            raise ValueError("Only message protocol version 1 is supported")
        return value

    @field_validator("created_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("created_at must include a timezone")
        return value

    @field_validator("payload")
    @classmethod
    def payload_is_bounded_json(cls, value: dict) -> dict:
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must be finite JSON data") from exc
        if len(encoded.encode("utf-8")) > 16_384:
            raise ValueError("message payload exceeds 16 KiB")
        return value


def validate_route(message: AgentMessage, registered_agents: set[str]) -> None:
    if message.sender not in registered_agents or message.recipient not in registered_agents:
        raise ValueError("Message sender and recipient must be registered agents")
    if message.sender == message.recipient:
        raise ValueError("Self-directed inter-agent messages are not allowed")
