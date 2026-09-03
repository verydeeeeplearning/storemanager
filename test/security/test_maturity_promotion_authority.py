"""성숙도 승격은 **권한이다** (PLAN_61 Phase 6.7).

🔴 **M2 = 차단 권한이다.** ✓ 하나가 그 항목의 `BLOCK` 게이트를 살리므로, 누가 그것을 누를
수 있는지는 UX 문제가 아니라 **인가 문제**다. 직원이 스스로 확인해 자기 영업을 막는 기준을
세울 수 있으면, 그것은 곧 권한 상승이다.

## 🔒 두 겹으로 막는다 — 그리고 둘을 **각각** 잰다

    ① use case   역할 allowlist (`owner`·`hq_admin`·`store_manager`)
    ② RLS        `WITH CHECK (f02_has_store_role(...))`

한 겹만 재면 다른 겹이 조용히 열려도 초록이다. 실제로 이 레포는 그 실수를 한 적이 있다 —
화면은 막는데 백엔드가 안 막거나(`[[ui-capability-vs-backend-authority]]`), 반대로 백엔드만
막아 화면이 100% 실패하는 버튼을 그렸다.

## 🥇 양성 대조를 먼저 둔다

거부 단언만 있는 인가 테스트는 아무것도 증명하지 않는다 — 조립이 통째로 깨져도 초록이다.
그래서 *"점주는 실제로 할 수 있다"* 를 먼저 고정한다.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = pytest.mark.security

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_ITEM = "close_lock"


def _writer(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    return PostgresStandardsWriter(conn_factory)


def _confirmations(conn_factory: Any) -> Any:
    from src.infrastructure.persistence.standard_confirmations import (
        PostgresStandardConfirmations,
    )

    return PostgresStandardConfirmations(conn_factory)


def _bootstrap(conn_factory: Any, tenant: str, store: str) -> None:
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


def _confirm(conn_factory: Any, *, tenant: str, store: str, ref: Any, role: str) -> None:
    from src.application.use_cases.confirm_standard import confirm_standard

    confirm_standard(
        tenant_id=tenant,
        store_id=store,
        ref=ref,
        actor_id=str(uuid.uuid4()),
        actor_role=role,
        at=_NOW,
        confirmations=_confirmations(conn_factory),
    )


# ── ① use case 층 ───────────────────────────────────────────────────────────


def test_an_owner_can_confirm(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🥇 **양성 대조 먼저.** 없으면 아래 거부들이 *"전부 거부"* 로도 통과한다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)

    _confirm(
        admin_conn_factory, tenant=tenant, store=store, ref=_ref(pg_admin, tenant), role="owner"
    )

    count = pg_admin.execute(
        "SELECT count(*) AS n FROM standard_confirmations WHERE tenant_id=%s", (tenant,)
    ).fetchone()
    assert count["n"] == 1


def test_only_authorized_roles_can_confirm(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 직원이 ✓ 로 **차단 기준**을 만들 수 없다. 감사자도 아니다 — 읽는 사람이다.

    ⚠️ 허용 집합은 이 레포의 기존 쓰기 경계와 **같다**(`0062` 의 정책 12곳) —
    `owner`·`hq_admin`·`store_manager`. 여기서만 다르면 같은 사람이 화면마다 다른 권한을
    갖는다.
    """
    from src.domain.errors import PermissionDenied

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)

    for role in ("staff", "auditor", "platform_service_account"):
        with pytest.raises(PermissionDenied):
            _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, role=role)

    count = pg_admin.execute(
        "SELECT count(*) AS n FROM standard_confirmations WHERE tenant_id=%s", (tenant,)
    ).fetchone()
    assert count["n"] == 0, "거부했다고 말하면서 행은 썼다"


def test_an_agent_cannot_confirm_on_its_own(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 **Q3 — 권한은 사람이다. agent 는 제안만.**

    자율 run 의 주인은 `platform_service_account` 다(`frozen_automation_snapshots`).
    그것이 확인할 수 있으면 에이전트가 **스스로 차단 권한을 발급**하는 것이다.
    """
    from src.domain.errors import PermissionDenied
    from src.infrastructure.runtime.automation_provisioning import service_principal_id

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)

    from src.application.use_cases.confirm_standard import confirm_standard

    with pytest.raises(PermissionDenied):
        confirm_standard(
            tenant_id=tenant,
            store_id=store,
            ref=_ref(pg_admin, tenant),
            actor_id=service_principal_id(tenant),
            actor_role="platform_service_account",
            at=_NOW,
            confirmations=_confirmations(admin_conn_factory),
        )


def test_withdrawal_is_the_same_authority(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 철회도 같은 권한이다.

    느슨하면 직원이 점주의 확인을 지워 **차단을 스스로 푼다**. 반대로 더 조이면 잘못 누른
    ✓ 를 되돌릴 사람이 줄어 [[ui-capability-vs-backend-authority]] 가 된다.
    """
    from src.application.use_cases.confirm_standard import withdraw_standard
    from src.domain.errors import PermissionDenied

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    _confirm(admin_conn_factory, tenant=tenant, store=store, ref=ref, role="owner")

    with pytest.raises(PermissionDenied):
        withdraw_standard(
            tenant_id=tenant,
            store_id=store,
            ref=ref,
            actor_id=str(uuid.uuid4()),
            actor_role="staff",
            at=_NOW,
            confirmations=_confirmations(admin_conn_factory),
        )


# ── ② RLS 층 (use case 를 우회해도 막히는가) ────────────────────────────────


def _as_actor(conn: Any, *, tenant: str, user: str, role: str) -> None:
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant,))
    conn.execute(
        "SELECT set_config('request.jwt.claims', %s, false)",
        (json.dumps({"sub": user, "app_metadata": {"tenant_id": tenant, "role": role}}),),
    )


def _member(conn: Any, *, tenant: str, store: str | None, user: str, role: str) -> None:
    conn.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status)"
        " VALUES (%s,%s,%s,%s,%s,'active')",
        (str(uuid.uuid4()), tenant, user, store, role),
    )


def _raw_insert(conn: Any, *, tenant: str, store: str, ref: Any, user: str) -> None:
    conn.execute(
        "INSERT INTO standard_confirmations"
        " (tenant_id, confirmation_id, store_id, template_id, template_version, item_id,"
        "  event, actor_id, actor_role, decided_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,'confirm',%s,'staff',now())",
        (
            tenant,
            str(uuid.uuid4()),
            store,
            ref.template_id,
            ref.template_version,
            ref.item_id,
            user,
        ),
    )


def test_rls_refuses_a_staff_confirmation_even_without_the_use_case(
    pg_admin: Any, admin_conn_factory: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 **두 번째 겹.** use case 를 우회한 SQL 도 막혀야 한다 — 시드·마이그레이션이 그 문이다."""
    import psycopg

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _bootstrap(admin_conn_factory, tenant, store)
    ref = _ref(pg_admin, tenant)
    worker = str(uuid.uuid4())
    _member(pg_admin, tenant=tenant, store=store, user=worker, role="staff")

    with app_conn_factory() as conn:
        _as_actor(conn, tenant=tenant, user=worker, role="staff")
        # 🔒 **정책에 닿았는지까지** 본다. 아무 예외나 받으면 FK·NOT NULL 에 막힌 것을
        #    거부로 오독한다([[4xx-without-reaching-authz]]).
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            _raw_insert(conn, tenant=tenant, store=store, ref=ref, user=worker)


def test_rls_refuses_a_confirmation_across_tenants(
    pg_admin: Any, admin_conn_factory: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 B 테넌트의 점주가 A 의 기준을 확인할 수 없다."""
    import psycopg

    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b = seed_tenants["tenant_b"]
    _bootstrap(admin_conn_factory, tenant_a, store_a)
    ref = _ref(pg_admin, tenant_a)
    outsider = str(uuid.uuid4())
    _member(pg_admin, tenant=tenant_b, store=seed_tenants["store_b"], user=outsider, role="owner")

    with app_conn_factory() as conn:
        _as_actor(conn, tenant=tenant_b, user=outsider, role="owner")
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            _raw_insert(conn, tenant=tenant_a, store=store_a, ref=ref, user=outsider)
