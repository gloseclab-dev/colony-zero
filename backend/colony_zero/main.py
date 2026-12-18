"""FastAPI entry point for the COLONY ZERO local runtime."""

from contextlib import asynccontextmanager
import asyncio
import anyio
import ipaddress
import json
import os
import re
import secrets
from time import perf_counter
from typing import Literal
import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from colony_zero.logging_config import configure_logging
from colony_zero.protocol import MessageType
from colony_zero.settings import get_settings
from colony_zero.runtime import QueueAtCapacity, Runtime, TaskNotFound
from colony_zero.memory import (
    MemoryGovernanceAction, MemoryGovernanceConflict, MemoryIneligible,
    MemoryAccessDenied, MemorySearchRequest,
    MemorySearchUnavailable, PublicationConflict,
)
from colony_zero.world import list_world_states
from colony_zero.storage import reserve_database

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()


class TaskSubmission(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    dataset_id: Literal["synthetic.demo.v1"] = "synthetic.demo.v1"


class MemoryPublicationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


class MemoryConflictDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["resolve", "dismiss"]
    accepted_memory_id: str | None = Field(default=None, max_length=128)
    reason_code: Literal["operator_request", "incorrect_record", "evidence_verified"] = "operator_request"


class MemorySearchSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: Literal["architect", "sentinel", "analyst", "specter", "mnemos"]
    request: MemorySearchRequest


@asynccontextmanager
async def lifespan(application: FastAPI):
    if not _valid_operator_token(os.environ.get("COLONY_OPERATOR_TOKEN", "")):
        raise RuntimeError("Configure a random URL-safe COLONY_OPERATOR_TOKEN before starting the API.")
    reserve_database(settings.database_path, allow_existing=settings.allow_existing_database)
    runtime = Runtime(settings)
    await runtime.start()
    application.state.runtime = runtime
    logger.info("COLONY ZERO runtime ready mode=%s agents=%d", settings.mode, len(runtime.agents))
    try:
        yield
    finally:
        await runtime.stop()


app = FastAPI(title="COLONY ZERO", version="0.1.0-alpha", lifespan=lifespan)

ALLOWED_ORIGINS = {
    f"http://127.0.0.1:{settings.frontend_port}",
    f"http://localhost:{settings.frontend_port}",
    f"http://127.0.0.1:{settings.port}",
    f"http://localhost:{settings.port}",
}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Colony-Reviewer-Token", "X-Colony-Operator-Token"],
)


def _valid_host_header(value: str | None) -> bool:
    if not value or not re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?", value, re.I):
        return False
    try:
        parsed = urlsplit(f"//{value}")
        hostname = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError:
        return False
    return (
        hostname in LOCAL_HOSTS
        and port in {None, settings.port, settings.frontend_port}
        and parsed.username is None
        and parsed.password is None
        and parsed.path == ""
        and not parsed.query and not parsed.fragment
    )


def _loopback_peer(host: str | None) -> bool:
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def _valid_operator_token(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{43,128}", value))


def _operator_authorized(supplied: str | None) -> bool:
    expected = os.environ.get("COLONY_OPERATOR_TOKEN", "")
    # Restrict the alphabet so the same token can safely be carried in a
    # WebSocket subprotocol. This is a bearer credential, not an OS identity.
    return bool(
        _valid_operator_token(expected)
        and supplied
        and secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
    )


@app.middleware("http")
async def local_api_guard(request: Request, call_next):
    if not _loopback_peer(request.client.host if request.client else None):
        return JSONResponse(status_code=403, content={"detail": "COLONY ZERO accepts loopback clients only"})
    if not _valid_host_header(request.headers.get("host")):
        return JSONResponse(status_code=400, content={"detail": "Invalid local Host header"})
    origin = request.headers.get("origin")
    if origin is not None and origin not in ALLOWED_ORIGINS:
        return JSONResponse(status_code=403, content={"detail": "Origin is not an approved local UI origin"})
    if request.url.path != "/health" and request.method != "OPTIONS":
        if not os.environ.get("COLONY_OPERATOR_TOKEN"):
            return JSONResponse(status_code=503, content={"detail": "Local operator authorization is not configured"})
        if not _operator_authorized(request.headers.get("X-Colony-Operator-Token")):
            return JSONResponse(status_code=401, content={"detail": "Local operator authorization required"})
    return await call_next(request)


def get_runtime() -> Runtime:
    return app.state.runtime


def _authorize_local_reviewer(request: Request) -> str:
    """Authorize a local bearer reviewer without asserting an OS account identity."""
    expected = os.environ.get("COLONY_MEMORY_REVIEW_TOKEN", "")
    supplied = request.headers.get("X-Colony-Reviewer-Token", "")
    operator = os.environ.get("COLONY_OPERATOR_TOKEN", "")
    if not _valid_operator_token(expected) or secrets.compare_digest(
        expected.encode("utf-8"), operator.encode("utf-8")
    ):
        raise HTTPException(status_code=503, detail="Local memory reviewer authorization is not configured")
    if not supplied or not secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Local memory reviewer authorization failed")
    return "local_bearer_reviewer"


@app.get("/health")
def health() -> dict[str, str]:
    runtime = get_runtime()
    configuration = next(
        item for item in runtime.llm_gateway.registry.configurations()
        if item.provider_id == runtime.llm_gateway.provider_id
    )
    return {
        "status": "ok",
        "mode": settings.mode,
        "provider": configuration.provider_id,
        "model": configuration.model,
    }


@app.get("/api/v1/session")
def operator_session() -> dict[str, str]:
    return {"status": "authorized"}


@app.get("/api/v1/agents")
def list_agents() -> list[dict]:
    return get_runtime().get_agents()


@app.get("/api/v1/agents/{agent_id}/activity")
def agent_activity(agent_id: str, limit: int = Query(default=50, ge=1, le=100)) -> list[dict]:
    try:
        return get_runtime().list_agent_activity(agent_id, limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Agent not found") from exc


@app.post("/api/v1/agents/{agent_id}/pause")
async def pause_agent(agent_id: str) -> dict:
    try:
        return await get_runtime().pause_agent(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Agent not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/agents/{agent_id}/resume")
async def resume_agent(agent_id: str) -> dict:
    try:
        return await get_runtime().resume_agent(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Agent not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/world")
def world_state() -> list[dict]:
    return list_world_states(settings.database_path)


@app.get("/api/v1/tasks")
def list_tasks(limit: int = Query(default=50, ge=1, le=200)) -> list[dict]:
    return get_runtime().list_tasks(limit)


@app.post("/api/v1/tasks", status_code=202)
async def submit_task(request: TaskSubmission) -> dict:
    try:
        return await get_runtime().submit_task(title=request.title, dataset_id=request.dataset_id)
    except QueueAtCapacity as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/demo/run", status_code=202)
async def run_demo() -> dict:
    try:
        return await get_runtime().submit_task(title="Five-agent synthetic defensive review")
    except QueueAtCapacity as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@app.get("/api/v1/tasks/{task_id}")
def get_task(task_id: str) -> dict:
    task = get_runtime().get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.post("/api/v1/tasks/{task_id}/cancel")
async def cancel_task(task_id: str) -> dict:
    try:
        return await get_runtime().cancel_task(task_id)
    except TaskNotFound as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/messages")
def list_messages(limit: int = Query(default=100, ge=1, le=500), after: int = Query(default=0, ge=0),
                  agent_id: str | None = None, message_type: MessageType | None = None,
                  correlation_id: str | None = None) -> list[dict]:
    return get_runtime().list_messages(
        limit=limit, after=after, agent_id=agent_id,
        message_type=message_type.value if message_type else None, correlation_id=correlation_id,
    )


@app.get("/api/v1/memories")
def list_memories(limit: int = Query(default=100, ge=1, le=200), agent_id: str | None = None,
                  kind: str | None = None, source_ref: str | None = None) -> list[dict]:
    return get_runtime().list_memories(limit=limit, agent_id=agent_id, kind=kind, source_ref=source_ref)


@app.post("/api/v1/memories/search")
def search_memories(submission: MemorySearchSubmission) -> dict:
    runtime = get_runtime()
    started = perf_counter()
    try:
        records = runtime.memory_repository.search_for_agent(submission.agent_id, submission.request)
    except MemoryAccessDenied as exc:
        raise HTTPException(status_code=403, detail="Memory scope is not permitted for this agent") from exc
    except MemorySearchUnavailable as exc:
        raise HTTPException(status_code=503, detail="Local memory search is unavailable") from exc
    encoded_bytes = sum(len(json.dumps(item, ensure_ascii=False).encode("utf-8")) for item in records)
    return {
        "agent_id": submission.agent_id,
        "applied_scopes": (["private"] if submission.request.include_private else [])
        + (["collective"] if submission.request.include_collective else []),
        "result_count": len(records),
        "context_size_bytes": encoded_bytes,
        "latency_ms": max(0, int((perf_counter() - started) * 1000)),
        "records": records,
    }


@app.get("/api/v1/memories/collective")
def list_collective_memories(request: Request,
                             limit: int = Query(default=100, ge=1, le=200)) -> list[dict]:
    _authorize_local_reviewer(request)
    return get_runtime().list_collective_memories_for_review(limit=limit)


@app.post("/api/v1/memories/{memory_id}/publication-requests", status_code=202)
def request_memory_publication(memory_id: str, request: Request) -> dict:
    _authorize_local_reviewer(request)
    try:
        return get_runtime().request_collective_memory_publication(memory_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Memory not found") from exc
    except MemoryIneligible as exc:
        raise HTTPException(status_code=422, detail={"reason": "memory_ineligible", "checks": exc.reasons}) from exc
    except (PermissionError, MemoryAccessDenied) as exc:
        raise HTTPException(status_code=403, detail="Memory publication request is not permitted") from exc


@app.get("/api/v1/memory-publications")
def list_memory_publications(request: Request,
                             status: Literal["pending", "approved", "rejected"] = "pending",
                             limit: int = Query(default=100, ge=1, le=200)) -> list[dict]:
    _authorize_local_reviewer(request)
    return get_runtime().list_memory_publication_requests(status=status, limit=limit)


@app.post("/api/v1/memory-publications/{request_id}/decision")
def decide_memory_publication(request_id: str, decision: MemoryPublicationDecision,
                              request: Request) -> dict:
    reviewer_id = _authorize_local_reviewer(request)
    try:
        return get_runtime().decide_collective_memory_publication(
            request_id, decision.decision, decision.note, reviewer_id
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Publication request not found") from exc
    except MemoryIneligible as exc:
        raise HTTPException(status_code=409, detail={"reason": "source_no_longer_eligible", "checks": exc.reasons}) from exc
    except PublicationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/memory-governance/{scope}/{memory_id}")
def govern_memory(scope: Literal["private", "collective"], memory_id: str,
                  action: MemoryGovernanceAction, request: Request) -> dict:
    reviewer_id = _authorize_local_reviewer(request)
    try:
        return get_runtime().govern_memory(scope, memory_id, action, reviewer_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Memory not found") from exc
    except MemoryIneligible as exc:
        raise HTTPException(status_code=409, detail={"reason": "memory_ineligible", "checks": exc.reasons}) from exc
    except MemoryGovernanceConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/memory-conflicts")
def list_memory_conflicts(request: Request,
                          status: Literal["open", "confirmed", "resolved", "dismissed"] = "open",
                          limit: int = Query(default=100, ge=1, le=200)) -> list[dict]:
    _authorize_local_reviewer(request)
    return get_runtime().list_memory_conflicts(status=status, limit=limit)


@app.post("/api/v1/memory-conflicts/{conflict_id}/decision")
def decide_memory_conflict(conflict_id: str, decision: MemoryConflictDecision, request: Request) -> dict:
    reviewer_id = _authorize_local_reviewer(request)
    try:
        return get_runtime().decide_memory_conflict(
            conflict_id, decision.decision, decision.accepted_memory_id,
            reviewer_id, decision.reason_code,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Memory conflict not found") from exc
    except MemoryGovernanceConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/memory-governance/audit")
def list_memory_governance_audit(request: Request,
                                 memory_id: str | None = None,
                                 limit: int = Query(default=100, ge=1, le=200),
                                 ) -> list[dict]:
    _authorize_local_reviewer(request)
    return get_runtime().list_memory_governance_audit(memory_id=memory_id, limit=limit)


@app.get("/api/v1/events")
def list_events(limit: int = Query(default=100, ge=1, le=500), after: int = Query(default=0, ge=0),
                task_id: str | None = None, agent_id: str | None = None,
                event_type: str | None = None) -> list[dict]:
    return get_runtime().events.history(
        limit=limit, after=after, task_id=task_id, agent_id=agent_id, event_type=event_type,
    )


@app.websocket("/ws/v1/colony")
async def colony_events(websocket: WebSocket) -> None:
    if not _loopback_peer(websocket.client.host if websocket.client else None):
        await websocket.close(code=1008, reason="Loopback clients only")
        return
    if not _valid_host_header(websocket.headers.get("host")):
        await websocket.close(code=1008, reason="Invalid local Host header")
        return
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008, reason="Origin is not an approved local UI origin")
        return
    protocols = websocket.scope.get("subprotocols", [])
    credentials = [p.removeprefix("colony.auth.") for p in protocols if p.startswith("colony.auth.")]
    if "colony.v1" not in protocols or len(credentials) != 1 or not _operator_authorized(credentials[0]):
        await websocket.close(code=1008, reason="Local operator authorization required")
        return
    await websocket.accept(subprotocol="colony.v1")
    runtime = get_runtime()
    queue = await runtime.events.subscribe()
    incoming = asyncio.create_task(websocket.receive())
    outgoing = asyncio.create_task(queue.get())
    try:
        await websocket.send_json({"type": "resync", "events": runtime.events.history(limit=100)})
        while True:
            done, _ = await asyncio.wait((incoming, outgoing), return_when=asyncio.FIRST_COMPLETED)
            if incoming in done:
                message = incoming.result()
                if message["type"] != "websocket.disconnect":
                    await websocket.close(code=1008, reason="This stream is read-only")
                break
            await websocket.send_json(outgoing.result())
            outgoing = asyncio.create_task(queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        # Release the subscription even if the ASGI task is cancelled on disconnect.
        runtime.events.unsubscribe(queue)
        incoming.cancel()
        outgoing.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.gather(incoming, outgoing, return_exceptions=True)
