"""실제 API→서명/영속 영수증→Native Agent→상태·재개. DB·모델은 명시적 대역."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import pytest
from langgraph_sdk import get_sync_client
from src.infrastructure.agent_execution.authority import FrozenExecution, payload_digest
from src.infrastructure.agents.manager_agent import manager_agent_initial_input

from test.support.plan76_graphs import SCOPE
from test.support.plan76_p3_files import replace_json

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/release/plan76/p3/evidence/local-server"


@pytest.fixture(scope="module")
def environment():
    if os.environ.get("STOREOS_P3_SERVER_URL") != "http://127.0.0.1:20288":
        pytest.skip("requires explicit P3 synthetic servers")
    OUT.mkdir(parents=True, exist_ok=True)
    return Path(os.environ["STOREOS_P3_SOURCE_FILE"])


def save(name, data):
    (OUT / (name + ".json")).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def token(actor=SCOPE.actor_id, tenant=SCOPE.tenant_id):
    return jwt.encode(
        {
            "sub": actor,
            "tenant_id": tenant,
            "role": "owner",
            "iss": "p3-synthetic",
            "aud": "store-os",
            "exp": datetime.now(UTC) + timedelta(hours=2),
        },
        "p3-synthetic-jwt-key-32-bytes-only",
        algorithm="HS256",
    )


def prepare(environment, *, graph="manager", text="synthetic"):
    data = json.loads(environment.read_text(encoding="utf-8"))
    payload = {"messages": [{"role": "user", "content": text}]}
    if graph == "manager":
        payload = manager_agent_initial_input(
            payload, prepared_at=datetime.fromisoformat(data["now"])
        )
    elif graph == "dossier":
        from src.infrastructure.agents.dossier_draft_seam import _projection_input

        from test.support.plan76_graphs import bindings

        payload = _projection_input(bindings("dossier").job)
    record = FrozenExecution(
        str(uuid4()),
        SCOPE.tenant_id,
        SCOPE.store_id,
        SCOPE.actor_id,
        graph,
        1,
        "synthetic:" + str(uuid4()),
        datetime.fromisoformat(data["now"]) + timedelta(hours=1),
        payload_digest(payload),
    )
    data["records"][record.run_id] = record.wire()
    data["payloads"][record.run_id] = payload
    replace_json(environment, data)
    client = httpx.Client(
        base_url="http://127.0.0.1:20389",
        timeout=30,
        trust_env=False,
        headers={"Authorization": "Bearer " + token()},
    )
    return client, record


def start(client, record):
    response = client.post(
        "/v1/manager/agent-executions",
        json={"source_run_id": record.run_id},
        headers={"Idempotency-Key": "client:" + record.run_id},
    )
    assert response.status_code == 202, response.text
    return response.json()


def settled(client, record, *, interrupted=False):
    for _ in range(150):
        response = client.get("/v1/manager/agent-executions/" + record.run_id)
        assert response.status_code == 200, response.text
        data = response.json()
        if (interrupted and data.get("next")) or (
            not interrupted
            and (
                data.get("native_status") in {"error", "interrupted"}
                or data.get("native_status") == "success"
                and not data.get("next")
            )
        ):
            return data
        time.sleep(0.05)
    raise AssertionError("native run did not settle")


def test_normal_intake_survives_retry_and_read_jwt_cannot_execute(environment):
    client, record = prepare(environment)
    start(client, record)
    result = settled(client, record)
    assert result["native_status"] == "success"
    assert any(message.get("name") == "retrieve_criteria" for message in result["messages"])
    again = start(client, record)
    assert again["native_run_id"] == result["native_run_id"]
    native = get_sync_client(
        url="http://127.0.0.1:20288",
        headers={
            "authorization": "Bearer " + token(),
            "x-storeos-storage-ref": record.run_id,
        },
    )
    assert len(native.runs.list(record.thread_id)) == 1
    from langgraph_sdk.errors import NotFoundError

    with pytest.raises(NotFoundError):
        native.runs.create(record.thread_id, "manager", input={"messages": []})
    with pytest.raises(NotFoundError):
        native.threads.update_state(record.thread_id, values={"messages": []})
    save("normal", result)


def test_approval_record_resumes_the_same_thread_once(environment):
    client, record = prepare(environment, graph="concierge")
    start(client, record)
    paused = settled(client, record, interrupted=True)
    assert not any(message.get("name") == "agent_execute" for message in paused["messages"])
    bad = client.post(
        f"/v1/manager/agent-executions/{record.run_id}/resume", json={"approval_id": str(uuid4())}
    )
    assert bad.status_code == 404
    approval = client.post("/synthetic/approvals/" + record.run_id).json()["approval_id"]
    resumed = client.post(
        f"/v1/manager/agent-executions/{record.run_id}/resume", json={"approval_id": approval}
    )
    assert resumed.status_code == 202, resumed.text
    final = settled(client, record)
    assert sum(message.get("name") == "agent_execute" for message in final["messages"]) == 1
    repeated = client.post(
        f"/v1/manager/agent-executions/{record.run_id}/resume", json={"approval_id": approval}
    )
    assert repeated.status_code in {202, 404}
    save("approval", {"paused": paused, "final": final, "approval_id": approval})


def test_stop_during_model_prevents_the_next_tool(environment):
    client, record = prepare(environment, text="p3:stop")
    start(client, record)
    result = settled(client, record)
    assert result["stopped"] and result["native_status"] == "error"
    assert not any(message.get("type") == "tool" for message in result["messages"])
    save("stop", result)


def test_other_identity_cannot_read_or_stop_a_known_execution(environment):
    client, record = prepare(environment)
    start(client, record)
    for method, suffix in (("GET", ""), ("POST", "/stop")):
        response = client.request(
            method,
            "/v1/manager/agent-executions/" + record.run_id + suffix,
            headers={"authorization": "Bearer " + token(actor=str(uuid4()))},
        )
        assert response.status_code == 404
    save("isolation", settled(client, record))


@pytest.mark.parametrize("graph", ["patrol", "dossier", "replay"])
def test_other_graphs_use_the_same_authorized_intake(environment, graph):
    client, record = prepare(environment, graph=graph)
    start(client, record)
    result = settled(client, record)
    assert result["native_status"] == "success", result
    save(graph, result)


def test_native_stream_reconnect_does_not_submit_another_run(environment):
    client, record = prepare(environment)
    started = start(client, record)
    path = f"/v1/manager/agent-executions/{record.run_id}/events"
    response = client.get(path)
    assert response.status_code == 200 and "event:" in response.text, response.text
    ids = [line[4:] for line in response.text.splitlines() if line.startswith("id: ")]
    assert ids, response.text
    rejoined = client.get(path, headers={"last-event-id": ids[-1]})
    assert rejoined.status_code == 200
    final = settled(client, record)
    assert final["native_run_id"] == started["native_run_id"]
    native = get_sync_client(
        url=os.environ["STOREOS_P3_SERVER_URL"],
        headers={
            "authorization": "Bearer " + token(),
            "x-storeos-storage-ref": record.run_id,
        },
    )
    assert len(native.runs.list(record.thread_id)) == 1
    save("stream", {"run_id": record.run_id, "event_ids": ids, "final": final})


def test_actual_next_bff_intake_read_and_stream(environment):
    if os.environ.get("STOREOS_P3_WEB_URL") != "http://127.0.0.1:23099":
        pytest.skip("requires explicit synthetic Next dev server")
    import base64
    import hashlib
    import hmac

    seoul, record = prepare(environment)

    def encoded(value):
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    body = encoded(
        json.dumps(
            {
                "actorId": record.actor_id,
                "tenantId": record.tenant_id,
                "role": "owner",
                "accessToken": token(),
            }
        ).encode()
    )
    signed = (
        body + "." + encoded(hmac.new(b"p3-local-e2e-only", body.encode(), hashlib.sha256).digest())
    )
    with httpx.Client(
        base_url=os.environ["STOREOS_P3_WEB_URL"],
        timeout=60,
        cookies={"storeos_e2e_session": signed},
        trust_env=False,
    ) as web:
        response = web.post(
            "/api/manager/agent-executions",
            headers={
                "idempotency-key": "client:" + record.run_id,
            },
            json={"source_run_id": record.run_id},
        )
        assert response.status_code == 202, response.text
        final = settled(seoul, record)
        read = web.get("/api/manager/agent-executions/" + record.run_id)
        assert read.status_code == 200 and read.json()["native_run_id"] == final["native_run_id"]
        streamed = web.get("/api/manager/agent-executions/" + record.run_id + "/events")
        assert streamed.status_code == 200 and "event:" in streamed.text
        assert not any("grant" in key for key in streamed.headers)
        save(
            "bff",
            {
                "run_id": record.run_id,
                "final": final,
                "read_status": read.status_code,
                "stream_status": streamed.status_code,
            },
        )


def test_native_tickets_reject_wrong_thread_graph_input_and_reuse(environment):
    from langgraph_sdk.errors import NotFoundError
    from src.infrastructure.agent_execution.authority import ExecutionAuthority
    from src.infrastructure.agent_execution.ledger import SqliteExecutionLedger

    client, record = prepare(environment)
    ledger = SqliteExecutionLedger(environment.parent / "receipts.sqlite", evaluation_only=True)
    ledger.admit(record, "attack-key:" + record.run_id)
    authority = ExecutionAuthority(
        key=b"p3-synthetic-authority-key-32-bytes-only",
        ledger=ledger,
        current=lambda old: record,
        clock=lambda: datetime.fromisoformat(
            json.loads(environment.read_text(encoding="utf-8"))["now"]
        ),
    )

    def native(ticket):
        return get_sync_client(
            url=os.environ["STOREOS_P3_SERVER_URL"],
            headers={
                "x-storeos-storage-ref": record.run_id,
                "x-storeos-execution-grant": ticket,
            },
        )

    thread = authority.issue(record, "thread", None)
    with pytest.raises(NotFoundError):
        native(thread.token).threads.create(thread_id=str(uuid4()))
    assert not ledger.operation(thread.operation_id).consumed
    native(thread.token).threads.create(thread_id=record.thread_id)
    payload = {
        "input": json.loads(environment.read_text(encoding="utf-8"))["payloads"][record.run_id],
        "command": None,
        "context": {"store_id": record.store_id},
        "config": {"recursion_limit": 150},
    }
    op = authority.issue(record, "start", payload)
    api = native(op.token)
    for graph, changed in [
        ("patrol", payload),
        ("manager", {**payload, "input": {"messages": []}}),
        ("manager", {**payload, "context": {"store_id": str(uuid4())}}),
    ]:
        with pytest.raises(NotFoundError):
            api.runs.create(record.thread_id, graph, **changed)
        assert not ledger.operation(op.operation_id).consumed
    api.runs.create(record.thread_id, "manager", **payload)
    with pytest.raises(NotFoundError):
        api.runs.create(record.thread_id, "manager", **payload)
    result = settled(client, record)
    assert result["native_status"] == "success"
    save("native-authority", result)


def test_lost_native_ack_is_reconciled_without_creating_again(environment):
    client, record = prepare(environment)
    data = json.loads(environment.read_text(encoding="utf-8"))
    data.setdefault("lost_ack", []).append(record.run_id)
    replace_json(environment, data)
    first = start(client, record)
    assert first["delivery"] == "unconfirmed"
    reconciled = settled(client, record)
    retry = start(client, record)
    assert retry["native_run_id"] == reconciled["native_run_id"]
    native = get_sync_client(
        url=os.environ["STOREOS_P3_SERVER_URL"],
        headers={
            "authorization": "Bearer " + token(),
            "x-storeos-storage-ref": record.run_id,
        },
    )
    assert len(native.runs.list(record.thread_id)) == 1
    save("lost-ack", {"first": first, "final": reconciled, "retry": retry})


def test_public_stop_closes_a_paused_run_before_native_cancel(environment):
    from src.infrastructure.agent_execution.ledger import SqliteExecutionLedger

    client, record = prepare(environment, graph="concierge")
    start(client, record)
    paused = settled(client, record, interrupted=True)
    approval = client.post("/synthetic/approvals/" + record.run_id).json()["approval_id"]
    stopped = client.post(f"/v1/manager/agent-executions/{record.run_id}/stop")
    assert stopped.status_code == 200 and stopped.json()["stop_requested"]
    assert not stopped.json()["effects_rolled_back"]
    blocked = client.post(
        f"/v1/manager/agent-executions/{record.run_id}/resume", json={"approval_id": approval}
    )
    assert blocked.status_code == 404
    ledger = SqliteExecutionLedger(environment.parent / "receipts.sqlite", evaluation_only=True)
    assert ledger.stopped(record.run_id)
    cancel = next(op for op in ledger.operations(record.run_id) if op.action == "cancel")
    assert cancel.sending and cancel.consumed
    save(
        "public-stop",
        {
            "paused": paused,
            "receipt": stopped.json(),
            "cancel_consumed": cancel.consumed,
            "resume_status": blocked.status_code,
        },
    )
