"""P4 실제 HTTP 평가. 업무 저장은 SQLite, 모델 응답은 합성입니다."""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from fastapi.responses import JSONResponse
from src.infrastructure.agent_execution.authority import payload_digest
from src.infrastructure.agent_execution.call_ledger import SqliteCallLedger
from src.infrastructure.agent_execution.port_service import RuntimePortService
from src.infrastructure.api.agent_runtime import create_agent_runtime_router

from test.support import plan76_p3_seoul as p3
from test.support.plan76_p4_bindings import SyntheticState, code_manifest, owned_ports

if os.environ.get("STOREOS_P4_SYNTHETIC_SERVER") != "1":
    raise RuntimeError("P4 requires explicit synthetic mode")

app = p3.app
root = Path(os.environ["STOREOS_P4_SCRATCH"])
repo = SyntheticState(root / "business.sqlite")
calls = SqliteCallLedger(root / "calls.sqlite", evaluation_only=True)
schemas = code_manifest()
lock = threading.Lock()
bindings = {}
provider_seen = []
policy_seen = {}


def bind(record):
    with lock:
        if record.run_id not in bindings:
            policy_seen[record.run_id] = []
            bindings[record.run_id] = owned_ports(
                record,
                repo=repo,
                schemas=schemas,
                mode=p3.source().get("modes", {}).get(record.run_id, "normal"),
                provider_seen=provider_seen,
                policy_seen=policy_seen[record.run_id],
            )
        return bindings[record.run_id]


def observe(**data):
    with lock, (root / "rpc-trace.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"at": datetime.now(UTC).isoformat(), **data}, default=str) + "\n")


runtime = RuntimePortService(
    executions=p3.registry,
    bindings=bind,
    ledger_for=lambda record: calls,
    clock=p3.now,
    observe=observe,
)
app.include_router(create_agent_runtime_router(service=runtime))


@app.middleware("http")
async def lost_ack(request, call_next):
    body = await request.json() if request.url.path == "/v1/agent-runtime/calls" else None
    response = await call_next(request)
    if (
        body
        and response.status_code == 200
        and p3.source().get("modes", {}).get(body["run_id"]) == "lost_ack"
    ):
        return JSONResponse({"detail": "runtime_call_unconfirmed"}, status_code=503)
    return response


@app.get("/synthetic/p4/{run_id}")
def inspect_run(run_id: str):
    record = p3.ledger.record(run_id)
    from test.fakes import FakeTenantScope

    current = bindings.get(run_id)
    idem = payload_digest(
        {
            "tenant_id": record.tenant_id,
            "run_id": run_id,
            "tool_name": "draft_grant_match",
            "grant_external_id": "synthetic-grant",
        }
    )
    return {
        "rows": repo.query(
            "grant_applications", {"idempotency_key": idem}, FakeTenantScope(record.tenant_id)
        ),
        "provider_calls": sum(row["run_id"] == run_id for row in provider_seen),
        "policy_audit": policy_seen.get(run_id, []),
        "model_audit": list(current.model_gateway.audit) if current else [],
    }
