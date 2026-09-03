"""기본 자동화 프로비저닝 — 실 Postgres (PLAN_60 P2.4 · 진단 A3).

## 🔴 무엇을 지키나

P2.7 이 스케줄러를 만들었지만 **등록부를 채우는 production 경로가 없었다.** 그래서 Job 이
매분 *"발화 0건"* 을 보고했고 그것은 한가한 분과 구별되지 않았다. 이 파일은 그 반대편을
고정한다 — *"활성 매장이 있으면 등록부에 행이 선다."*

## 🔒 소비자가 실제로 집을 수 있는 것을 만드는가

*"행이 생긴다"* 만 확인하면 부족하다. 이 레포는 이미 그 실수를 했다
([[wiring-exists-vs-wiring-runs]]). 그래서 두 소비자를 **실물로** 통과시킨다:

1. `resolve_platform_service_principal_from_cursor` — `human_membership is False` 등
   9가지를 요구한다. 하나라도 어긋나면 자율 run 이 통째로 `PermissionDenied` 다.
2. 스케줄러의 등록부 질의 — `trigger_kind='schedule' AND enabled` 로만 고른다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.services.default_automations import DEFAULT_AUTOMATIONS, default_automation_id
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_provisioning import (
    AutomationProvisioner,
    service_principal_id,
)
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

pytestmark = pytest.mark.integration

_CREDENTIAL = "provisioned-v1"


def _provisioner(
    tenant_ids: list[str],
    app_conn_factory: Any,
    admin_conn_factory: Any,
) -> AutomationProvisioner:
    return AutomationProvisioner(
        tenant_ids=lambda: tenant_ids,
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        scope_for=GucTenantScope,
        credential_version=_CREDENTIAL,
        catalog=JsonIndustryDefaults(),
        standards_writer=PostgresStandardsWriter(admin_conn_factory),
    )


def _registry_rows(pg_admin: Any, tenant_id: str) -> list[dict[str, Any]]:
    # ⚠️ `pg_admin` 은 커서가 아니라 **커넥션**이다 — `execute` 가 돌려주는 커서에서 읽는다.
    cursor = pg_admin.execute(
        "SELECT id::text AS id, store_id::text AS store_id, capability, trigger_kind, "
        "cron_expr, enabled, identity_snapshot FROM automation_registry "
        "WHERE tenant_id=%s ORDER BY capability",
        (tenant_id,),
    )
    return [dict(row) for row in cursor.fetchall()]


def test_an_active_store_gets_the_whole_default_table(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]

    report = _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    assert report["tenants"] == 1
    assert report["principals"] == 1
    assert report["automations"] == len(DEFAULT_AUTOMATIONS)
    assert report["errors"] == []

    rows = _registry_rows(pg_admin, tenant_id)
    assert [row["capability"] for row in rows] == sorted(
        item.capability for item in DEFAULT_AUTOMATIONS
    )
    for row in rows:
        assert row["store_id"] == store_id
        assert row["trigger_kind"] == "schedule"
        assert row["enabled"] is True
        assert row["cron_expr"]
        assert row["id"] == default_automation_id(tenant_id, store_id, row["capability"])


def test_running_twice_changes_nothing(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 Job 은 **매분** 돈다. 수렴하지 않으면 등록부가 분마다 한 줄씩 자란다."""

    tenant_id = seed_tenants["tenant_a"]
    provisioner = _provisioner([tenant_id], app_conn_factory, admin_conn_factory)
    provisioner.provision_once()

    second = provisioner.provision_once()

    assert second["principals"] == 0
    assert second["automations"] == 0
    assert len(_registry_rows(pg_admin, tenant_id)) == len(DEFAULT_AUTOMATIONS)


def test_a_store_still_in_onboarding_gets_nothing(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """⚠️ 등록 중인 매장에 자동화를 걸면 **결제 전에** 에이전트가 돈다."""

    tenant_id = seed_tenants["tenant_a"]
    pg_admin.execute(
        "UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE tenant_id=%s", (tenant_id,)
    )

    report = _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    # 주체는 선다(테넌트 단위) — 자동화만 서지 않는다.
    assert report["principals"] == 1
    assert report["automations"] == 0
    assert _registry_rows(pg_admin, tenant_id) == []


def test_an_existing_principal_wins_and_the_snapshot_names_it(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔴 `ON CONFLICT DO NOTHING` 이라 **계산한 id 가 조용히 버려질 수 있다**.

    그 상태에서 계산값을 `identity_snapshot.actor_id` 에 실으면 실재하지 않는 주체를
    가리키는 등록부 행이 된다. 시연 테넌트가 정확히 이 경우다(시드가 자기 uuid5 로
    이미 만들어 뒀다).
    """

    tenant_id = seed_tenants["tenant_a"]
    existing = "88888888-8888-4888-8888-888888888888"
    assert existing != service_principal_id(tenant_id)
    pg_admin.execute(
        "INSERT INTO proactive_service_principals("
        "tenant_id,principal_id,credential_version,revocation_epoch,active,change_reason_ref) "
        "VALUES (%s,%s,'seeded-v1',0,true,'test://existing')",
        (tenant_id, existing),
    )

    report = _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    assert report["principals"] == 0
    for row in _registry_rows(pg_admin, tenant_id):
        assert row["identity_snapshot"]["actor_id"] == existing
        assert row["identity_snapshot"]["actor_role"] == "platform_service_account"


def test_a_disabled_automation_is_not_switched_back_on(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 점주가 끈 것을 Job 이 **매분 되켜면** 사용자의 선택이 어디에도 안 남는다."""

    tenant_id = seed_tenants["tenant_a"]
    provisioner = _provisioner([tenant_id], app_conn_factory, admin_conn_factory)
    provisioner.provision_once()
    target = default_automation_id(
        tenant_id, seed_tenants["store_a"], DEFAULT_AUTOMATIONS[0].capability
    )
    pg_admin.execute(
        "UPDATE automation_registry SET enabled=false WHERE tenant_id=%s AND id=%s",
        (tenant_id, target),
    )

    provisioner.provision_once()

    row = pg_admin.execute(
        "SELECT enabled FROM automation_registry WHERE tenant_id=%s AND id=%s",
        (tenant_id, target),
    ).fetchone()
    assert row["enabled"] is False


def test_the_provisioned_principal_passes_the_run_factory_gate(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 **실제 소비자로** 확인한다 — 이 게이트는 9가지를 한꺼번에 요구한다.

    특히 `human_membership is False` 다. 주체 id 가 사람 사용자와 겹치면 등록은 멀쩡히
    되고 **자율 run 만** 통째로 `PermissionDenied` 가 된다.
    """

    tenant_id = seed_tenants["tenant_a"]
    _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    with app_conn_factory() as conn:
        GucTenantScope(tenant_id).apply(conn)
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as cur:
            principal = resolve_platform_service_principal_from_cursor(cur, tenant_id)

    assert principal.principal_id == service_principal_id(tenant_id)
    assert principal.active is True
    assert principal.credential_version == _CREDENTIAL


def test_the_scheduler_query_actually_picks_up_the_provisioned_rows(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 스케줄러는 `trigger_kind='schedule' AND enabled` 로만 고른다 — 그 절을 통과하는가."""

    tenant_id = seed_tenants["tenant_a"]
    _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    with app_conn_factory() as conn:
        GucTenantScope(tenant_id).apply(conn)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, cron_expr, store_id FROM automation_registry "
                "WHERE tenant_id=%s AND trigger_kind='schedule' AND enabled "
                "ORDER BY created_at",
                (tenant_id,),
            )
            rows = cur.fetchall()

    assert len(rows) == len(DEFAULT_AUTOMATIONS)
    assert all(row[1] for row in rows)
    assert all(row[2] is not None for row in rows)


def test_one_tenants_provisioning_does_not_reach_another(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 RLS 뒤에서 쓴다 — 스코프가 빠지면 여기서 B 의 매장에도 행이 선다."""

    tenant_a = seed_tenants["tenant_a"]
    tenant_b = seed_tenants["tenant_b"]

    _provisioner([tenant_a], app_conn_factory, admin_conn_factory).provision_once()

    assert _registry_rows(pg_admin, tenant_b) == []
    row = pg_admin.execute(
        "SELECT count(*) AS total FROM proactive_service_principals WHERE tenant_id=%s",
        (tenant_b,),
    ).fetchone()
    assert row["total"] == 0


def test_a_failing_tenant_does_not_stop_the_sweep(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """⚠️ 한 테넌트의 실패가 순회를 막으면 **뒤 테넌트는 실행된 적이 없다**.

    그 상태는 *"실패"* 가 아니라 침묵으로 보인다([[red-gate-hides-defects]]).
    """

    tenant_a = seed_tenants["tenant_a"]
    tenant_b = seed_tenants["tenant_b"]
    # A 의 주체를 폐기해 둔다 — `_ensure_principal` 이 활성 주체를 못 찾아 실패한다.
    pg_admin.execute(
        "INSERT INTO proactive_service_principals("
        "tenant_id,principal_id,credential_version,revocation_epoch,active,change_reason_ref) "
        "VALUES (%s,%s,'seeded-v1',0,true,'test://existing')",
        (tenant_a, "77777777-7777-4777-8777-777777777777"),
    )
    pg_admin.execute(
        "UPDATE proactive_service_principals SET active=false, revocation_epoch=1, "
        "change_reason_ref='test://revoked' WHERE tenant_id=%s",
        (tenant_a,),
    )

    report = _provisioner(
        [tenant_a, tenant_b], app_conn_factory, admin_conn_factory
    ).provision_once()

    assert report["errors"] == [tenant_a]
    assert report["automations"] == len(DEFAULT_AUTOMATIONS)
    assert len(_registry_rows(pg_admin, tenant_b)) == len(DEFAULT_AUTOMATIONS)
    assert _registry_rows(pg_admin, tenant_a) == []


# ── PLAN_61 P6.9 — 같은 순회가 **기준**도 심는다 ────────────────────────────


def test_an_active_store_without_an_industry_is_counted_not_silent(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔴 **등록 폼이 업종을 받지 않는다** (`onboarding.create_store` 실측 2026-08-31).

    그래서 제품으로 만든 매장은 `biz_type` 이 NULL 이고 심을 것이 없다. 그 상태를 그냥
    *"기준 0건"* 으로 두면 *"심을 대상이 없었다"* 와 같은 로그가 된다
    ([[zero-firings-looks-like-idle]]) — 숫자를 갈라서 낸다.
    """
    tenant_id = seed_tenants["tenant_a"]

    report = _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    assert report["standards"] == 0
    assert report["stores_without_industry"] == 1, "업종을 모른 매장이 보고에 안 잡힌다"


def test_a_cafe_gets_its_standards_in_the_same_sweep(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🥇 **양성 대조 겸 관통.** 시연 시드가 실제로 넣는 한글 값(`'카페'`)으로 잰다.

    🔒 카탈로그 이름은 `cafe` 다. 이 테스트가 한글 값을 쓰는 이유가 그것이다 — 정본
    이름으로만 재면 별칭이 끊겨도 초록이고, 프로덕션에서만 조용히 0건이 된다.
    """
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "UPDATE stores SET biz_type='카페', onboarding_state='STORE_ACTIVE' WHERE id=%s",
        (store_id,),
    )

    report = _provisioner([tenant_id], app_conn_factory, admin_conn_factory).provision_once()

    assert report["stores_without_industry"] == 0
    assert report["standards"] == 8, "카페 기본값 8항목(open 3 · close 5)이 안 심겼다"
    grounded = pg_admin.execute(
        "SELECT DISTINCT kind FROM work_item_groundings WHERE tenant_id=%s", (tenant_id,)
    ).fetchall()
    assert {row["kind"] for row in grounded} == {"default"}


def test_the_sweep_does_not_grow_the_standards_every_minute(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 매분 도는 Job 이다 — 늘어나면 **하루 만에 1,440배**다."""
    tenant_id = seed_tenants["tenant_a"]
    pg_admin.execute(
        "UPDATE stores SET biz_type='cafe', onboarding_state='STORE_ACTIVE' WHERE id=%s",
        (seed_tenants["store_a"],),
    )
    provisioner = _provisioner([tenant_id], app_conn_factory, admin_conn_factory)

    provisioner.provision_once()
    provisioner.provision_once()

    count = pg_admin.execute(
        "SELECT count(*) AS n FROM work_item_groundings WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    assert count["n"] == 8
