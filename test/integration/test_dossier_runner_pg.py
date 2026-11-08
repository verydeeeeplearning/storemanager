"""dossier 조사 러너 ↔ 실 job 큐 (PLAN_45 Phase 3.5b · C7).

생산자는 tick 안에서만 job을 만들 수 있고(트리거가 리스를 요구), 실행은 tick 밖이어야
한다(timeout 최대 24h vs lease 최대 1h). 그 두 경계가 실제로 이어지는지 본다 —
producer가 만든 행을 runner가 집어 완료까지 가는가.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from psycopg.rows import dict_row
from src.domain.interfaces.ports import ContextFact

from test.builders import make_run_context

pytestmark = [pytest.mark.integration]

_LEASE = "tick-worker-1"
_WORKER = "dossier-worker-1"


def _facts():
    return (ContextFact("safe-fact:a", "연매출 1억", "https://x/1", "internal", "trusted"),)


def _ctx(tenant_id, store_id):
    return make_run_context(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid.uuid4()),
        capability="mon03",
        lease_owner=_LEASE,
        run_version=0,
    )


def _seed(run_store, scope, app_conn_factory, store_id):
    ctx = _ctx(scope.tenant_id, store_id)
    run_store.create(ctx.identity, ctx.policy, scope, capability="mon03")
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, lease_expires_at=now() + interval '10 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (_LEASE, scope.tenant_id, ctx.identity.run_id),
        )
    return ctx


def _produce(ctx, scope, app_conn_factory, case_id):
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    producer = DossierResearchProducer(
        ctx=ctx,
        scope=scope,
        store=PostgresDeepAgentJobStore(app_conn_factory),
        link_job=lambda *_: None,
    )
    return producer.request(case_id=case_id, facts=_facts()).removeprefix("deep-agent-job:")


def _runner(app_conn_factory, run_draft):
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_runner import DossierJobRunner

    return DossierJobRunner(
        store=PostgresDeepAgentJobStore(app_conn_factory),
        run_draft=run_draft,
        worker_id=_WORKER,
    )


def _draft(job):
    from src.infrastructure.agents.dossier_runner import DossierDraftResult, draft_digest

    return DossierDraftResult(
        result_ref=f"storage:dossier/{job['job_id']}.json",
        output_digest=draft_digest("초안 본문"),
        provenance_refs=("safe-fact:a",),
        usage={"model_calls": 2, "input_tokens": 100},
    )


def test_producer_and_runner_meet_on_the_queue(seed_tenants, run_store, scope_a, app_conn_factory):
    """🚨 tick이 만든 job을 tick 밖 러너가 집어 완료한다 — 두 경계가 실제로 이어진다."""
    ctx = _seed(run_store, scope_a, app_conn_factory, seed_tenants["store_a"])
    job_id = _produce(ctx, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")

    ran = _runner(app_conn_factory, _draft).run_once(scope_a)

    assert ran == job_id
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT status FROM deep_agent_jobs WHERE job_id=%s", (job_id,))
            assert cur.fetchone()["status"] == "completed"
            cur.execute(
                "SELECT result_ref, output_digest, usage FROM deep_agent_results WHERE job_id=%s",
                (job_id,),
            )
            result = cur.fetchone()
    assert result["result_ref"].startswith("storage:")
    assert result["usage"]["model_calls"] == 2


def test_an_empty_queue_is_not_an_error(seed_tenants, scope_a, app_conn_factory):
    """집을 게 없으면 None — 워커 루프가 빈 주기를 실패로 읽지 않는다."""
    assert _runner(app_conn_factory, _draft).run_once(scope_a) is None


@pytest.mark.security
def test_a_failed_run_is_recorded_as_failed_not_completed(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🚨 실패를 완료로 위장하지 않는다 — 없는 초안이 draft_ready로 넘어가면 안 된다."""
    from src.infrastructure.agents.dossier_runner import DossierRunFailed

    ctx = _seed(run_store, scope_a, app_conn_factory, seed_tenants["store_a"])
    job_id = _produce(ctx, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")

    def boom(_job):
        raise ValueError("매장 이름이 섞인 원본 메시지")

    with pytest.raises(DossierRunFailed) as caught:
        _runner(app_conn_factory, boom).run_once(scope_a)

    # 🔒 원본 메시지가 밖으로 새지 않는다 — 종류만.
    assert "매장" not in str(caught.value)
    assert "ValueError" in str(caught.value)

    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT status, error_code FROM deep_agent_jobs WHERE job_id=%s", (job_id,))
            row = cur.fetchone()
            cur.execute("SELECT count(*) AS n FROM deep_agent_results WHERE job_id=%s", (job_id,))
            assert cur.fetchone()["n"] == 0  # 결과 행이 생기지 않았다
    assert row["status"] == "failed"
    assert row["error_code"] == "ValueError"


@pytest.mark.security
def test_usage_is_bounded_to_known_keys() -> None:
    """🔒 모르는 계량 키는 버린다 — 감사 수치가 임의로 늘지 않는다."""
    from src.infrastructure.agents.dossier_runner import DossierDraftResult

    draft = DossierDraftResult(
        result_ref="storage:x",
        output_digest="d",
        provenance_refs=("p",),
        usage={"model_calls": 3, "cost_krw_secretly_huge": 999, "tool_calls": 1},
    )

    bounded = draft.bounded_usage()

    assert bounded["model_calls"] == 3 and bounded["tool_calls"] == 1
    assert "cost_krw_secretly_huge" not in bounded


def _seed_budgeted_parent(
    run_store,
    scope,
    pg_admin,
    store_id,
    *,
    trace_policy_ref=None,
    trace_retention_policy=None,
    redaction_policy_ref=None,
):
    parent = _ctx(scope.tenant_id, store_id)
    parent = replace(
        parent,
        policy=replace(
            parent.policy,
            trace_policy_ref=trace_policy_ref or parent.policy.trace_policy_ref,
            redaction_policy_ref=redaction_policy_ref or parent.policy.redaction_policy_ref,
            trace_retention_policy=(
                parent.policy.trace_retention_policy
                if trace_retention_policy is None
                else trace_retention_policy
            ),
            budget_caps={
                "max_turns": 40,
                "step_budget": 100,
                "max_input_tokens": 10000,
                "max_output_tokens": 10000,
                "max_cost_krw": 10000,
                "max_no_progress_turns": 3,
                "max_repeated_tool_calls": 3,
            },
            approval_thresholds={"hitl_approval_timeout_ms": "3600000"},
        ),
    )
    run_store.create(parent.identity, parent.policy, scope, capability="mon03")
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner=%s,lease_expires_at=now()+interval '10 minutes' "
        "WHERE tenant_id=%s AND run_id=%s",
        (_LEASE, scope.tenant_id, parent.identity.run_id),
    )
    return parent


@pytest.mark.parametrize("change", ["current", "wrong_worker", "cancelled"])
@pytest.mark.security
def test_actual_worker_factory_binds_its_job_claim_to_the_budget_ledger(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, monkeypatch, change
):
    import langchain.agents
    from src.application.run_context import RunContextResolver
    from src.domain.interfaces.ports import TokenBudget
    from src.infrastructure.agents import dossier_graph_seam
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.model_seam import build_agent_model_request
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger

    parent = _seed_budgeted_parent(run_store, scope_a, pg_admin, seed_tenants["store_a"])
    job_id = _produce(parent, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")
    store = PostgresDeepAgentJobStore(app_conn_factory)
    job = store.claim_next(worker_id=_WORKER, scope=scope_a)
    assert job is not None and str(job["job_id"]) == job_id
    # The parent tick advanced; the delegated claim belongs to the enqueued version.
    pg_admin.execute(
        "UPDATE graph_runs SET run_version=run_version+1 WHERE tenant_id=%s AND run_id=%s",
        (scope_a.tenant_id, parent.identity.run_id),
    )
    if change == "cancelled":
        store.cancel(job_id=job_id, scope=scope_a)
    captured = []

    def model_factory(**options):
        captured.append(options["ctx"])
        return lambda _name: object()

    monkeypatch.setattr(dossier_graph_seam, "GatewayBoundModelFactory", model_factory)
    monkeypatch.setattr(langchain.agents, "create_agent", lambda **options: options)
    worker = "other-worker" if change == "wrong_worker" else _WORKER
    dossier_graph_seam.FrozenPinDossierGraphs(
        resolve_context=RunContextResolver(run_store=run_store).resolve,
        gateway=object(),
        scope=scope_a,
        store=store,
        worker_id=worker,
    )(job)
    ctx = captured[0]
    assert ctx.identity == parent.identity and ctx.policy == parent.policy
    assert ctx.lease_owner == f"deep-agent:{job_id}:{worker}"
    assert ctx.run_version == job["parent_run_version"]
    reservation = PostgresModelBudgetLedger(app_conn_factory).reserve(
        build_agent_model_request(
            ctx, purpose="store_monitor", data_class="internal", prompt_ref="dossier:test"
        ),
        ctx.policy,
        TokenBudget(100, 100, 100),
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=20,
        reserved_cost_krw=5,
    )
    assert reservation.allowed is (change == "current")
    if change != "current":
        assert reservation.reason == "deep agent job claim mismatch"
    linked = pg_admin.execute(
        "SELECT deep_agent_job_id::text FROM model_budget_reservations "
        "WHERE tenant_id=%s AND run_id=%s",
        (scope_a.tenant_id, parent.identity.run_id),
    ).fetchall()
    assert [row["deep_agent_job_id"] for row in linked] == ([job_id] if change == "current" else [])


def test_produced_job_runs_the_actual_worker_graph_with_one_settled_model_call(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, tmp_path
):
    import json

    from src.application.run_context import RunContextResolver
    from src.domain.interfaces.ports import ModelToolCall
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft
    from src.infrastructure.agents.dossier_graph_seam import FrozenPinDossierGraphs
    from src.infrastructure.agents.dossier_runner import DossierJobRunner
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.storage.local_file_storage import LocalFileStorage

    from test.builders import make_model_usage

    parent = _seed_budgeted_parent(run_store, scope_a, pg_admin, seed_tenants["store_a"])
    job_id = _produce(parent, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")
    calls = []
    storage = LocalFileStorage(tmp_path)
    structured = {
        "field_evidence_map": [{"field": "연매출", "evidence_ref": "safe-fact:a"}],
        "citations": ["https://www.bizinfo.go.kr/notice/1"],
        "unresolved_conflicts": [],
    }

    def provider(payload):
        calls.append(payload)
        return (
            "",
            make_model_usage(
                input_tokens=10, output_tokens=20, model_name=parent.identity.model_name
            ),
            (ModelToolCall("MON03DossierDraft", structured, "draft-response"),),
        )

    store = PostgresDeepAgentJobStore(app_conn_factory)
    gateway = StaticModelGateway(
        provider=provider,
        provider_name=parent.policy.provider_allowlist[0],
        model_name=parent.identity.model_name,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    runner = DossierJobRunner(
        store=store,
        worker_id=_WORKER,
        run_draft=GraphDossierDraft(
            graph_for=FrozenPinDossierGraphs(
                resolve_context=RunContextResolver(run_store=run_store).resolve,
                gateway=gateway,
                scope=scope_a,
                store=store,
                worker_id=_WORKER,
            ),
            storage=storage,
        ),
    )
    try:
        completed_job = runner.run_once(scope_a)
    except Exception:
        reasons = [entry.get("reason") for entry in gateway.audit]
        pytest.fail(f"worker failed; gateway reason codes: {reasons}")
    assert completed_job == job_id
    artifacts = [
        (path.relative_to(tmp_path).as_posix(), path.read_bytes())
        for path in tmp_path.rglob("*.json")
    ]
    assert len(calls) == len(artifacts) == 1
    assert json.loads(artifacts[0][1]) == structured
    assert (
        pg_admin.execute(
            "SELECT status FROM deep_agent_jobs WHERE job_id=%s", (job_id,)
        ).fetchone()["status"]
        == "completed"
    )
    result = pg_admin.execute(
        "SELECT result_ref,output_schema_ref,usage FROM deep_agent_results WHERE job_id=%s",
        (job_id,),
    ).fetchone()
    assert result["result_ref"] == f"storage:{artifacts[0][0]}"
    assert result["output_schema_ref"] == "schema:mon03-dossier.v1"
    assert result["usage"]["model_calls"] == 1
    assert result["usage"]["input_tokens"] == 10
    assert result["usage"]["output_tokens"] == 20
    settled = pg_admin.execute(
        "SELECT status,actual_input_tokens,actual_output_tokens FROM model_budget_reservations "
        "WHERE deep_agent_job_id=%s",
        (job_id,),
    ).fetchall()
    assert [
        (r["status"], r["actual_input_tokens"], r["actual_output_tokens"]) for r in settled
    ] == [("settled", 10, 20)]
