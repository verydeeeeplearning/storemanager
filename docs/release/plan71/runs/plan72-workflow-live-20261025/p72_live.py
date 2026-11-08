"""PLAN_72 Phase 7 local acceptance driver on the 55578 copy.

Product API and worker own execution.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path("C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저")
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_BEARER_TOKEN,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    refresh_runtime_routes,
)
from src.infrastructure.runtime.executable_digest import current_executable_digest  # noqa: E402

STATE = OUT / "worker-state"
ADMIN = "postgresql://postgres:postgres@127.0.0.1:55578/storeos_dev"
ENV = Path("C:/Users/aquap/Desktop/내 가게 매니저/.env")
API = "http://127.0.0.1:33384"
KST = ZoneInfo("Asia/Seoul")
# The first registration (v1) preceded the 2026-10-25 grounding notice fix; v2 follows it.
REGISTRATION = "runtime-registration-v2.json"
QUESTION = "오늘 바로 발주를 검토해야 하나요?"


def write(name, value):
    path = OUT / name
    assert not path.exists(), f"Preserve prior receipt: {name}"
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )


def read(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def rows(statement, values=()):
    with psycopg.connect(ADMIN, row_factory=dict_row) as db:
        db.execute("SET TRANSACTION READ ONLY")
        return db.execute(statement, values).fetchall()


def api(method, path, body=None, key=None):
    headers = {"Authorization": "Bearer " + DEV_BEARER_TOKEN}
    if key:
        headers["Idempotency-Key"] = key
    response = httpx.request(method, API + path, headers=headers, json=body, timeout=45)
    if response.status_code >= 400:
        print(response.status_code, response.text[:2000])
    response.raise_for_status()
    return response.json()


def configure(record=False):
    evaluation.prepare_environment(mode="live", admin_dsn=ADMIN, env_file=ENV, max_turns=12)
    os.environ["DEEPSEEK_MAX_RETRIES"] = "0"
    os.environ["STOREOS_PHONE_HASH_PEPPER"] = "avatar-local-synthetic-pepper-20261023"
    paths = ([str(OUT / "recorder")] if record else []) + [str(ROOT)]
    os.environ["PYTHONPATH"] = os.pathsep.join(paths)


def financial():
    cap = rows(
        "SELECT monthly_model_budget_krw FROM tenant_policies WHERE tenant_id=%s", (DEV_TENANT_ID,)
    )[0]["monthly_model_budget_krw"]
    sums = rows(
        "SELECT coalesce(sum(reserved_cost_krw),0) reserved, "
        "coalesce(sum(actual_cost_krw),0) actual "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    )[0]
    return {"cap": int(cap), "reserved": int(sums["reserved"]), "actual": int(sums["actual"])}


def serve():
    configure()
    import uvicorn
    from scripts.dev.run_local_dev_api import build_local_dev_app

    uvicorn.run(build_local_dev_app(), host="127.0.0.1", port=33384, log_level="warning")


def refresh():
    assert not rows(
        "SELECT message_id FROM agent_message_processing WHERE status NOT IN ('completed','failed')"
    )
    with psycopg.connect(ADMIN) as db:
        updated = refresh_runtime_routes(db.cursor())
    write(
        REGISTRATION,
        {
            "at": datetime.now(UTC),
            "digest": current_executable_digest(),
            "updated": updated,
            "financial": financial(),
            "model_calls": 0,
        },
    )
    print(json.dumps({"updated": updated, "model_calls": 0}))


def seed():
    """Synthetic stock through the product inventory API: beans is due today, salt is healthy."""
    tag = str(uuid4())
    for sku in ("beans", "salt"):
        api(
            "PUT",
            f"/v1/inventory/policies/{sku}",
            {
                "storeId": DEV_STORE_ID,
                "expectedVersion": 0,
                "unit": "kg",
                "targetCoverDays": 7,
                "safetyStockUnits": 2,
                "leadTimeDays": 2,
                "packSize": 1,
                "minOrderQty": 0,
                "supplierId": "synthetic-supplier",
                "freshnessMaxHours": 72,
                "idempotencyKey": f"plan72-policy-{sku}-{tag}",
            },
        )
    snapshot = api(
        "POST",
        "/v1/inventory/snapshots",
        {
            "storeId": DEV_STORE_ID,
            "observedAt": (datetime.now(UTC) - timedelta(minutes=30)).isoformat(),
            "sourceMode": "USER_INPUT",
            "sourceWatermark": f"plan72-count:{tag}",
            "idempotencyKey": f"plan72-count-{tag}",
            "snapshotBasis": "physical_count",
            "expectedLedgerRevision": 0,
            "lines": [
                {
                    "sku": "beans",
                    "quantity": "1",
                    "unit": "kg",
                    "dailyUsageUnits": 1.0,
                    "unitCostKrw": 1000,
                    "confidence": 0.9,
                },
                {
                    "sku": "salt",
                    "quantity": "500",
                    "unit": "kg",
                    "dailyUsageUnits": 1.0,
                    "unitCostKrw": 100,
                    "confidence": 0.9,
                },
            ],
        },
    )
    status = api("GET", f"/v1/inventory/status?store_id={DEV_STORE_ID}")
    write(
        "inventory-seeded.json", {"at": datetime.now(UTC), "snapshot": snapshot, "status": status}
    )
    print(json.dumps({"snapshot": snapshot.get("status"), "items": len(status.get("items", []))}))


def prepare():
    baseline = financial()
    assert baseline == {"cap": 1700, "reserved": 1321, "actual": 313}, baseline
    digest = current_executable_digest()
    assert digest == read(REGISTRATION)["digest"]
    content = {
        "schema_version": 1,
        "title": "재고 부족 확인 · 합성 매장",
        "trigger": {"kind": "manual"},
        "nodes": [{"id": "start", "type": "start", "label": "시작", "parameters": {}}],
        "edges": [],
    }
    intent = {"create": str(uuid4()), "conversation": str(uuid4())}
    write("prepare-intent.json", intent)
    workflow = api(
        "POST",
        f"/v1/manager/workflows?store_id={DEV_STORE_ID}",
        {"command_id": intent["create"], "definition": content, "layout": {"positions": []}},
    )
    conversation = api(
        "POST", "/v1/manager/conversations", {"store_ids": [DEV_STORE_ID]}, intent["conversation"]
    )
    write(
        "prepared.json",
        {
            "at": datetime.now(UTC),
            "workflow": workflow,
            "conversation": conversation,
            "digest": digest,
            "financial": baseline,
            "boundary": "55578 copy; actual API/PG/RLS, detached worker, DeepSeek, "
            "existing Langfuse; "
            "synthetic identity and facts; Decision mode off as in the evaluation environment.",
        },
    )
    print(
        json.dumps(
            {
                "workflow_id": workflow["workflow_id"],
                "conversation_id": conversation["conversation_id"],
            }
        )
    )


def author(minutes):
    prepared = read("prepared.json")
    wid = prepared["workflow"]["workflow_id"]
    workflow = api("GET", f"/v1/manager/workflows/{wid}?store_id={DEV_STORE_ID}")
    conversation = api(
        "GET", f"/v1/manager/conversations/{prepared['conversation']['conversation_id']}"
    )
    now = datetime.now(KST)
    due = (now + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
    prompt = (
        "이 빈 업무 흐름을 재고 부족 확인 흐름으로 만들어 줘. "
        "재고 자료를 읽고, 재주문 시점이 된 부족 품목 수를 "
        "센 다음, 원천 대조로 결과를 확인해 줘. "
        f"그다음 Decision 분기로 '{QUESTION}'를 물어서 예이면 바로 앱 알림, "
        "아니요이면 기록용 앱 알림으로 보내 줘. "
        f"매일 한국 시간 {due:%H:%M}에 자동으로 하도록 설정해 줘. "
        "저장한 흐름을 부족 품목 1개와 Decision 답 예로 "
        "먼저 모의 실행해 보고, 문제가 없으면 바로 이 방식으로 맡길게. "
        "지금 실제 업무를 수동 실행하지는 마. "
        "저장한 버전과 모의 결과, 다음 예약을 알려 줘."
    )
    intent = {"client": str(uuid4()), "key": str(uuid4()), "message": prompt, "due": due}
    write("author-intent.json", intent)
    receipt = api(
        "POST",
        f"/v1/manager/conversations/{conversation['conversation_id']}/messages",
        {
            "client_message_id": intent["client"],
            "message": prompt,
            "expected_version": conversation["version"],
            "selected_store_id": DEV_STORE_ID,
            "selected_workflow_id": wid,
            "expected_workflow_revision": workflow["draft_revision"],
        },
        intent["key"],
    )
    write(
        "author-request.json",
        {
            "at": datetime.now(UTC),
            "receipt": receipt,
            "prompt": prompt,
            "message_id": receipt["message_id"],
        },
    )
    print(json.dumps({"message_id": receipt["message_id"], "due": due.isoformat()}))


def reschedule(minutes):
    """GUI-equivalent: save the same steps with a new daily time, then activate it.

    No model call.
    """
    prepared = read("prepared.json")
    wid = prepared["workflow"]["workflow_id"]
    workflow = api("GET", f"/v1/manager/workflows/{wid}?store_id={DEV_STORE_ID}")
    due = (datetime.now(KST) + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
    definition = json.loads(json.dumps(workflow["definition"]))
    definition["trigger"] = {**definition["trigger"], "time": f"{due:%H:%M}"}
    intent = {"draft": str(uuid4()), "activate": str(uuid4()), "due": due, "before": workflow}
    write("reschedule-intent.json", intent)
    saved = api(
        "PATCH",
        f"/v1/manager/workflows/{wid}/draft?store_id={DEV_STORE_ID}",
        {
            "command_id": intent["draft"],
            "expected_revision": workflow["draft_revision"],
            "definition": definition,
        },
    )
    active = api(
        "POST",
        f"/v1/manager/workflows/{wid}/activate?store_id={DEV_STORE_ID}",
        {
            "command_id": intent["activate"],
            "draft_revision": saved["draft_revision"],
            "expected_active_revision": workflow["active_revision"],
            "expected_control_version": saved["control_version"],
        },
    )
    write(
        "rescheduled.json",
        {"at": datetime.now(UTC), "saved": saved, "active": active, "financial": financial()},
    )
    print(
        json.dumps(
            {
                "draft": saved["draft_revision"],
                "active": active["active_revision"],
                "schedule": active["schedule"],
            }
        )
    )


def control(command):
    configure(record=command in {"start", "restart"})
    prepared = read("prepared.json")
    if command in {"start", "restart"}:
        assert read(REGISTRATION)["digest"] == current_executable_digest(), (
            "Source changed after preflight"
        )
    args = [
        sys.executable,
        str(ROOT / "scripts/workers/run_store_workflow_worker.py"),
        command,
        "--tenant",
        DEV_TENANT_ID,
        "--store",
        DEV_STORE_ID,
        "--workflow",
        prepared["workflow"]["workflow_id"],
        "--state-dir",
        str(STATE),
        "--interval",
        "3",
        "--max-model-calls",
        "12",
        "--max-output-tokens",
        "2048",
        "--max-cost-krw",
        "100",
        "--timeout",
        "0",
    ]
    result = subprocess.run(
        args, cwd=ROOT, env=os.environ, capture_output=True, text=True, encoding="utf-8", timeout=25
    )
    if result.stderr:
        print(result.stderr)
    print(result.stdout.strip())
    if command in {"start", "restart"}:
        assert result.returncode == 0


def host():
    """Run the shipped worker host in the foreground of a harness-managed background task.

    The detached host from `start` disappeared without running its cleanup (2026-10-25 21:20:56),
    while the harness-managed API kept running. The host code, scope and limits are unchanged.
    """
    configure(record=True)
    prepared = read("prepared.json")
    assert read(REGISTRATION)["digest"] == current_executable_digest(), (
        "Source changed after preflight"
    )
    nonce = str(uuid4())
    args = [
        sys.executable,
        str(ROOT / "scripts/workers/run_store_workflow_worker.py"),
        "host",
        "--tenant",
        DEV_TENANT_ID,
        "--store",
        DEV_STORE_ID,
        "--workflow",
        prepared["workflow"]["workflow_id"],
        "--state-dir",
        str(STATE),
        "--interval",
        "3",
        "--nonce",
        nonce,
        "--max-model-calls",
        "12",
        "--max-output-tokens",
        "2048",
        "--max-cost-krw",
        "100",
    ]
    print(json.dumps({"host_nonce": nonce}), flush=True)
    raise SystemExit(subprocess.run(args, cwd=ROOT, env=os.environ).returncode)


def inspect():
    prepared = read("prepared.json")
    wid = prepared["workflow"]["workflow_id"]
    workflow = api("GET", f"/v1/manager/workflows/{wid}?store_id={DEV_STORE_ID}")
    messages = api(
        "GET", f"/v1/manager/conversations/{prepared['conversation']['conversation_id']}/messages"
    )
    result = {
        "at": datetime.now(UTC),
        "financial": financial(),
        "workflow": workflow,
        "changes": api("GET", f"/v1/manager/workflows/{wid}/changes?store_id={DEV_STORE_ID}"),
        "trials": api("GET", f"/v1/manager/workflows/{wid}/trials?store_id={DEV_STORE_ID}"),
        "runs": api("GET", f"/v1/manager/workflows/{wid}/runs?store_id={DEV_STORE_ID}"),
        "messages": messages,
        "worker": api("GET", f"/v1/manager/workflow-capabilities?store_id={DEV_STORE_ID}")[
            "execution_worker"
        ],
    }
    file = "status-" + datetime.now(UTC).strftime("%H%M%S%f") + ".json"
    write(file, result)
    print(
        json.dumps(
            {
                "file": file,
                "financial": result["financial"],
                "state": workflow["state"],
                "draft": workflow["draft_revision"],
                "active": workflow["active_revision"],
                "schedule": workflow["schedule"],
                "valid": workflow["validation"]["valid"],
                "changes": [
                    (c.get("status"), c.get("result_revision"))
                    for c in result["changes"].get("changes", [])
                ],
                "trials": len(result["trials"]["trials"]),
                "runs": [
                    (r["run_id"], r["status"], (r.get("result") or {}).get("reason_codes"))
                    for r in result["runs"]["runs"]
                ],
                "worker": result["worker"],
                "messages": [
                    {"role": m["role"], "text": m.get("text"), "processing": m.get("processing")}
                    for m in messages["items"]
                ],
            },
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "serve",
            "refresh",
            "seed",
            "prepare",
            "author",
            "reschedule",
            "start",
            "host",
            "status",
            "stop",
            "inspect",
        ],
    )
    parser.add_argument("--minutes", type=int, default=10)
    args = parser.parse_args()
    if args.action in {"start", "status", "stop"}:
        control(args.action)
    elif args.action == "author":
        author(args.minutes)
    elif args.action == "reschedule":
        reschedule(args.minutes)
    else:
        globals()[args.action]()
