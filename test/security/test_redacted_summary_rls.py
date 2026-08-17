"""PLAN_50 Phase 1 — 정제 요약의 DB 층 방어.

API 층 인가는 `test/integration/test_redacted_summary_pg.py` 가 본다. 여기는 **그것이
뚫렸을 때**를 본다: 앱 역할이 직접 SQL 을 던져도 다른 테넌트가 보이지 않고, 남긴 글을
나중에 고칠 수 없어야 한다.

🔒 요약은 사람이 쓴 원문이라 **가장 값진 표적**이다. 사고 경위·고객 불만이 담기고,
그것이 새면 되돌릴 방법이 없다.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.security

_BODY = "3번 냉장고에서 물이 새고 있습니다."


def _insert(conn, tenant_id: str, store_id: str) -> str:
    summary_id = str(uuid4())
    now = datetime.now(UTC)
    conn.execute(
        "INSERT INTO redacted_summaries("
        "id,tenant_id,store_id,purpose,body,body_sha256,author_id,author_role,"
        "idempotency_key,created_at,retention_until) "
        "VALUES (%s,%s,%s,'incident_summary',%s,%s,'staff-1','staff',%s,%s,%s)",
        (
            summary_id,
            tenant_id,
            store_id,
            _BODY,
            hashlib.sha256(_BODY.encode("utf-8")).hexdigest(),
            f"key-{uuid4()}",
            now,
            now + timedelta(days=365),
        ),
    )
    return summary_id


def test_summary_is_invisible_across_tenants(seed_tenants, app_conn_factory) -> None:
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b = seed_tenants["tenant_b"]

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_a).apply(conn)
        summary_id = _insert(conn, tenant_a, store_a)

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_b).apply(conn)
        assert (
            conn.execute(
                "SELECT count(*) FROM redacted_summaries WHERE id=%s", (summary_id,)
            ).fetchone()[0]
            == 0
        )

    with app_conn_factory() as conn, conn.transaction():
        # 🔒 스코프를 아예 안 걸면 **0건**이다 — fail-open 이 아니라 fail-closed.
        assert conn.execute("SELECT count(*) FROM redacted_summaries").fetchone()[0] == 0


def test_summary_cannot_be_written_into_another_tenant(seed_tenants, app_conn_factory) -> None:
    tenant_a = seed_tenants["tenant_a"]
    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]

    with pytest.raises(Exception) as caught:  # noqa: PT011 — RLS violation type is driver-owned
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            _insert(conn, tenant_b, store_b)
    # `WITH CHECK` 이 없으면 이 삽입이 통과한다 — 남의 테넌트에 글을 심을 수 있다.
    assert "policy" in str(caught.value).lower() or "row-level" in str(caught.value).lower()


def test_summary_is_append_only(seed_tenants, app_conn_factory) -> None:
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_a).apply(conn)
        summary_id = _insert(conn, tenant_a, store_a)

    # 🔒 요약은 "누가 그때 무엇을 썼는가" 의 기록이다. 고칠 수 있으면 사고 경위가
    #    조용히 바뀌고, 그 변경은 어디에도 남지 않는다.
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            conn.execute(
                "UPDATE redacted_summaries SET body='사실은 정전입니다.' WHERE id=%s",
                (summary_id,),
            )
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            conn.execute("DELETE FROM redacted_summaries WHERE id=%s", (summary_id,))


def test_store_reference_must_belong_to_the_same_tenant(seed_tenants, app_conn_factory) -> None:
    tenant_a = seed_tenants["tenant_a"]
    store_b = seed_tenants["store_b"]
    # 🔒 복합 FK 가 없으면 A 테넌트 행이 B 매장을 가리킬 수 있다. RLS 는 tenant 만 보므로
    #    그 행은 A 안에서 **정상으로 보인다** — 잘못된 매장에 사고 요약이 붙는다.
    with pytest.raises(Exception) as caught:  # noqa: PT011 — FK violation type is driver-owned
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            _insert(conn, tenant_a, store_b)
    assert "foreign key" in str(caught.value).lower()
