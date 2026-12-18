# Agent runtime

## Identities and capabilities

Definitions, personalities and visual accents are loaded from `config/agents.json`. `config/policy.json` supplies explicit capabilities. Unlisted capabilities are denied, including shell execution, arbitrary filesystem access, arbitrary network access and external modification.

| Agent | Responsibility |
| --- | --- |
| ARCHITECT | Plans the deterministic workflow and produces one final synthesis from validated outputs |
| SENTINEL | Reviews fictional telemetry, separating observations from hypotheses |
| ANALYST | Evaluates evidence and preserves uncertainty |
| SPECTER | Reviews the supplied fictional advisory and limits attribution |
| MNEMOS | Validates prior messages and creates provenance-linked memory through application logic |

## Mission order

```mermaid
sequenceDiagram
    participant R as Runtime
    participant A as ARCHITECT
    participant S as SENTINEL
    participant N as ANALYST
    participant P as SPECTER
    participant M as MNEMOS
    R->>A: Start deterministic plan
    A->>S: task.propose
    S->>N: task.progress
    N->>P: task.progress
    P->>M: task.progress
    M->>A: task.result
    R->>A: Final validated synthesis
    R->>R: Persist completed result
```

The arrows represent five persisted inter-agent messages. The final ARCHITECT inference is a separate runtime stage, not a sixth message. Each agent's output is projected and validated for the next stage. The runtime, not the model, controls sequencing and permissions.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> REGISTERED
    REGISTERED --> IDLE
    IDLE --> CLAIMING
    CLAIMING --> RUNNING
    RUNNING --> IDLE
    IDLE --> PAUSED
    PAUSED --> IDLE
    RUNNING --> WAITING_LLM
    WAITING_LLM --> RUNNING
```

This diagram shows the common path. `lifecycle.py` defines the full transition maps, including approval, retry delay, stopping and failure states. Invalid transitions raise an error. Pausing requires an idle agent and no queued or running task. Task states are QUEUED, RUNNING, COMPLETED, FAILED and CANCELLED. Completed and cancelled tasks are terminal in the transition map.

## Scheduling and recovery

The runtime uses a bounded asyncio queue and one worker. Submission permits only `synthetic.demo.v1` and rejects unavailable agents. Running work is bounded by a mission deadline and provider timeouts. Cloud and Ollama deadlines account for sequential inference calls, including possible Gemini retries. Cancellation removes queued work or cancels the active coroutine and resets busy agents.

On startup, interrupted RUNNING tasks are requeued and busy agent states reset. Queued tasks are refilled from SQLite. Shutdown stops the worker and makes active work recoverable. Recovery is not a guarantee of exactly-once provider requests.

## Communication

`AgentMessage` in `protocol.py` carries UUID id, version `1`, type, sender, recipient, correlation_id, timezone-aware created_at, JSON payload and requires_approval. Payloads are limited to 16 KiB. Routes must use distinct registered agents. The scenario uses task.propose, task.progress and task.result; the protocol also defines task.accept, task.fail, memory.query, memory.store, approval.request and agent.status.

Messages are persisted before `message.created` events. Task IDs provide correlation. Lifecycle events and inference telemetry are separate records. See [API reference](API_REFERENCE.md) for transport and [memory](MEMORY_SYSTEM.md) for publication boundaries.
