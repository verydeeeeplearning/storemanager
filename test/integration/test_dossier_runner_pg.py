"""dossier 조사 러너 ↔ 실 job 큐 (PLAN_45 Phase 3.5b · C7).

생산자는 tick 안에서만 job을 만들 수 있고(트리거가 리스를 요구), 실행은 tick 밖이어야
한다(timeout 최대 24h vs lease 최대 1h). 그 두 경계가 실제로 이어지는지 본다 —
producer가 만든 행을 runner가 집어 완료까지 가는가.
"""

from __future__ import annotations

import uuid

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
