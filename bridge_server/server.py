import asyncio
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from config import APPROVAL_TIMEOUT_SECONDS, TOKEN, print_pairing_qr
from risk import classify_risk


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _verify_token(candidate: Optional[str]) -> bool:
    if not candidate:
        return False
    return secrets.compare_digest(candidate, TOKEN)


def require_auth(authorization: Optional[str] = Header(default=None)) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if not _verify_token(token):
        raise HTTPException(status_code=401, detail="Invalid bearer token")


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, message_type: str, payload: dict[str, Any]) -> None:
        envelope = {"type": message_type, "payload": payload}
        stale: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(envelope)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._clients.discard(ws)

    @property
    def count(self) -> int:
        return len(self._clients)


manager = ConnectionManager()
pending_approvals: dict[str, dict[str, Any]] = {}
pending_futures: dict[str, asyncio.Future[dict[str, Any]]] = {}
whitelist_rules: dict[str, dict[str, Any]] = {}
latest_quotas: dict[str, dict[str, Any]] = {}
latest_agent_states: dict[str, dict[str, Any]] = {}


class ApproveRequest(BaseModel):
    request_id: Optional[str] = None
    agent: Literal["copilot", "claude_code", "learnharness"] = "copilot"
    tool_name: str = "terminal"
    command: str
    working_dir: Optional[str] = None


class DecideRequest(BaseModel):
    request_id: str
    decision: Literal["allow_once", "allow_session", "deny"]
    reason: Optional[str] = None


class StatusEventInput(BaseModel):
    event_id: Optional[str] = None
    agent: Literal["copilot", "claude_code", "learnharness"]
    state: Literal["idle", "running", "waiting_approval", "completed", "error"]
    summary: str = ""


class QuotaInput(BaseModel):
    provider: Literal["google_ai_studio", "claude_code", "github_copilot"]
    model_name: Optional[str] = None
    rpm_used: Optional[int] = None
    rpm_limit: Optional[int] = None
    tpm_used: Optional[int] = None
    tpm_limit: Optional[int] = None
    rpd_used: Optional[int] = None
    rpd_limit: Optional[int] = None
    credits_used: Optional[float] = None
    credits_limit: Optional[float] = None
    reset_at: Optional[str] = None
    updated_at: str = Field(default_factory=_utc_now)


def _match_whitelist(agent: str, command: str) -> Optional[dict[str, Any]]:
    normalized = command.strip()
    for rule in whitelist_rules.values():
        if rule["agent"] == agent and rule["match_pattern"] == normalized:
            return rule
    return None


@asynccontextmanager
async def lifespan(_: FastAPI):
    print_pairing_qr()
    yield


app = FastAPI(title="AgentDock Bridge Server", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "connected_clients": manager.count,
        "pending_approvals": len(pending_approvals),
    }


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: Optional[str] = Query(default=None)) -> None:
    auth_header = ws.headers.get("authorization", "")
    header_token = auth_header.removeprefix("Bearer ").strip() if auth_header.startswith("Bearer ") else None
    if not _verify_token(token or header_token):
        await ws.close(code=1008)
        return

    await manager.connect(ws)
    try:
        # Push current state immediately upon reconnect.
        for item in pending_approvals.values():
            await ws.send_json({"type": "approval_request", "payload": item})
        for state in latest_agent_states.values():
            await ws.send_json({"type": "agent_status", "payload": state})
        for quota in latest_quotas.values():
            await ws.send_json({"type": "quota_snapshot", "payload": quota})

        while True:
            raw = await ws.receive_json()
            msg_type = raw.get("type")
            if msg_type == "ping":
                await ws.send_json({"type": "pong", "payload": {"timestamp": _utc_now()}})
            elif msg_type == "approval_decision":
                payload = DecideRequest(**raw.get("payload", {}))
                await _resolve_decision(payload)
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)


async def _emit_status(agent: str, state: str, summary: str, event_id: Optional[str] = None) -> dict[str, Any]:
    event = {
        "event_id": event_id or str(uuid.uuid4()),
        "agent": agent,
        "state": state,
        "summary": summary,
        "timestamp": _utc_now(),
    }
    latest_agent_states[agent] = event
    await manager.broadcast("agent_status", event)
    return event


async def _resolve_decision(body: DecideRequest) -> dict[str, Any]:
    req = pending_approvals.pop(body.request_id, None)
    fut = pending_futures.pop(body.request_id, None)
    if req is None or fut is None:
        raise HTTPException(status_code=404, detail="Pending approval not found")

    decided_at = _utc_now()
    result = {
        "request_id": body.request_id,
        "decision": body.decision,
        "reason": body.reason,
        "decided_at": decided_at,
    }

    if body.decision == "allow_session":
        rule_id = str(uuid.uuid4())
        whitelist_rules[rule_id] = {
            "rule_id": rule_id,
            "agent": req["agent"],
            "match_pattern": req["command"].strip(),
            "created_at": decided_at,
        }

    if not fut.done():
        fut.set_result(result)

    await manager.broadcast("approval_decision", result)
    await _emit_status(
        req["agent"],
        "running" if body.decision != "deny" else "idle",
        f"{body.decision}: {req['command'][:80]}",
    )
    return result


@app.post("/api/approve", dependencies=[Depends(require_auth)])
async def request_approval(body: ApproveRequest, request: Request) -> dict[str, Any]:
    matched = _match_whitelist(body.agent, body.command)
    if matched is not None:
        req_id = body.request_id or str(uuid.uuid4())
        await _emit_status(
            body.agent,
            "running",
            f"auto-allowed (session rule): {body.command[:80]}",
        )
        return {
            "request_id": req_id,
            "decision": "allow_session",
            "reason": "Matched active session whitelist rule",
            "decided_at": _utc_now(),
        }

    req_id = body.request_id or str(uuid.uuid4())
    approval = {
        "request_id": req_id,
        "agent": body.agent,
        "tool_name": body.tool_name,
        "command": body.command,
        "working_dir": body.working_dir,
        "risk_level": classify_risk(body.command),
        "created_at": _utc_now(),
        "expires_at": None,
    }

    loop = asyncio.get_running_loop()
    fut: asyncio.Future[dict[str, Any]] = loop.create_future()
    pending_approvals[req_id] = approval
    pending_futures[req_id] = fut

    await manager.broadcast("approval_request", approval)
    await _emit_status(body.agent, "waiting_approval", body.command[:100])

    try:
        while not fut.done():
            if await request.is_disconnected():
                pending_approvals.pop(req_id, None)
                pending_futures.pop(req_id, None)
                raise HTTPException(status_code=499, detail="Caller disconnected")
            if APPROVAL_TIMEOUT_SECONDS > 0:
                return await asyncio.wait_for(asyncio.shield(fut), timeout=APPROVAL_TIMEOUT_SECONDS)
            await asyncio.sleep(0.25)
        return fut.result()
    except asyncio.TimeoutError:
        pending_approvals.pop(req_id, None)
        pending_futures.pop(req_id, None)
        raise HTTPException(status_code=504, detail="Approval timed out (no auto-decision)")


@app.post("/api/decide", dependencies=[Depends(require_auth)])
async def decide(body: DecideRequest) -> dict[str, Any]:
    return await _resolve_decision(body)


@app.get("/api/pending", dependencies=[Depends(require_auth)])
async def list_pending() -> list[dict[str, Any]]:
    return list(pending_approvals.values())


@app.get("/api/whitelist", dependencies=[Depends(require_auth)])
async def list_whitelist() -> list[dict[str, Any]]:
    return list(whitelist_rules.values())


@app.delete("/api/whitelist/{rule_id}", dependencies=[Depends(require_auth)])
async def delete_whitelist(rule_id: str) -> dict[str, Any]:
    removed = whitelist_rules.pop(rule_id, None)
    if removed is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"deleted": rule_id}


@app.post("/api/events", dependencies=[Depends(require_auth)])
async def post_event(body: StatusEventInput) -> dict[str, Any]:
    return await _emit_status(body.agent, body.state, body.summary, body.event_id)


@app.post("/api/telemetry/quota", dependencies=[Depends(require_auth)])
async def post_quota(body: QuotaInput) -> dict[str, Any]:
    payload = body.model_dump()
    latest_quotas[body.provider] = payload
    await manager.broadcast("quota_snapshot", payload)
    return payload


@app.get("/api/quotas", dependencies=[Depends(require_auth)])
async def get_quotas() -> list[dict[str, Any]]:
    return list(latest_quotas.values())