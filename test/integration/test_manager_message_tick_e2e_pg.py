"""PLAN68 M1 text path: accepted TASK message -> /tick -> interpretation -> plan -> review answer.

Real pieces: due-message discovery, the actual run factory with dev-only mgr01
admission, the tick claim/lease loop, RunContextResolver, both manager consumers,
private work evidence, settlement and publication.

🔒 **Fixed-model evidence.** The model is a deterministic Gateway that only picks
server-supplied options from the request. This proves the wiring and the durable
contract, not model quality, a live provider, a customer or a deployment.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
import src.infrastructure.composition as composition
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.composition.runtime import (
    build_agent_tick_driver,
    build_manager_message_runtime,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.executable_digest import current_executable_digest

from test.conftest import _ADMIN_DSN, _APP_DSN
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_work_evidence_pg import seed_margin

pytestmark = pytest.mark.integration

MODEL = "deepseek-v4-flash"
KEY = b"synthetic-manager-validation-key!"
BUNDLE = {
    "graph_version": "graph-v1",
    "executable_digest": "sha256:" + ("1" * 64),
    "prompt_version": "prompt-v1",
    "agent_version": "agent-v1",
    "tool_registry_version": "tools-v1",
    "model_policy_version": "model-policy-v1",
    "policy_version": "policy-v1",
    "okf_commit_sha": "okf-v1",
    "ruleset_version": "rules-v1",
}


class FixedModelGateway:
    """Test-only fake: answers with options the server put in the request; records each stage."""

    def __init__(
        self, *, extra_items: tuple[dict[str, Any], ...] = (), with_task: bool = True
    ) -> None:
        self.stages: list[str] = []
        self.extra_items = extra_items
        self.with_task = with_task

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        output_schema = request.tool_schemas[-1]["function"]["name"]
        payload = json.loads(request.raw_payload["messages"][-1]["content"])
        if output_schema == "ManagerInterpretationOutput":
            self.stages.append("interpret")
            store_ref = payload["target_options"][0]["option_ref"]
            task = {
                "kind": "task",
                "workload": "margin",
                "work_summary": "오늘 상품별 마진을 확인합니다.",
                "target_tokens": [store_ref],
                "ambiguity_codes": [],
                "due_at": None,
                "business_date": "2026-07-14",
            }
            # "$store" stands for the store option the server put in this request.
            extra = [
                {
                    **item,
                    "target_tokens": [
                        store_ref if t == "$store" else t for t in item["target_tokens"]
                    ],
                }
                for item in self.extra_items
            ]
            arguments: dict[str, Any] = {"items": [task, *extra] if self.with_task else extra}
        elif output_schema == "ManagerNextActionOutput":
            self.stages.append("plan")
            arguments = {
                "action_kind": "propose_action",
                "basis_refs": [payload["facts"][-1]["ref"]],
                "tool_name": None,
                "arguments": {},
                "expected_result_ref": payload["expected_results"][0],
                "reason_code": "review_needed",
                "confidence_basis": "observed",
                "missing_inputs": [],
                "wait_condition": None,
                "next_check_at": None,
            }
        else:
            raise AssertionError(f"unexpected manager output schema {output_schema}")
        return SimpleNamespace(
            decision="EXECUTE",
            output_ref="",
            tool_calls=(
                ModelToolCall(name=output_schema, arguments=arguments, call_id=str(uuid4())),
            ),
        )


def _forbidden(*_args: object, **_kwargs: object) -> Any:
    raise AssertionError("a private manager run reached the legacy driver")


@pytest.fixture
def start_worker(env, monkeypatch, admin_conn_factory) -> Callable[..., tuple[Any, Any]]:
    tenant = env["access"].tenant_id
    admin = env["admin"]
    admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb([MODEL]), Jsonb(["manager_margin_evidence", "manager_margin_compute"])),
    )
    admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mgr01','mgr01-v1',"
        "'known_good',100,%s,%s)",
        (tenant, Jsonb(BUNDLE), MODEL),
    )
    admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), tenant),
    )
    admin.execute(
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s)",
        (tenant, KEY),
    )
    seed_margin(env)
    for name, value in {
        "APP_ENV": "dev",
        "STOREOS_APP_DSN": _APP_DSN,
        "MANAGER_MESSAGE_MAINTENANCE_DSN": _ADMIN_DSN,
        "MANAGER_RUN_ADMISSION": "dev",
        "MANAGER_MESSAGE_PROCESSING_ENABLED": "1",
        "MANAGER_INTENTS_ENABLED": "1",
        "MANAGER_DECISIONS_ENABLED": "1",
        "MANAGER_DECISION_VALIDATION_KEYS_JSON": json.dumps({tenant: KEY.hex()}),
        "MANAGER_SOURCE_FRESHNESS_SECONDS": "3600",
        "MANAGER_RETENTION_POLICY_REF": "retention:synthetic-intake-test",
        "MANAGER_RETENTION_SECONDS": "3600",
        "RUNTIME_CANARY_SALT_VERSION": "synthetic-v1",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(composition.config, "_list_tenant_ids", lambda _factory: [tenant])
    return lambda gateway=None: _start_worker(env["app"], admin_conn_factory, gateway)


def _artifacts() -> RuntimeArtifactResolver:
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "synthetic-m1",
                "artifacts": [
                    {
                        "artifact_ref": "mgr01-v1",
                        "capability": "mgr01",
                        "model_name": MODEL,
                        **BUNDLE,
                    }
                ],
            }
        )
    )


def manager_runtime(app_factory: Any, gateway: Any, worker_id: str = "tick-e2e") -> Any:
    manager = build_manager_message_runtime(
        app_factory, artifacts=_artifacts(), mcp_runtime=None, gateway=gateway, worker_id=worker_id
    )
    assert manager is not None, "dev admission with every manager owner must assemble"
    return manager


def _start_worker(
    app_factory: Any, admin_factory: Any, gateway: FixedModelGateway | None = None
) -> tuple[Any, FixedModelGateway]:
    """Simulate a worker restart in this interpreter: new objects and owner, only DB state."""
    gateway = gateway or FixedModelGateway()
    manager = manager_runtime(app_factory, gateway)
    driver = build_agent_tick_driver(
        resolve_context=RunContextResolver(
            run_store=PostgresRunStateStore(app_factory),
            staged_admission=manager.staged_admission,
        ).resolve,
        approvals=None,
        gateway=gateway,
        instruction_for=_forbidden,
        checkpointer_for=_forbidden,
        prepared_decision_for=_forbidden,
        kernel_tools_for=_forbidden,
        manager_intake_for=manager.intake_for,
        manager_plan_for=manager.plan_for,
    )
    runner = build_tick_runtime(
        app_factory=app_factory,
        admin_factory=admin_factory,
        driver=driver,
        dispatcher=lambda ref: ref,
        artifact_resolver=_artifacts(),
        manager_messages=manager,
    )
    assert runner is not None
    return runner, gateway


def _receipt(env) -> dict[str, Any]:
    return (
        env["admin"]
        .execute(
            "SELECT status,result_message_id,error_code FROM agent_message_processing "
            "WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )


def _count(env, table: str, where: str = "") -> int:
    return env["admin"].execute(f"SELECT count(*) n FROM {table} {where}").fetchone()["n"]


def _tick_until_completed(env, runner, *, attempts: int) -> dict[str, Any]:
    """Run ticks until the receipt completes; return the last tick report."""
    report: dict[str, Any] = {}
    for _ in range(attempts):
        report = runner()
        if _receipt(env)["status"] == "completed":
            break
    return report


def test_task_message_is_interpreted_planned_and_published_by_the_tick(env, start_worker):
    runner, gateway = start_worker()
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", (receipt, report["manager_message_errors"])
    assert gateway.stages == ["interpret", "plan"]
    assert _count(env, "graph_runs", "WHERE capability='mgr01'") == 2
    assert _count(env, "agent_conversation_messages", "WHERE role='assistant'") == 1
    assert _count(env, "agent_intent_drafts") == 1
    assert _count(env, "agent_action_decisions") == 1
    # A review answer is not accepted work, an effect, or an outbound message.
    for table in ("manager_cases", "agent_responsibilities", "outbox"):
        assert _count(env, table) == 0
    replay = runner()
    assert gateway.stages == ["interpret", "plan"], "a completed receipt must not call the model"
    assert _receipt(env) == receipt
    assert replay["manager_message_errors"] == []


def test_default_api_lists_and_confirms_the_draft_the_tick_published(
    env, start_worker, monkeypatch
):
    """M1 review step: the default-composed intents API turns the tick's draft into a Case."""
    runner, _ = start_worker()
    _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed"
    monkeypatch.setenv(
        "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:synthetic-acceptance"
    )
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    # The review API opens only where the tick could publish drafts, so the API process
    # gets a manifest for this revision; decision validation below still resolves the
    # same synthetic artifact the worker used.
    monkeypatch.setenv(
        "RUNTIME_ARTIFACT_MANIFEST_JSON",
        compose_runtime_artifact_manifest(
            [
                {"artifact_ref": "mgr01-v1", "capability": capability, "model_name": MODEL}
                | {key: value for key, value in BUNDLE.items() if key != "executable_digest"}
                # The manifest must cover every outer-graph capability plus staged mgr01.
                for capability in sorted({*AGENT_RUN_CAPABILITY_IDS, "mgr01"})
            ],
            deployment_id="synthetic-m1",
            executable_digest=current_executable_digest(),
        ),
    )
    monkeypatch.setenv("SERVICE_VERSION", "synthetic-m1")
    monkeypatch.setattr(
        composition.parts, "build_runtime_artifact_resolver", lambda **_kwargs: _artifacts()
    )
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    client = TestClient(create_app(product_identity_resolver=lambda _token: owner))
    headers = {"Authorization": "Bearer owner", "Idempotency-Key": "synthetic:e2e-confirm"}

    listed = client.get(
        "/v1/manager/intents",
        params={"message_id": env["message"].message_id},
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    [draft] = listed.json()["items"]
    # U04: the card's business date is the one the bound work evidence fixed, not today.
    assert draft["business_date"] == "2026-07-14"
    assert draft["completion_contract"]["required_facts"] == ["result:margin_assessment"]
    review = {
        "intent_id": draft["intent_id"],
        "draft_version": draft["draft_version"],
        "expected_version": draft["draft_version"],
        "preview_hash": draft["preview_hash"],
        "resolved_target_refs": draft["target_refs"],
    }
    confirmed = client.post(
        "/v1/manager/intents/confirm", headers=headers, json={"items": [review]}
    )
    assert confirmed.status_code == 200, confirmed.text
    [outcome] = confirmed.json()["outcomes"]
    assert outcome["status"] == "accepted" and len(outcome["case_ids"]) == 1
    assert _count(env, "manager_cases") == 1
    assert _count(env, "outbox") == 0


def test_mixed_message_publishes_one_plan_and_one_unsupported_result_together(env, start_worker):
    """PLAN_68A K04 mixed request: a supported task and an unsupported item in one reply."""
    unsupported = {
        "kind": "task",
        "workload": "unsupported",
        "work_summary": "직원 채용 공고를 올립니다.",
        "target_tokens": [],
        "ambiguity_codes": [],
        "due_at": None,
        "business_date": None,
    }
    runner, gateway = start_worker(FixedModelGateway(extra_items=(unsupported,)))
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", (receipt, report["manager_message_errors"])
    assert gateway.stages == ["interpret", "plan"], "only the supported item is planned"
    assert _count(env, "agent_intent_drafts") == 1
    assert _count(env, "agent_action_decisions") == 1
    results = (
        env["admin"]
        .execute(
            "SELECT item_index,disposition,reason_code FROM agent_manager_message_item_results"
        )
        .fetchall()
    )
    assert results == [
        {"item_index": 1, "disposition": "unsupported", "reason_code": "unsupported"}
    ]
    body = (
        env["admin"]
        .execute(
            "SELECT c.body FROM agent_conversation_messages m "
            "JOIN agent_conversation_contents c USING(tenant_id,content_id) "
            "WHERE m.role='assistant'"
        )
        .fetchone()["body"]
    )
    assert "1. 마진" in body and "2. 지원 범위 밖" in body
    for table in ("manager_cases", "agent_responsibilities", "outbox"):
        assert _count(env, table) == 0


def test_message_without_supported_work_publishes_only_clarifications(env, start_worker):
    """PLAN_68A K04: no plan run; target, decision and data clarifications in one reply."""
    base = {"kind": "task", "workload": "margin", "due_at": None, "business_date": None}
    items = (
        {**base, "work_summary": "마진을 확인합니다.", "target_tokens": [], "ambiguity_codes": []},
        {
            **base,
            "work_summary": "그 날 마진을 확인합니다.",
            "target_tokens": ["$store"],
            "ambiguity_codes": ["date.unclear"],
        },
        {
            **base,
            "kind": "question",
            "work_summary": "어제 마진이 얼마였나요?",
            "target_tokens": ["$store"],
            "ambiguity_codes": [],
            "business_date": "2026-07-13",
        },
    )
    runner, gateway = start_worker(FixedModelGateway(extra_items=items, with_task=False))
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", (receipt, report["manager_message_errors"])
    assert gateway.stages == ["interpret"], "nothing is planned without supported work"
    assert _count(env, "agent_intent_drafts") == 0
    assert _count(env, "agent_action_decisions") == 0
    results = (
        env["admin"]
        .execute(
            "SELECT item_index,disposition,reason_code,evidence_id IS NOT NULL AS evidence "
            "FROM agent_manager_message_item_results ORDER BY item_index"
        )
        .fetchall()
    )
    assert results == [
        {
            "item_index": 0,
            "disposition": "clarification",
            "reason_code": "target_required",
            "evidence": False,
        },
        {
            "item_index": 1,
            "disposition": "clarification",
            "reason_code": "details_required",
            "evidence": False,
        },
        {
            "item_index": 2,
            "disposition": "clarification",
            "reason_code": "evidence_required",
            "evidence": True,
        },
    ]
    body = (
        env["admin"]
        .execute(
            "SELECT c.body FROM agent_conversation_messages m "
            "JOIN agent_conversation_contents c USING(tenant_id,content_id) "
            "WHERE m.role='assistant'"
        )
        .fetchone()["body"]
    )
    assert body.startswith("요청 3개를 확인했어요. 지금 맡길 업무는 없어요.")
    assert "검토함" not in body
    for table in ("manager_cases", "agent_responsibilities", "outbox"):
        assert _count(env, table) == 0


def test_items_without_an_owner_settle_with_an_explicit_result_and_free_the_task(env, start_worker):
    """M1 gate (2026-10-04): a confident responsibility and an answerable question have no
    owner yet. They must close as 'owner not wired' instead of keeping the whole message,
    including its supported task, waiting forever."""
    base = {
        "workload": "margin",
        "due_at": None,
        "ambiguity_codes": [],
        "target_tokens": ["$store"],
    }
    items = (
        {
            **base,
            "kind": "responsibility",
            "work_summary": "매일 마진을 계속 살핍니다.",
            "business_date": None,
        },
        {
            **base,
            "kind": "question",
            "work_summary": "오늘 마진이 얼마인가요?",
            "business_date": "2026-07-14",
        },
    )
    runner, gateway = start_worker(FixedModelGateway(extra_items=items))
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", (receipt, report["manager_message_errors"])
    assert gateway.stages == ["interpret", "plan"], "only the task is planned"
    assert _count(env, "agent_intent_drafts") == 1
    results = (
        env["admin"]
        .execute(
            "SELECT item_index,disposition,reason_code,missing_inputs "
            "FROM agent_manager_message_item_results ORDER BY item_index"
        )
        .fetchall()
    )
    assert results == [
        {
            "item_index": 1,
            "disposition": "unsupported",
            "reason_code": "owner_not_wired",
            "missing_inputs": [],
        },
        {
            "item_index": 2,
            "disposition": "unsupported",
            "reason_code": "owner_not_wired",
            "missing_inputs": [],
        },
    ]
    for table in ("manager_cases", "agent_responsibilities", "outbox"):
        assert _count(env, table) == 0


def test_ambiguous_stop_request_asks_for_target_and_changes_no_work(env, start_worker):
    """R68-02 M1: 'that one, cancel it' without a case target is a question, not a change."""
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.manager_case_support import make_case_change

    tenant, store = env["access"].tenant_id, env["conversation"].store_ids[0]
    existing = make_case_change(tenant, store)
    PostgresManagerCaseRepository(env["app"]).create(
        existing, GucTenantScope(tenant), store_id=store
    )
    case_sql = "SELECT * FROM manager_cases WHERE case_id=%s"
    before = env["admin"].execute(case_sql, (existing.case.case_id,)).fetchone()
    base = {"workload": "margin", "due_at": None, "business_date": None}
    items = (
        {
            **base,
            "kind": "stop",
            "work_summary": "그거 취소해 줘.",
            "target_tokens": [],
            "ambiguity_codes": ["target.unclear"],
        },
        {
            **base,
            "kind": "change",
            "work_summary": "그거 내일로 바꿔 줘.",
            "target_tokens": ["$store"],
            "ambiguity_codes": [],
        },
    )
    runner, gateway = start_worker(FixedModelGateway(extra_items=items, with_task=False))
    report = _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", (receipt, report["manager_message_errors"])
    assert gateway.stages == ["interpret"], "an unresolved stop or change is never planned"
    results = (
        env["admin"]
        .execute(
            "SELECT item_index,disposition,reason_code "
            "FROM agent_manager_message_item_results ORDER BY item_index"
        )
        .fetchall()
    )
    assert results == [
        {"item_index": index, "disposition": "clarification", "reason_code": "target_required"}
        for index in (0, 1)
    ]
    assert _count(env, "agent_intent_drafts") == 0
    assert _count(env, "agent_action_decisions") == 0
    for table in ("agent_responsibilities", "outbox"):
        assert _count(env, table) == 0
    assert _count(env, "manager_cases") == 1
    assert env["admin"].execute(case_sql, (existing.case.case_id,)).fetchone() == before


_KILLED_WORKER = """
import os, sys
from src.infrastructure.composition import config
from test.integration.test_manager_message_tick_e2e_pg import FixedModelGateway, manager_runtime

manager = manager_runtime(
    config._conn_factory(os.environ["STOREOS_APP_DSN"]), FixedModelGateway(), "tick-killed"
)
report = manager.run_pass(sys.argv[1])
assert [status for _, status in report.outcomes] == ["interpretation_requested"], report
os._exit(137)  # hard exit: no cleanup, the claim and its interpretation run stay behind
"""


def test_worker_killed_after_claim_is_recovered_on_the_same_receipt(env, start_worker):
    """PLAN_68A K04: a hard-exited worker leaves a live claim; recovery reuses the receipt."""
    # Only the dead worker uses a short lease, so the test waits seconds, not minutes;
    # the restarted worker keeps the normal lease and never loses its own claim.
    killed = subprocess.run(
        [sys.executable, "-c", _KILLED_WORKER, env["access"].tenant_id],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "MANAGER_MESSAGE_LEASE_SECONDS": "2"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert killed.returncode == 137, killed.stderr[-2000:]
    claimed = (
        env["admin"]
        .execute(
            "SELECT status,claim_generation,lease_owner,"
            "greatest(extract(epoch FROM lease_until-clock_timestamp()),0) remaining "
            "FROM agent_message_processing WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )
    assert claimed["status"] == "processing" and claimed["claim_generation"] == 1
    assert claimed["lease_owner"].startswith("tick-killed:")
    time.sleep(float(claimed["remaining"]) + 0.2)  # the dead worker's lease runs out

    runner, gateway = start_worker()  # a restarted worker with a different owner
    _tick_until_completed(env, runner, attempts=4)
    receipt = _receipt(env)
    assert receipt["status"] == "completed", receipt
    final = (
        env["admin"]
        .execute(
            "SELECT claim_generation FROM agent_message_processing WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )
    assert final["claim_generation"] == 2, "recovery must fence the dead worker's generation"
    # Exactly one answer, draft and initial decision despite the abandoned first attempt.
    assert _count(env, "agent_conversation_messages", "WHERE role='assistant'") == 1
    assert _count(env, "agent_intent_drafts") == 1
    assert _count(env, "agent_action_decisions") == 1
    assert _count(env, "outbox") == 0
    # A lost claim's run is never reused: the new generation freezes its own request.
    # The abandoned interpretation must still end instead of staying live in the queue.
    runs = (
        env["admin"]
        .execute(
            "SELECT runtime_identity->'authority_context'->>'manager_stage' stage, status "
            "FROM graph_runs WHERE capability='mgr01'"
        )
        .fetchall()
    )
    assert sorted(run["stage"] for run in runs) == ["interpret", "interpret", "plan"], runs
    assert all(run["status"] in TERMINAL_STATES for run in runs), runs
    # The restarted worker may also drive the abandoned interpretation run before its
    # claim fence rejects it, so this bounds rather than pins the interpretation count.
    assert gateway.stages.count("interpret") <= 2 and gateway.stages.count("plan") == 1
