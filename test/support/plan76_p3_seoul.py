"""P3 평가용 서울 역할 API. JWT는 서명 검사하며 업무 DB는 합성 원천입니다."""

from __future__ import annotations

import hmac
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import jwt
from fastapi import HTTPException, Request
from langgraph_sdk import get_sync_client
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.authority import (
    ExecutionAuthority,
    FrozenExecution,
    payload_digest,
)
from src.infrastructure.agent_execution.ledger import SqliteExecutionLedger
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.agent_execution.replay import ReplayExecutionBridge
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.api.agent_executions import create_agent_execution_router
from src.infrastructure.evaluation.replay_auth import ReplaySource

from test.support.plan76_p2_seoul import SCOPES, SOURCE, app, now, source
from test.support.plan76_p3_files import replace_json

if os.environ.get("STOREOS_P3_SYNTHETIC_SERVER") != "1":
    raise RuntimeError("P3 requires explicit synthetic mode")

KEY = b"p3-synthetic-authority-key-32-bytes-only"
JWT_KEY = "p3-synthetic-jwt-key-32-bytes-only"
SERVICE_TOKEN = "p3-synthetic-service-only"
ledger = SqliteExecutionLedger(Path(os.environ["STOREOS_P3_LEDGER"]), evaluation_only=True)


def save(data: Any) -> None:
    replace_json(SOURCE, data)


def token(owner: str = "a") -> str:
    scope = SCOPES[owner]
    return jwt.encode(
        {
            "sub": scope.actor_id,
            "tenant_id": scope.tenant_id,
            "role": "owner",
            "iss": "p3-synthetic",
            "aud": "store-os",
            "exp": datetime.now(UTC) + timedelta(hours=3),
        },
        JWT_KEY,
        algorithm="HS256",
    )


def identity(value: str) -> ProductIdentity:
    claims = jwt.decode(
        value,
        JWT_KEY,
        algorithms=["HS256"],
        audience="store-os",
        issuer="p3-synthetic",
        options={"require": ["exp", "sub", "tenant_id", "role"]},
    )
    return ProductIdentity(claims["tenant_id"], claims["sub"], claims["role"])


class Source:
    def freeze(self, who: Any, run_id: str) -> FrozenExecution:
        record = FrozenExecution.parse(source()["records"][run_id])
        if (record.tenant_id, record.actor_id) != (who.tenant_id, who.actor_id):
            raise PermissionDenied("source belongs to another actor")
        return self.current(record)

    def current(self, original: FrozenExecution) -> FrozenExecution:
        data = source()
        if original.actor_id in data.get("revoked", []):
            raise PermissionDenied("membership revoked")
        return FrozenExecution.parse(data["records"][original.run_id])

    def payload(self, record: FrozenExecution) -> dict[str, Any]:
        payload = source()["payloads"][record.run_id]
        if payload_digest(payload) != record.input_sha256:
            raise PermissionDenied("original input changed")
        return payload

    def stop(self, record: FrozenExecution, who: Any) -> None:
        data = source()
        data["records"][record.run_id]["stopped"] = True
        save(data)

    def resume(self, record: FrozenExecution, approval: str, native: Any) -> Any:
        data = source()
        decision = data.get("approvals", {}).get(approval)
        interrupts = [
            item for task in native.get("tasks", []) for item in task.get("interrupts", [])
        ]
        if not decision or len(interrupts) != 1:
            raise PermissionDenied("approval not linked")
        interrupt = interrupts[0]
        if (
            decision["run_id"],
            decision["interrupt_id"],
            decision["preview_hash"],
            decision["actor_id"],
        ) != (record.run_id, interrupt["id"], payload_digest(interrupt["value"]), record.actor_id):
            raise PermissionDenied("approval preview or interrupt changed")
        if decision["decision"] not in {"approve", "reject"}:
            raise PermissionDenied("approval pending")
        current = self.current(record)
        return current, {
            "resume": {interrupt["id"]: {"decisions": [{"type": decision["decision"]}]}}
        }


owner = Source()
authority = ExecutionAuthority(key=KEY, ledger=ledger, current=owner.current, clock=now)


def client(record: FrozenExecution, ticket: str | None, bearer: str | None):
    headers = {"x-storeos-storage-ref": record.run_id}
    if ticket:
        headers["x-storeos-execution-grant"] = ticket
    else:
        headers["authorization"] = "Bearer " + (bearer or "")
    native = get_sync_client(url=os.environ["STOREOS_P3_SERVER_URL"], headers=headers)
    if ticket and record.run_id in source().get("lost_ack", []):

        def lost(*args: Any, **kwargs: Any) -> Any:
            native.runs.create(*args, **kwargs)
            raise TimeoutError("synthetic lost native acknowledgement")

        return SimpleNamespace(
            threads=native.threads,
            runs=SimpleNamespace(
                create=lost,
                cancel=native.runs.cancel,
            ),
        )
    return native


service = ExecutionService(authority, owner, client)


class ReplayAccess:
    def resolve(self, who: Any) -> ConversationAccess:
        if who.actor_id in source().get("revoked", []):
            raise PermissionDenied("replay membership revoked")
        scope = next(s for s in SCOPES.values() if s.tenant_id == who.tenant_id)
        return ConversationAccess(who.tenant_id, who.actor_id, frozenset({scope.store_id}), "owner")


service.replay = ReplayExecutionBridge(
    key=KEY,
    execution=authority,
    access=ReplayAccess(),
    source_for=lambda record: ReplaySource(
        record.source_ref,
        record.tenant_id,
        record.store_id,
        record.actor_id,
        "owner",
    ),
)
registry = ExecutionRegistry(
    key=KEY,
    services=lambda tenant, actor: service,
    identity=identity,
    service_token=lambda value: hmac.compare_digest(value, SERVICE_TOKEN),
    clock=now,
)
app.include_router(create_agent_execution_router(registry=registry))


@app.post("/synthetic/source-stop/{run_id}")
def source_stop(run_id: str, request: Request):
    if request.headers.get("x-storeos-agent-service") != SERVICE_TOKEN:
        raise HTTPException(401)
    record = ledger.record(run_id)
    owner.stop(record, None)
    ledger.stop(run_id)
    return {"stopped": True}


@app.post("/synthetic/approvals/{run_id}")
def approve(run_id: str, request: Request):
    who = registry.user(request.headers.get("authorization", "").removeprefix("Bearer "))
    record = service.record(who, run_id)
    native = client(record, None, request.headers["authorization"][7:]).threads.get_state(
        record.thread_id
    )
    items = [item for task in native["tasks"] for item in task.get("interrupts", [])]
    if len(items) != 1:
        raise HTTPException(409)
    approval = str(uuid4())
    data = source()
    data.setdefault("approvals", {})[approval] = {
        "run_id": run_id,
        "actor_id": record.actor_id,
        "interrupt_id": items[0]["id"],
        "preview_hash": payload_digest(items[0]["value"]),
        "decision": "approve",
    }
    save(data)
    return {"approval_id": approval}
