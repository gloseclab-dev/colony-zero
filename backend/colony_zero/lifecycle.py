"""Validated state machines for agents and tasks."""

from enum import StrEnum


class AgentState(StrEnum):
    REGISTERED = "REGISTERED"
    IDLE = "IDLE"
    CLAIMING = "CLAIMING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_LLM = "WAITING_LLM"
    RETRY_DELAY = "RETRY_DELAY"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


class TaskState(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


AGENT_TRANSITIONS: dict[AgentState, set[AgentState]] = {
    AgentState.REGISTERED: {AgentState.IDLE, AgentState.STOPPED},
    AgentState.IDLE: {AgentState.CLAIMING, AgentState.PAUSED, AgentState.STOPPING, AgentState.FAILED},
    AgentState.CLAIMING: {AgentState.RUNNING, AgentState.IDLE, AgentState.PAUSED, AgentState.FAILED},
    AgentState.RUNNING: {
        AgentState.IDLE, AgentState.WAITING_APPROVAL, AgentState.WAITING_LLM,
        AgentState.RETRY_DELAY, AgentState.PAUSED, AgentState.STOPPING, AgentState.FAILED,
    },
    AgentState.WAITING_APPROVAL: {AgentState.RUNNING, AgentState.PAUSED, AgentState.FAILED},
    AgentState.WAITING_LLM: {AgentState.RUNNING, AgentState.RETRY_DELAY, AgentState.PAUSED, AgentState.FAILED},
    AgentState.RETRY_DELAY: {AgentState.RUNNING, AgentState.PAUSED, AgentState.FAILED},
    AgentState.PAUSED: {AgentState.IDLE, AgentState.STOPPING, AgentState.STOPPED},
    AgentState.STOPPING: {AgentState.STOPPED, AgentState.IDLE},
    AgentState.STOPPED: {AgentState.IDLE},
    AgentState.FAILED: {AgentState.IDLE, AgentState.STOPPED},
}

TASK_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.QUEUED: {TaskState.RUNNING, TaskState.CANCELLED},
    TaskState.RUNNING: {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED, TaskState.QUEUED},
    TaskState.COMPLETED: set(),
    TaskState.FAILED: {TaskState.QUEUED},
    TaskState.CANCELLED: set(),
}


class InvalidTransition(ValueError):
    """Raised when a state change is not permitted by the lifecycle graph."""


def transition_agent(current: str | AgentState, target: str | AgentState) -> AgentState:
    old, new = AgentState(current), AgentState(target)
    if new not in AGENT_TRANSITIONS[old]:
        raise InvalidTransition(f"Agent transition {old.value} -> {new.value} is not allowed")
    return new


def transition_task(current: str | TaskState, target: str | TaskState) -> TaskState:
    old, new = TaskState(current), TaskState(target)
    if new not in TASK_TRANSITIONS[old]:
        raise InvalidTransition(f"Task transition {old.value} -> {new.value} is not allowed")
    return new
