"""dossier 조사 생산자 ↔ 실 PostgreSQL 트리거 (PLAN_45 Phase 3.5b · C7).

`0033`의 `deep_agent_parent_freeze`가 INSERT마다 부모 run의 frozen identity·정책·
**보유 중인 리스**를 대조한다. 그래서 이 생산자는 tick 밖에서는 구조적으로 실패해야 하고,
tick 안에서는 성공해야 한다. fake로는 이 성질을 볼 수 없다 — 트리거가 판정 주체다.
"""

from __future__ import annotations

import uuid

import pytest
from psycopg.rows import dict_row
from src.domain.interfaces.ports import ContextFact

from test.builders import make_run_context

pytestmark = [pytest.mark.integration]

_LEASE = "tick-worker-1"


def _facts() -> tuple[ContextFact, ...]:
    return (
        ContextFact(
            fact_ref="safe-fact:revenue",
            text="연매출 1억 2천만원",
            citation_ref="https://example.gov/notice/1",
            data_class="internal",
            trust_level="trusted",
        ),
        ContextFact(
            fact_ref="safe-fact:headcount",
            text="상시근로자 4명",
            citation_ref="https://example.gov/notice/1",
            data_class="internal",
            trust_level="trusted",
        ),
    )


def _seed_parent(run_store, scope, app_conn_factory, ctx) -> None:
    """실 `run_store.create`로 frozen identity/policy를 쓴 뒤 리스를 건다.

    손으로 graph_runs 행을 조립하지 않는다 — 트리거가 대조하는 것은 `runtime_identity`·
    `policy_snapshot` **JSON의 8개 버전 필드**이고, 그 직렬화 규약을 아는 것은 run_store다.
    (복구한 `test_deep_agent_jobs_pg.py`가 쓰는 것과 같은 경로.)
    """
    run_store.create(ctx.identity, ctx.policy, scope, capability="mon03")
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, lease_expires_at=now() + interval '10 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (_LEASE, scope.tenant_id, ctx.identity.run_id),
        )


def _producer(conn_factory, scope, ctx, linked: list):
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    return DossierResearchProducer(
        ctx=ctx,
        scope=scope,
        store=PostgresDeepAgentJobStore(conn_factory),
        link_job=lambda case_id, job_id: linked.append((case_id, job_id)),
    )


def _ctx(tenant_id: str, store_id: str, **kw):
    return make_run_context(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid.uuid4()),
        capability="mon03",
        lease_owner=_LEASE,
        run_version=0,
        **kw,
    )


def test_a_tick_holding_the_lease_can_enqueue_and_link(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🚨 리스를 든 tick은 job을 만들고 케이스에 결속한다 — F06 조사 진입점."""
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = scope_a
    ctx = _ctx(tenant_id, store_id)
    _seed_parent(run_store, scope, app_conn_factory, ctx)
    linked: list = []

    ref = _producer(app_conn_factory, scope, ctx, linked).request(
        case_id="case-1", facts=_facts(), citation_refs=("https://example.gov/notice/1",)
    )

    assert ref.startswith("deep-agent-job:")
    job_id = ref.removeprefix("deep-agent-job:")
    assert linked == [("case-1", job_id)]

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT status, capability, job_kind, parent_step_id, context_projection "
                "FROM deep_agent_jobs WHERE job_id=%s",
                (job_id,),
            )
            row = cur.fetchone()

    assert row["status"] == "queued"
    assert (row["capability"], row["job_kind"]) == ("mon03", "mon03_grant_dossier")
    assert row["parent_step_id"] == "dossier:case-1"
    # 무엇을 보고 썼는지가 job에 남는다.
    assert row["context_projection"]["selected_refs"] == [
        "safe-fact:revenue",
        "safe-fact:headcount",
    ]


def test_requesting_the_same_case_twice_yields_one_job(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 두 번 눌러도 조사는 한 번 — 같은 case는 같은 job이다."""
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = scope_a
    ctx = _ctx(tenant_id, store_id)
    _seed_parent(run_store, scope, app_conn_factory, ctx)
    producer = _producer(app_conn_factory, scope, ctx, [])

    case_id = f"case-idem-{uuid.uuid4()}"
    first = producer.request(case_id=case_id, facts=_facts())
    second = producer.request(case_id=case_id, facts=_facts())

    assert first == second
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT count(*) AS n FROM deep_agent_jobs WHERE parent_run_id=%s",
                (ctx.identity.run_id,),
            )
            assert cur.fetchone()["n"] == 1


@pytest.mark.security
def test_a_stale_lease_cannot_enqueue(seed_tenants, run_store, scope_a, pg_admin, app_conn_factory):
    """🔒 리스를 잃은 tick은 job을 만들지 못한다 — DB 트리거가 판정한다.

    리스가 넘어간 뒤에도 옛 워커가 계속 돌면 같은 조사가 두 번 큐에 오른다.
    앱 코드가 아니라 트리거가 막는지 본다.
    """
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = scope_a
    ctx = _ctx(tenant_id, store_id)
    _seed_parent(run_store, scope, app_conn_factory, ctx)
    # 리스가 다른 워커로 넘어갔다.
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner='other-worker' WHERE run_id=%s", (ctx.identity.run_id,)
    )

    with pytest.raises(Exception) as caught:
        _producer(app_conn_factory, scope, ctx, []).request(case_id="case-1", facts=_facts())

    assert "frozen parent authority" in str(caught.value)


@pytest.mark.security
def test_restricted_and_pii_facts_never_reach_the_projection() -> None:
    """🔒 restricted·PII 사실은 projection에서 떨어진다 — 떨어뜨린 사실도 기록한다."""
    from src.infrastructure.agents.dossier_producer import build_dossier_projection

    facts = (
        ContextFact("safe-fact:ok", "정상", "https://x/1", "internal", "trusted"),
        ContextFact("fact:secret", "주민번호", "https://x/2", "restricted", "trusted"),
        ContextFact("fact:pii", "연락처", "https://x/3", "internal", "trusted", contains_pii=True),
        ContextFact("fact:blocked", "미검증", "https://x/4", "internal", "blocked"),
    )

    projection = build_dossier_projection(case_id="c1", facts=facts, citation_refs=())

    assert projection.selected_refs == ("safe-fact:ok",)
    assert set(projection.dropped_refs) == {"fact:secret", "fact:pii", "fact:blocked"}
    assert projection.blocked_count == 3


@pytest.mark.security
def test_the_dossier_specialist_has_no_tools() -> None:
    """🔒 조사자에게 도구를 주지 않는다.

    도구가 있으면 admitted 범위 밖에서 근거를 만들어올 수 있고, 그 순간
    `DossierArtifact`의 `safe-fact:`/`document:approved:` 접두사 제약이 무의미해진다.
    (도너 원본 specialist도 `tool_names=()`였다.)
    """
    from src.infrastructure.agents.dossier_producer import dossier_specialist

    assert dossier_specialist().tool_names == ()


def test_a_non_mon03_run_cannot_request_research(seed_tenants) -> None:
    """🔒 dossier는 MON-03 전용 — 다른 capability가 빌려 쓰지 못한다."""
    from src.domain.errors import InvalidValue
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    ctx = _ctx(seed_tenants["tenant_a"], seed_tenants["store_a"])
    ctx = type(ctx)(**{**ctx.__dict__, "capability": "exe01"})
    producer = DossierResearchProducer(
        ctx=ctx, scope=object(), store=object(), link_job=lambda *_: None
    )

    with pytest.raises(InvalidValue, match="MON-03 only"):
        producer.request(case_id="c1", facts=_facts())
