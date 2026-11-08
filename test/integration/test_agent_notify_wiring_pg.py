"""에이전트 알림이 실제로 어디로 가는가 — 실 PostgreSQL (PLAN_46 Phase 2).

**왜 이 테스트가 필요한가.** `notifier_seam.ChannelBoundNotifier`는 PLAN_45 Phase 2에서
만들어졌고 unit 테스트를 통과했다. 그런데 production에는 **꽂히지 않았다** —
`build_container(store=store)`가 `notifier=`를 넘기지 않아 도너 `ConsoleNotifier()`로
떨어졌고, 알림이 `print()`로 stdout에 나가고 사라졌다(실측 2026-08-15).

그래서 여기서는 **production 조립 경로**(`build_agent_notifier`)를 그대로 쓴다.
손으로 `ChannelBoundNotifier(...)`를 조립하면 이 테스트도 같은 함정에 빠진다 —
접합부가 동작하는 것과 접합부가 꽂혀 있는 것은 다른 사실이다.

배선 여부 자체는 `test/harness/test_agent_container_wiring.py`가 지킨다. 여기서는
꽂힌 것이 **무엇을 하는지**를 실 DB로 확인한다.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from psycopg.rows import dict_row

from test.builders import make_run_context

pytestmark = [pytest.mark.integration]

_LEASE = "notify-tick-1"


def _ctx(tenant_id: str, store_id: str):
    return make_run_context(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid.uuid4()),
        capability="mon03",
        lease_owner=_LEASE,
        run_version=0,
    )


def _seeded_ctx(seed_tenants, run_store, scope, app_conn_factory, *, limits=None):
    """부모 run이 실제로 존재하는 ctx.

    `outbox.run_id`는 `graph_runs`를 참조하는 **하드 FK**다(실측: `outbox_run_fk`).
    알림은 언제나 run 안에서 일어나므로 손으로 행을 조립하지 않고 실 `run_store.create`를
    쓴다 — frozen identity/policy 직렬화 규약을 아는 것은 run_store다.
    """
    ctx = _ctx(seed_tenants["tenant_a"], seed_tenants["store_a"])
    if limits is not None:
        ctx = replace(
            ctx,
            policy=replace(ctx.policy, autonomy_limits={**ctx.policy.autonomy_limits, **limits}),
        )
    run_store.create(ctx.identity, ctx.policy, scope, capability="mon03")
    from src.infrastructure.kernel.run_queue import PostgresRunQueue

    [claim] = PostgresRunQueue(app_conn_factory).claim_due(_LEASE, scope, limit=1)
    assert claim.run_id == ctx.identity.run_id
    return replace(ctx, run_version=claim.run_version, lease_owner=claim.lease_owner)


def _candidate(claim: str = "소상공인 정책자금 신청 대상입니다"):
    """도너 `JudgmentCandidate` 한 건 — 알림 대상이 되는 최소 형태."""
    from src.domain.agents.entities.judgment import JudgmentCandidate
    from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType

    return JudgmentCandidate(
        judgment_type=JudgmentType.ELIGIBILITY,
        criterion_source=CriterionSource.STATUTORY,
        claim=claim,
        evidence=(),
        impact_score=0.8,
    )


def _rows(app_conn_factory, scope, sql: str, params: tuple):
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]


def _deliveries(app_conn_factory, scope):
    return _rows(
        app_conn_factory,
        scope,
        "SELECT channel, target_ref, status, idempotency_key FROM notification_deliveries "
        "WHERE tenant_id=%s ORDER BY created_at",
        (scope.tenant_id,),
    )


def _outbox(app_conn_factory, scope, run_id: str):
    return _rows(
        app_conn_factory,
        scope,
        "SELECT job_type, payload_ref, idempotency_key FROM outbox "
        "WHERE tenant_id=%s AND run_id=%s",
        (scope.tenant_id, run_id),
    )


def test_an_inapp_notification_lands_in_the_database_not_stdout(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🚨 인앱 알림은 `notification_deliveries`에 남는다 — stdout이 아니다.

    이것이 F-2가 고쳐졌다는 증거다. 고쳐지기 전에는 `print()`였고, 아무 흔적도
    남지 않아 "알림이 갔는지" 물어볼 곳조차 없었다.
    """
    from src.infrastructure.composition import build_agent_notifier

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)

    result = notifier.dispatch(case_id="case-notify-1", candidate=_candidate())

    assert result.startswith("inapp:delivered"), result
    rows = _deliveries(app_conn_factory, scope_a)
    assert len(rows) == 1
    assert rows[0]["channel"] == "app"
    # 인앱으로 전달됐으면 outbox로 중복 적재하지 않는다.
    assert _outbox(app_conn_factory, scope_a, ctx.identity.run_id) == []


@pytest.mark.security
def test_an_external_channel_never_sends_directly_and_always_goes_to_outbox(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 외부 채널(kakao·sms)은 **직접 발송하지 않는다** — 항상 outbox 경유.

    외부 발신은 되돌릴 수 없다. 승인·감사·재시도 경계를 건너뛰면 에이전트가 점주 대신
    바깥 세상에 말을 건다.
    """
    from src.infrastructure.composition import build_agent_notifier

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(
        ctx=ctx, scope=scope_a, app_factory=app_conn_factory, channel="kakao"
    )

    result = notifier.dispatch(case_id="case-kakao-1", candidate=_candidate())

    assert result.startswith("outbox:"), result
    jobs = _outbox(app_conn_factory, scope_a, ctx.identity.run_id)
    assert [job["job_type"] for job in jobs] == ["agent_notify"]
    # 외부 채널이 인앱 전달 테이블에 새지 않는다.
    assert _deliveries(app_conn_factory, scope_a) == []


def test_a_rejected_inapp_delivery_falls_through_to_the_outbox(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 인앱이 거부·실패해도 알림을 **버리지 않는다** — durable 경로로 흘린다.

    거부가 곧 유실이면 알림이 조용히 사라진다. 조용한 유실이 이 PLAN의 주제다.
    """
    from src.infrastructure.composition import build_agent_notifier

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)

    def _always_fails(*_args, **_kwargs):
        raise RuntimeError("인앱 채널 장애")

    original_io = notifier.transaction_io

    def failing_io(connection):
        _, outbox = original_io(connection)
        return _FailingInApp(_always_fails), outbox

    broken = replace(notifier, transaction_io=failing_io)
    result = broken.dispatch(case_id="case-fallback-1", candidate=_candidate())

    assert result.startswith("outbox:"), result
    assert [j["job_type"] for j in _outbox(app_conn_factory, scope_a, ctx.identity.run_id)] == [
        "agent_notify"
    ]


class _FailingInApp:
    """전달이 항상 실패하는 인앱 드라이버 — 실패 경로만 보기 위한 대역."""

    def __init__(self, deliver) -> None:
        from src.infrastructure.drivers.notify import InAppNotifyDriver

        self._driver = InAppNotifyDriver(deliver=deliver)

    def send(self, target, message, channel):
        return self._driver.send(target, message, channel)


def test_dispatching_the_same_notification_twice_delivers_once(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 같은 알림을 두 번 내도 점주는 한 번 받는다.

    tick이 재claim되면 같은 판정이 다시 나올 수 있다(INV-1). 멱등이 아니면 재시도가
    곧 중복 알림이고, 중복 알림은 무시로 끝나지 않고 신뢰를 깎는다.
    """
    from src.infrastructure.composition import build_agent_notifier

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)

    first = notifier.dispatch(case_id="case-idem-1", candidate=_candidate())
    second = notifier.dispatch(case_id="case-idem-1", candidate=_candidate())

    assert first == second
    assert len(_deliveries(app_conn_factory, scope_a)) == 1


@pytest.mark.security
def test_the_store_id_the_donor_passes_is_ignored(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 도너가 넘긴 `store_id`는 버린다 — 권위는 frozen identity에서만 온다.

    모델이 고른 값이 발신 대상을 정하면, 프롬프트 주입 한 번으로 다른 매장에 알림이 간다.
    `NotifierPort.send(store_id, ...)` 시그니처를 유지하되 그 인자를 쓰지 않는 것이 계약이다.
    """
    from src.domain.agents.value_objects.ids import StoreId
    from src.infrastructure.composition import build_agent_notifier

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)

    notifier.send(StoreId(str(uuid.uuid4())), "case-authority-1", _candidate())

    rows = _deliveries(app_conn_factory, scope_a)
    assert len(rows) == 1
    # 발신 대상은 도너가 준 임의 매장이 아니라 frozen identity의 actor다.
    assert rows[0]["target_ref"] == ctx.identity.actor_id


@pytest.mark.security
def test_a_notification_never_crosses_the_tenant_boundary(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    """🔒 A 테넌트의 알림이 B 테넌트에게 보이지 않는다 — RLS가 판정한다."""
    from src.infrastructure.composition import build_agent_notifier
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)

    notifier.dispatch(case_id="case-tenant-1", candidate=_candidate())

    assert len(_deliveries(app_conn_factory, scope_a)) == 1
    assert _deliveries(app_conn_factory, GucTenantScope(seed_tenants["tenant_b"])) == []
