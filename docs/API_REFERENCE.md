# Local API reference

## Access and errors

The default base URL is `http://127.0.0.1:8000`. Bind only to loopback. HTTP and WebSocket requests are checked for loopback peers and valid Host headers. If an Origin is present it must match an approved local origin. CORS permits the configured local UI. These checks do not authenticate local processes.

All routes except `/health` require `X-Colony-Operator-Token` matching the backend's `COLONY_OPERATOR_TOKEN`. Missing or incorrect credentials produce 401. An unconfigured operator token produces 503. The token grants full operator access. WebSocket clients offer `colony.v1` and `colony.auth.<token>` as subprotocols. Only `colony.v1` is selected.

Governance and publication endpoints additionally require `X-Colony-Reviewer-Token` matching `COLONY_MEMORY_REVIEW_TOKEN`. An unconfigured reviewer token produces 503 and a missing or incorrect reviewer token produces 403. These are bearer credentials, not verified Windows identity. Do not expose this API publicly.

FastAPI returns JSON errors with a `detail` field. Validation errors use 422. Unknown resources commonly return 404, invalid lifecycle operations 409, a full queue 429, and denied operations 403. Search can return 503 when unavailable. Consult the route implementation for specific error mappings.

## Runtime routes

| Method | Path | Request and response |
| --- | --- | --- |
| GET | `/health` | Object with status, mode, provider and model |
| GET | `/api/v1/session` | Operator authorization check returning `{"status":"authorized"}` |
| GET | `/api/v1/agents` | Agent array with identity, role, personality, lifecycle_state, workstation and current_task |
| GET | `/api/v1/agents/{agent_id}/activity` | Activity array, optional limit 1–100 |
| POST | `/api/v1/agents/{agent_id}/pause` | No body, returns agent; idle and no active or queued tasks required |
| POST | `/api/v1/agents/{agent_id}/resume` | No body, returns agent |
| GET | `/api/v1/world` | Array of agent_id, state, activity, workstation, position and updated_at |
| GET | `/api/v1/tasks` | Mission array, limit 1–200 |
| POST | `/api/v1/tasks` | TaskSubmission, returns queued task with 202 |
| POST | `/api/v1/demo/run` | No body, queues bundled demo with 202 |
| GET | `/api/v1/tasks/{task_id}` | Mission object or 404 |
| POST | `/api/v1/tasks/{task_id}/cancel` | No body, returns task |
| GET | `/api/v1/messages` | Message array, limit 1–500, after sequence, agent_id, message_type and correlation_id filters |
| GET | `/api/v1/events` | Event array, limit 1–500, after sequence, task_id, agent_id and event_type filters |

TaskSubmission contains a required title of 1–160 characters and optional dataset_id fixed to `synthetic.demo.v1`. Mission responses include id, title, status, input, result, created_at, updated_at, started_at, completed_at and execution_duration_seconds. Missing timing values may be null. Results contain validated summaries, synthesis, memory ID and context metadata when completed.

Messages contain sequence, id, type, sender_id, recipient_id, correlation_id, payload and created_at. Agent message envelopes use sender and recipient instead of the stored field names. See [runtime](AGENT_RUNTIME.md).

## Memory routes

| Method | Path | Request and response |
| --- | --- | --- |
| GET | `/api/v1/memories` | Operator memory array, limit 1–200, optional agent_id, kind and source_ref |
| POST | `/api/v1/memories/search` | Search envelope, returns scope, count, bytes, latency and records |
| GET | `/api/v1/memories/collective` | Reviewer-only collective records, limit 1–200 |
| POST | `/api/v1/memories/{memory_id}/publication-requests` | Reviewer-only, no body, returns publication request with 202 |
| GET | `/api/v1/memory-publications` | Reviewer-only requests, status pending, approved or rejected, limit 1–200 |
| POST | `/api/v1/memory-publications/{request_id}/decision` | Reviewer-only decision and optional note |
| POST | `/api/v1/memory-governance/{scope}/{memory_id}` | Reviewer-only governance action for private or collective scope |
| GET | `/api/v1/memory-conflicts` | Reviewer-only conflicts, status open, confirmed, resolved or dismissed, limit 1–200 |
| POST | `/api/v1/memory-conflicts/{conflict_id}/decision` | Reviewer-only resolve or dismiss decision |
| GET | `/api/v1/memory-governance/audit` | Reviewer-only audit records, optional memory_id and limit 1–200 |

Search body example

```json
{
  "agent_id": "mnemos",
  "request": {
    "query": "failure burst",
    "include_private": true,
    "include_collective": false,
    "max_results": 10
  }
}
```

Search accepts kind, source_mission_id, created_after and created_before filters. Query length is 1–512 characters with at most 16 bounded terms. max_results is 1–50. Timestamp filters require timezones. Agent scope is checked by the repository, but the caller supplies agent_id and is not authenticated as that agent.

Publication decisions contain `decision` of approve or reject and optional note up to 500 characters. Governance actions contain `action` and `reason_code`. Actions include approve, reject, quarantine, revoke, restore, delete, purge and set_retention. Only set_retention accepts `expires_at`, including null to remove expiry. Conflict decisions contain `decision`, optional `accepted_memory_id` and `reason_code`. See Pydantic models in `main.py` and `memory.py` for exact allowed values.

## Payload shapes

The following are abbreviated shapes. IDs and timestamps are illustrative.

```json
{"title":"Synthetic defensive review","dataset_id":"synthetic.demo.v1"}
```

Task responses include `id`, `title`, `description`, `created_by`, `assigned_agent_id`, `status`, `priority`, `input`, `result`, `created_at`, `updated_at`, `started_at`, `completed_at` and `execution_duration_seconds`. The result is null until available. Completed results include `scenario`, `dataset_id`, `agent_order`, `source_ids`, `summaries`, `mission_synthesis`, `conclusion`, `memory_id`, `memory_contexts` and `external_activity`.

```json
{"decision":"approve","note":"Reviewed synthetic evidence"}
```

```json
{"action":"quarantine","reason_code":"evidence_insufficient"}
```

Governance reason codes are `evidence_verified`, `evidence_insufficient`, `instruction_like_content`, `contradiction_detected`, `operator_request`, `retention_policy` and `incorrect_record`. Retention timestamps must include a timezone. Conflict decisions use `resolve` or `dismiss`, with reason codes `operator_request`, `incorrect_record` or `evidence_verified`.

Memory search returns `agent_id`, `applied_scopes`, `result_count`, `context_size_bytes`, `latency_ms` and `records`. Records carry ownership, content, evidence and governance metadata. Treat returned content as untrusted. Standard error responses have the form `{"detail":"..."}`; validation errors can contain an array of field errors.

## WebSocket

Connect to `/ws/v1/colony` on the same local backend or Vite proxy. The first frame is `{"type":"resync","events":[...]}` with up to 100 recent persisted events. Subsequent frames are runtime events with `sequence`, `id`, `type`, `task_id`, `agent_id`, `payload` and `occurred_at`. Task and agent IDs may be null. Examples of types include `agent.state`, `message.created`, `task.completed`, `llm.inference` and `memory.context.prepared`.

Sequence numbers support deduplication and REST recovery. Live subscriber queues are bounded and can drop old entries under load. Query events with `after` for ascending sequences. Without a positive cursor, the endpoint returns the most recent bounded window in ascending order. The frontend reconciles snapshots and replays missing pages. WebSocket does not accept agent commands.
