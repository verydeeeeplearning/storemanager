"""✓ 하나가 M1 을 M2 로 올리고, 철회가 되돌린다 (PLAN_61 Phase 6.5).

🥇 **이것이 S9 다.** 그리고 **철회가 없으면 확인은 되돌릴 수 없는 결정**이 된다 — 점주가
잘못 누른 ✓ 하나가 영업을 막고, 그 상태를 풀 방법이 제품에 없다.

## 🔴 표가 append-only 라 철회를 `DELETE` 로 못 한다

`0101` 이 `REVOKE UPDATE, DELETE` 다. 그래서 철회는 **행을 지우는 것이 아니라 새 사건**이고
(`0103_standard_confirmations`), *"지금 확인 상태인가"* 는 **읽는 쪽**이 판단한다.

🔒 그 판단이 실물이어야 6.5 를 잴 수 있다. `Maturity` 를 손으로 만들어 비교하면
*"열거형이 열거형이다"* 를 재는 것이지 제품을 재는 것이 아니다 — 그래서 여기서는
`PostgresGroundingRepository` 를 통과시킨다.

## 🔒 확인 이력은 **지우지 않는다**

언제 켜졌다 언제 꺼졌는지가 분쟁 자료다. 점주가 *"나는 그런 기준에 동의한 적 없다"* 고
말할 때 답할 수 있어야 한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = [pytest.mark.integration]

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_ITEM = "close_lock"
_OWNER = "11111111-2222-3333-4444-555555555555"


def _writer(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return PostgresStandardsWriter(conn_factory)


def _confirmations(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standard_confirmations import (
        PostgresStandardConfirmations,
    )

    return PostgresStandardConfirmations(conn_factory)


def _reader(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.grounding_repository import (
        PostgresGroundingRepository,
    )

    return PostgresGroundingRepository(conn_factory)


def _bootstrap(conn_factory: Any, tenant: str, store: str) -> Any:
    from src.application.use_cases.bootstrap_standards import bootstrap_standards
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults

    bootstrap_standards(
        tenant_id=tenant,
        store_id=store,
        industry="cafe",
        catalog=JsonIndustryDefaults(),
        writer=_writer(conn_factory),
        at=_NOW - timedelta(days=90),
    )


def _ref(conn: Any, tenant: str) -> Any:
    from src.domain.interfaces.ports import WorkItemRef

    row = conn.execute(
        "SELECT template_id::text AS t, version FROM operation_templates "
        "WHERE tenant_id=%s AND operation_kind='close'",
        (tenant,),
    ).fetchone()
    return WorkItemRef(template_id=row["t"], template_version=int(row["version"]), item_id=_ITEM)


def _declaration_ref(ref: Any) -> str:
    return f"template:{ref.template_id}@{ref.template_version}"


def _confirm(conn_factory: Any, *, tenant: str, store: str, ref: Any, at: datetime) -> None:
    from src.application.use_cases.confirm_standard import confirm_standard

    confirm_standard(
        tenant_id=tenant,
        store_id=store,
        ref=ref,
        actor_id=_OWNER,
        actor_role="owner",
        at=at,
        confirmations=_confirmations(conn_factory),
    )


def _withdraw(conn_factory: Any, *, tenant: str, store: str, ref: Any, at: datetime) -> None:
    from src.application.use_cases.confirm_standard import withdraw_standard

    withdraw_standard(
        tenant_id=tenant,
        store_id=store,
        ref=ref,
        actor_id=_OWNER,
        actor_role="owner",
        at=at,
        confirmations=_confirmations(conn_factory),
    )


def test_confirmation_promotes_and_unlocks_blocking(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """✓ 하나가 `CONFIRMED` 근거를 만들고, 그 항목이 **차단할 수 있게** 된다.

    🥇 **확인 전을 함께 잰다.** 없으면 이 단언이 *"원래 M2 였다"* 로도 통과한다.
    """
    from src.domain.services.grounding_scope import AdmittedGrounds  # noqa: F401
    from src.domain.value_objects.maturity import Maturity

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    reader = _reader(admin_conn_factory)

    before = reader.admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )
    assert not before.confirmations, "확인 전인데 이미 M2 다"
    assert before.default_sources == frozenset({"industry:cafe"}), "업종 기본값이 안 보인다"

    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)
    after = reader.admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )

    assert len(after.confirmations) == 1
    grounding = after.confirmations[0]
    assert grounding.maturity is Maturity.M2
    assert grounding.maturity.can_block()
    # 🔒 M2 는 차단 권한이라 **누가** 눌렀는지가 실물과 맞아야 한다 — 익명 확인은 없다.
    assert grounding.confirmed_by == _OWNER
    assert grounding.confirmed_at == _NOW


def test_withdrawal_demotes_back(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 철회하면 M2 아래로 내려가고 **차단도 함께 닫힌다.**

    이것이 없으면 잘못 누른 ✓ 하나가 되돌릴 수 없는 결정이 된다.
    """
    from src.domain.services.grounding_scope import strongest_admitted_maturity
    from src.domain.value_objects.maturity import Maturity

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    reader = _reader(admin_conn_factory)

    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)
    _withdraw(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW + timedelta(hours=1))
    after = reader.admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )

    assert after.confirmations == ()
    # 🔒 M0 로 떨어지지 않는다 — 업종 기본값은 그대로 남는다(M1).
    assert strongest_admitted_maturity(after) is Maturity.M1
    assert not strongest_admitted_maturity(after).can_block()


def test_a_second_confirmation_after_withdrawal_takes_effect(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🥇 **양성 대조.** 없으면 위 단언이 *"철회 뒤엔 영원히 못 올린다"* 로도 통과한다.

    ⚠️ 그리고 그 상태는 제품에서 **되돌릴 수 없는 거부**가 된다 — 잘못 철회한 점주가
    다시 확인할 수 없다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)

    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)
    _withdraw(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW + timedelta(hours=1))
    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW + timedelta(hours=2))

    after = _reader(admin_conn_factory).admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )
    assert len(after.confirmations) == 1
    assert after.confirmations[0].confirmed_at == _NOW + timedelta(hours=2)


def test_withdrawal_is_a_new_row_not_a_delete(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 확인 이력은 지우지 않는다 — **언제 켜졌다 언제 꺼졌는지가 분쟁 자료**다.

    점주가 *"나는 그런 기준에 동의한 적 없다"* 고 말할 때 답할 수 있어야 한다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)

    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)
    _withdraw(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW + timedelta(hours=1))

    events = pg_admin.execute(
        "SELECT event, actor_id, decided_at FROM standard_confirmations "
        "WHERE tenant_id=%s AND item_id=%s ORDER BY decided_at",
        (tenant, _ITEM),
    ).fetchall()
    assert [row["event"] for row in events] == ["confirm", "withdraw"]
    assert {row["actor_id"] for row in events} == {_OWNER}


def test_the_confirmation_log_cannot_be_rewritten(
    pg_admin: Any, admin_conn_factory: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 `app` 역할이 이력을 고치거나 지울 수 없다 — 고칠 수 있으면 분쟁 자료가 아니다.

    ⚠️ superuser 로는 뭐든 되므로 **`app` 커넥션**으로 잰다.
    """
    import psycopg
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)

    with app_conn_factory() as conn:
        GucTenantScope(tenant).apply(conn)
        for statement in (
            "UPDATE standard_confirmations SET event='confirm' WHERE tenant_id=%s",
            "DELETE FROM standard_confirmations WHERE tenant_id=%s",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement, (tenant,))
            conn.rollback()


# ── 읽는 쪽의 두 결정 규칙 (지운 센서가 지시한 것) ──────────────────────────


def test_only_the_newest_observation_is_admitted(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 옛 범위가 함께 남으면 모델이 **유리한 쪽을 고를 수 있다.**

    표가 append-only 라 분포가 바뀔 때마다 행이 쌓인다. 둘 다 인정하면 지어내지 않고도
    넓은 범위를 쓰는 길이 열리고, 그것은 `verify_grounding` 을 **통과한다** — 실제
    관측 행이기 때문이다.
    """
    from src.domain.entities.grounding import ObservedMetric
    from src.domain.services.observed_range import derive_observed

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    writer = _writer(admin_conn_factory)

    for samples in ([-10.0] * 12, [50.0] * 12):
        grounding = derive_observed(
            tuple(samples), metric=ObservedMetric.MINUTES_FROM_DUE, window_days=30
        )
        assert grounding is not None
        assert writer.record_observed(tenant_id=tenant, ref=ref, grounding=grounding)

    stored = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id=%s AND kind='observed'",
        (tenant,),
    ).fetchone()
    assert stored["n"] == 2, "이력이 안 쌓였다 — 이 테스트가 재려는 상황이 아니다"

    admitted = _reader(admin_conn_factory).admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )
    assert len(admitted.observations) == 1
    assert admitted.observations[0].observed_lo == 50.0


def test_a_document_grounding_is_refused_not_silently_dropped(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 쪽 수의 출처가 없다(Phase 8) — 그러면 쪽 범위 검사를 **할 수 없다.**

    조용히 빼면 그 문서를 인용한 판정이 *"지어낸 근거"* 로 버려지고, 증상이 원인과 전혀
    안 닮는다. 지금은 그 종류를 쓰는 production 코드가 0건이라 이 분기는 돌지 않는다.
    """
    from src.domain.errors import InvalidValue

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    pg_admin.execute(
        "INSERT INTO work_item_groundings"
        " (tenant_id, grounding_id, template_id, template_version, item_id, kind,"
        "  doc_id, page_idx, excerpt_hash)"
        " VALUES (%s, gen_random_uuid(), %s, %s, %s, 'document', 'manual-1', 3, %s)",
        (tenant, ref.template_id, ref.template_version, ref.item_id, "a" * 64),
    )

    with pytest.raises(InvalidValue, match="문서 근거"):
        _reader(admin_conn_factory).admitted_for(
            tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
        )


def test_a_malformed_declaration_ref_is_refused(
    admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 버전을 1로 가정하면 **사람이 승인한 것과 다른 판**이 근거를 대게 된다."""
    from src.domain.errors import InvalidValue

    with pytest.raises(InvalidValue, match="declaration_ref"):
        _reader(admin_conn_factory).admitted_for(
            tenant_id=seed_tenants["tenant_a"],
            declaration_ref="template:not-a-uuid",
            item_id=_ITEM,
        )


# ── 확인 카드 (6.4) — 재료가 실물에서 모이는가 ──────────────────────────────


def _next_card(conn_factory: Any, tenant: str, store: str, *, at: datetime = _NOW) -> Any:
    from src.application.use_cases.next_confirmation_card import next_confirmation_card
    from src.infrastructure.persistence.confirmation_candidates import (
        PostgresConfirmationCandidates,
    )

    return next_confirmation_card(
        tenant_id=tenant,
        store_id=store,
        candidates=PostgresConfirmationCandidates(conn_factory),
        now=at,
    )


def test_a_new_store_gets_a_card_with_something_to_show(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **빈 폼 금지.** 첫날에도 보여 줄 것이 있다 — 업종 기본값이 있기 때문이다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)

    card = _next_card(admin_conn_factory, tenant, store)

    assert card is not None
    assert card.default_source == "industry:cafe"
    # 🥇 카페 기본값에 `critical` 이 있으므로 그것이 먼저 온다(차단 후보 우선).
    assert card.severity_on_miss == "critical"


def test_confirming_the_card_moves_on_to_the_next_one(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 한 번에 하나 — 누르면 **다음 한 장**이 온다. 같은 카드가 다시 오면 안 된다."""
    from src.domain.interfaces.ports import WorkItemRef

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)

    first = _next_card(admin_conn_factory, tenant, store)
    assert first is not None
    _confirm(
        admin_conn_factory,
        tenant=tenant,
        store=store,
        ref=WorkItemRef(first.template_id, first.template_version, first.item_id),
        at=_NOW,
    )
    second = _next_card(admin_conn_factory, tenant, store)

    assert second is not None
    assert second.item_id != first.item_id


def test_declining_hides_the_card_without_demoting_a_confirmation(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **거절은 철회가 아니다.**

    카드를 한 번 넘긴 것이 확인해 둔 기준을 강등시키면, 그 실패는 조용하다 — 화면은
    *"확인됨"* 을 그리고 판정만 M1 로 떨어진다. `0104` 와 읽는 쪽의 필터가 짝이다.
    """
    from src.application.use_cases.confirm_standard import decline_standard
    from src.domain.interfaces.ports import WorkItemRef

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, at=_NOW)

    decline_standard(
        tenant_id=tenant,
        store_id=store,
        ref=ref,
        actor_id=_OWNER,
        actor_role="owner",
        at=_NOW + timedelta(hours=1),
        confirmations=_confirmations(admin_conn_factory),
    )

    admitted = _reader(admin_conn_factory).admitted_for(
        tenant_id=tenant, declaration_ref=_declaration_ref(ref), item_id=_ITEM
    )
    assert len(admitted.confirmations) == 1, "거절이 확인을 강등시켰다 — 둘은 다른 사건이다"

    # 그리고 그 항목은 한동안 카드로 다시 오지 않는다.
    for _ in range(20):
        card = _next_card(admin_conn_factory, tenant, store)
        if card is None or card.item_id == _ITEM:
            break
        _confirm(
            admin_conn_factory,
            tenant=tenant,
            store=store,
            ref=WorkItemRef(card.template_id, card.template_version, card.item_id),
            at=_NOW,
        )
    assert _next_card(admin_conn_factory, tenant, store) is None


def test_the_observation_reaches_the_card(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🥇 *"지난 30일 …"* 이 카드에 실린다 — 그것이 빈 폼과 확인 카드를 가르는 전부다."""
    from src.domain.entities.grounding import ObservedMetric
    from src.domain.services.observed_range import derive_observed

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    grounding = derive_observed(
        tuple([-10.0] * 12), metric=ObservedMetric.MINUTES_FROM_DUE, window_days=30
    )
    assert grounding is not None
    _writer(admin_conn_factory).record_observed(tenant_id=tenant, ref=ref, grounding=grounding)

    from src.infrastructure.persistence.confirmation_candidates import (
        PostgresConfirmationCandidates,
    )

    pending = PostgresConfirmationCandidates(admin_conn_factory).pending(
        tenant_id=tenant, store_id=store, now=_NOW
    )
    cards = {card.item_id: card for card in pending}

    assert cards[_ITEM].observation is not None
    assert cards[_ITEM].observation.observed_n == 12
