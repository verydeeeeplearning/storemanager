"""독립 worker 프로세스→Native 배경 실행→서울 결과 저장을 실제 HTTP로 대조합니다."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from test.integration.agents import test_plan76_execution_server as p3
from test.support.plan76_p3_files import replace_json

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/release/plan76/p5/evidence/local-server"


@pytest.fixture(scope="module")
def environment():
    if os.environ.get("STOREOS_P5_SYNTHETIC_SERVER") != "1":
        pytest.skip("requires explicit P5 local synthetic servers")
    return httpx.Client(
        base_url="http://127.0.0.1:20389",
        trust_env=False,
        timeout=30,
        headers={"authorization": "Bearer " + p3.token()},
    )


def process_environment():
    env = os.environ.copy()
    env.update(
        STOREOS_P2_SYNTHETIC_SERVER="1",
        STOREOS_P3_SYNTHETIC_SERVER="1",
        STOREOS_P4_SYNTHETIC_SERVER="1",
        STOREOS_P5_SYNTHETIC_SERVER="1",
        STOREOS_P2_SEOUL_URL="http://127.0.0.1:20389",
        PYTHONUTF8="1",
        STOREOS_P2_SOURCE_FILE=str(ROOT / "tmp/plan76-p5-20261103/sources.json"),
        STOREOS_P3_LEDGER=str(ROOT / "tmp/plan76-p5-20261103/receipts.sqlite"),
        STOREOS_P4_SCRATCH=str(ROOT / "tmp/plan76-p5-20261103"),
        STOREOS_P5_SCRATCH=str(ROOT / "tmp/plan76-p5-20261103"),
        LANGSMITH_TRACING="false",
        LANGSMITH_TRACING_V2="false",
        LANGCHAIN_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        STOREOS_TRACE_SINK="none",
    )
    for name in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
    ):
        env.pop(name, None)
    return env


def process_pass():
    env = process_environment()
    result = subprocess.run(
        ["uv", "run", "--frozen", "--no-sync", "python", "-m", "test.support.plan76_p5_pass"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode in {0, 1}, result.stderr
    with (OUT / "worker-processes.jsonl").open("a", encoding="utf-8") as file:
        file.write(
            json.dumps({"exit": result.returncode, "stderr": result.stderr}, ensure_ascii=False)
            + "\n"
        )
    return result.returncode


@pytest.mark.parametrize(
    "mode", ["normal", "lost_native_ack", "lost_projection_ack", "budget", "stop_after_model"]
)
def test_background_pass_restart_receipts_and_result_visibility(environment, mode):
    client = environment
    record = client.post("/synthetic/p5/enqueue", json={"mode": mode}).json()
    process_pass()
    native = p3.settled(client, type("Record", (), record)())
    process_pass()
    process_pass()
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    (OUT / (mode + ".json")).write_text(
        json.dumps(
            {"record": record, "final": native, "business": stored}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    assert stored["receipt"]
    if mode in {"budget", "stop_after_model"}:
        assert not stored["answers"]
        assert stored["status"] == ("cancelled" if mode == "stop_after_model" else "failed")
    else:
        assert stored["status"] == "completed" and len(stored["answers"]) == 1
        assert stored["answers"][0][0] == "synthetic draft stored"
        assert stored["provider_calls"] == 2


def test_dossier_outlives_the_intake_worker_and_materializes_once(environment):
    client = environment
    record = client.post("/synthetic/p5/enqueue", json={"kind": "dossier"}).json()
    process_pass()
    assert client.get("/synthetic/p5/work/" + record["run_id"]).json()["receipt"] is None
    native = p3.settled(client, type("Record", (), record)())
    assert native["native_status"] == "success", native
    process_pass()
    process_pass()
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    (OUT / "dossier.json").write_text(
        json.dumps(
            {"record": record, "final": native, "business": stored}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    assert stored["status"] == "completed"
    assert len(stored["dossier_results"]) == len(stored["artifacts"]) == 1


def test_schedule_utc_and_kst_reuse_one_source_and_one_native_run(environment):
    client = environment
    a = client.post("/synthetic/p5/schedule", json={"at": "2026-11-02T15:00:00+00:00"}).json()
    b = client.post("/synthetic/p5/schedule", json={"at": "2026-11-03T00:00:00+09:00"}).json()
    assert a["record"]["run_id"] == b["record"]["run_id"]
    assert a["report"]["fired"] == b["report"]["fired"] == 1
    record = a["record"]
    process_pass()
    native = p3.settled(client, type("Record", (), record)())
    process_pass()
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    (OUT / "schedule.json").write_text(
        json.dumps(
            {
                "record": record,
                "final": native,
                "business": stored,
                "scheduled_inputs": ["2026-11-02T15:00:00+00:00", "2026-11-03T00:00:00+09:00"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    assert stored["provider_calls"] == 2 and len(stored["answers"]) == 1


def test_read_ticket_on_real_native_api_cannot_mutate_state(environment):
    from unittest.mock import patch

    from langgraph_sdk import get_sync_client
    from src.infrastructure.agent_execution.authority import FrozenExecution

    with patch.dict(os.environ, process_environment(), clear=True):
        from test.support.plan76_p5_seoul import p3 as seoul

    record = FrozenExecution.parse(
        json.loads((OUT / "normal.json").read_text(encoding="utf-8"))["record"]
    )
    op = seoul.authority.issue(record, "read", None)
    client = get_sync_client(
        url="http://127.0.0.1:20288",
        headers={"x-storeos-storage-ref": record.run_id, "x-storeos-execution-grant": op.token},
    )
    assert client.threads.get_state(record.thread_id)["values"]["messages"]
    from langgraph_sdk.errors import NotFoundError

    statuses = []
    for mutate in (
        lambda: client.runs.create(
            record.thread_id, "manager", input=seoul.source()["payloads"][record.run_id]
        ),
        lambda: client.threads.update_state(record.thread_id, values={"messages": []}),
    ):
        with pytest.raises(NotFoundError):
            mutate()
        statuses.append("rejected")
    assert not seoul.ledger.operation(op.operation_id).consumed
    assert len(client.runs.list(record.thread_id)) == 1
    (OUT / "read-only.json").write_text(
        json.dumps(
            {
                "scope_run_id": record.run_id,
                "mutations": statuses,
                "read_succeeded": True,
                "read_operation_consumed": False,
            }
        ),
        encoding="utf-8",
    )


def test_real_interrupt_waits_without_another_run_or_projection(environment):
    client = environment
    record = client.post("/synthetic/p5/enqueue", json={"kind": "concierge"}).json()
    process_pass()
    for _ in range(100):
        native = client.get("/v1/manager/agent-executions/" + record["run_id"]).json()
        if any(task.get("interrupts") for task in native.get("tasks", [])):
            break
        time.sleep(0.05)
    process_pass()
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    (OUT / "approval.json").write_text(
        json.dumps(
            {"record": record, "final": native, "business": stored}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    assert native["native_status"] in {"success", "interrupted"}
    assert any(task.get("interrupts") for task in native["tasks"])
    assert native["next"] and stored["receipt"] is None
    assert not stored["answers"]


def test_version_change_after_native_success_prevents_business_publication(environment):
    client = environment
    record = client.post("/synthetic/p5/enqueue", json={"kind": "dossier"}).json()
    process_pass()
    native = p3.settled(client, type("Record", (), record)())
    source_path = ROOT / "tmp/plan76-p5-20261103/sources.json"
    data = json.loads(source_path.read_text(encoding="utf-8"))
    data["records"][record["run_id"]]["run_version"] = 2
    replace_json(source_path, data)
    assert process_pass() == 1
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    (OUT / "version.json").write_text(
        json.dumps(
            {"record": record, "final": native, "business": stored}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    assert native["native_status"] == "success"
    assert stored["receipt"] is None and not stored["artifacts"] and not stored["dossier_results"]


def test_stopping_a_real_pending_interrupt_settles_cancellation(environment, monkeypatch):
    client = environment
    record = client.post("/synthetic/p5/enqueue", json={"kind": "concierge"}).json()
    # Restrict this additional evaluation to its newly owned source. Prior paused
    # evidence stays unchanged after the local in-memory server was restarted.
    monkeypatch.setenv("STOREOS_P5_ACTIVE_WORK", record["run_id"])
    process_pass()
    for _ in range(100):
        native = client.get("/v1/manager/agent-executions/" + record["run_id"]).json()
        if any(task.get("interrupts") for task in native.get("tasks", [])):
            break
        time.sleep(0.05)
    assert any(task.get("interrupts") for task in native["tasks"])
    stopped = client.post("/v1/manager/agent-executions/" + record["run_id"] + "/stop")
    assert stopped.status_code == 200, stopped.text
    assert process_pass() == 0
    stored = client.get("/synthetic/p5/work/" + record["run_id"]).json()
    after = client.get("/v1/manager/agent-executions/" + record["run_id"]).json()
    (OUT / "stopped-interrupt.json").write_text(
        json.dumps(
            {"record": record, "final": after, "before_stop": native, "business": stored},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    assert stored["status"] == "cancelled" and stored["receipt"]
    assert not stored["answers"]


def test_unstarted_admitted_source_can_be_cancelled_without_a_native_run(environment, monkeypatch):
    from unittest.mock import patch

    from src.infrastructure.agent_execution.authority import FrozenExecution

    client = environment
    record = client.post("/synthetic/p5/enqueue", json={}).json()
    monkeypatch.setenv("STOREOS_P5_ACTIVE_WORK", record["run_id"])
    with patch.dict(os.environ, process_environment(), clear=True):
        from test.support.plan76_p5_seoul import p3 as seoul
    frozen = FrozenExecution.parse(record)
    seoul.ledger.admit(frozen, "agent-dispatch:" + frozen.run_id)
    response = client.post("/v1/manager/agent-executions/" + frozen.run_id + "/stop")
    assert response.status_code == 200, response.text
    assert process_pass() == 0
    stored = client.get("/synthetic/p5/work/" + frozen.run_id).json()
    assert not seoul.ledger.operations(frozen.run_id)
    assert stored["status"] == "cancelled" and stored["receipt"]
    assert not stored["answers"] and stored["provider_calls"] == 0
    (OUT / "unstarted-stop.json").write_text(
        json.dumps(
            {
                "record": record,
                "business": stored,
                "native_operations": [],
                "native_run_created": False,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
