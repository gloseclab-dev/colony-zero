# System architecture

COLONY ZERO is a local-first research prototype for five-agent defensive reviews of a bundled fictional dataset. Mock is the default. The optional 3D laboratory is a frontend projection of runtime data. Public release remains NO-GO pending the findings in the [release status](RELEASE_STATUS.md).

## Components

| Component | Responsibility |
| --- | --- |
| FastAPI | Loopback HTTP and WebSocket endpoints, request validation and local access guards |
| Runtime | Bounded task queue, deterministic stage order, lifecycle transitions, cancellation and recovery |
| Policy | Default-deny capability checks against `config/policy.json` |
| LLM gateway | Provider selection, serialization, budgets, timeouts and structured validation |
| SQLite | Tasks, agent queues, messages, events, world state and governed memory |
| React dashboard | REST snapshots, one WebSocket, inspection and operator controls |
| Optional lab | Lazy-loaded R3F scene, camera, interaction and read-only replay |

## Data flow

```mermaid
flowchart TD
    UI["React dashboard and optional lab"]
    API["FastAPI local API"]
    RT["Runtime and policy"]
    DB["SQLite"]
    GW["Shared LLM gateway"]
    P["Mock / Ollama / opt-in cloud"]
    UI -->|REST| API
    API --> RT
    RT --> DB
    RT --> GW
    GW --> P
    RT -->|persisted events| API
    API -->|WebSocket| UI
```

A submission selects the bundled `synthetic.demo.v1` dataset. The scheduler executes stages sequentially, validates outputs and persists messages and lifecycle events. MNEMOS writes validated memory through application logic. The final synthesis and result are persisted with the task. The event bus persists events before distributing them to bounded subscriber queues. REST history permits recovery when a live subscriber misses events.

## Technology choices

Python 3.13, FastAPI and Pydantic provide typed boundaries and async I/O. SQLite keeps persistence local and uses versioned migrations. React, TypeScript and Vite provide the control surface. Three.js, React Three Fiber and Drei render the optional laboratory. The shared gateway serializes inference to limit resource use. Provider adapters are explicit and never selected as automatic fallbacks.

## Operational boundaries

The default backend and frontend bind to loopback ports 8000 and 5173. Host, Origin and peer checks limit browser access. Operator reads, controls and WebSockets additionally require a bearer token. The reviewer token protects governance routes without establishing Windows identity. See [API reference](API_REFERENCE.md) and [memory system](MEMORY_SYSTEM.md).

The M05 unintended database-write incident remains unresolved. M06 sustained performance acceptance remains NO-GO. Neither the scene nor its short samples establish target-device certification. See the [release status](RELEASE_STATUS.md) and [release status](RELEASE_STATUS.md).
