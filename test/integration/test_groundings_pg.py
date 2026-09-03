"""PLAN_61 Phase 5.15 — 근거 평면이 **실 스키마에서** 도메인과 같은 것을 막는다.

🥇 도메인 생성자가 이미 막는데 왜 DB 에도 두는가 — **API 를 우회한 시드·마이그레이션이
들어오는 문이 있고, 그때 도메인은 관여하지 않는다.** 빈 근거가 성숙도를 올리는 것은 곧
차단 권한이므로, 이 표는 두 겹으로 막는다.

🔴 그리고 **거부만 단언하지 않는다.** 도메인이 허용하는 것을 DB 가 막으면 그 기능은
production 에서만 죽는다 — 종류마다 양성 대조를 함께 둔다.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytestmark = pytest.mark.integration

_SHA = "a" * 64
_HASH64 = "b" * 64


def _template(conn: Any, tenant: str) -> str:
    template_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO operation_templates"
        " (tenant_id, store_id, template_id, version, operation_kind, effective_from,"
        "  timezone, calendar_rule, content_sha256, created_by)"
        " VALUES (%s, NULL, %s, 1, 'close', now(), 'Asia/Seoul', 'daily', %s, 'test')",
        (tenant, template_id, _SHA),
    )
    conn.execute(
        "INSERT INTO operation_template_items"
        " (tenant_id, store_id, template_id, template_version, item_id, label, required_role,"
        "  due_offset_minutes, severity_on_miss, allowed_evidence_kinds,"
        "  minimum_evidence_count, privacy_class)"
        " VALUES (%s, NULL, %s, 1, 'fridge', '냉장고', 'staff', 0, 'critical',"
        "         ARRAY['photo']::text[], 1, 'internal')",
        (tenant, template_id),
    )
    return template_id


def _insert(conn: Any, *, tenant: str, template_id: str, kind: str, **cols: Any) -> str:
    grounding_id = str(uuid.uuid4())
    names = "".join(f", {name}" for name in cols)
    values = "".join(f", {value}" for value in cols.values())
    conn.execute(
        "INSERT INTO work_item_groundings"
        f" (tenant_id, grounding_id, template_id, template_version, item_id, kind{names})"
        f" VALUES (%s, %s, %s, 1, 'fridge', %s{values})",
        (tenant, grounding_id, template_id, kind),
    )
    return grounding_id


# ── 종류별 필수 필드: 양성 대조 먼저 ─────────────────────────────────────────


def test_each_kind_is_admitted_when_complete(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 **양성 대조 먼저.** 없으면 아래 거부들이 *"전부 거부"* 로도 통과한다."""
    tenant = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, tenant)

    _insert(
        pg_admin,
        tenant=tenant,
        template_id=template_id,
        kind="observed",
        observed_lo="2.0",
        observed_hi="5.0",
        observed_n="30",
        observed_window_days="14",
        observed_metric="'degrees_celsius'",
    )
    _insert(
        pg_admin,
        tenant=tenant,
        template_id=template_id,
        kind="default",
        default_source="'industry:cafe'",
    )
    _insert(
        pg_admin,
        tenant=tenant,
        template_id=template_id,
        kind="confirmed",
        confirmed_by="'owner-1'",
        confirmed_at="now()",
    )
    _insert(
        pg_admin,
        tenant=tenant,
        template_id=template_id,
        kind="document",
        doc_id="'manual-2026'",
        page_idx="7",
        excerpt_hash=f"'{_HASH64}'",
    )

    rows = pg_admin.execute(
        "SELECT kind FROM work_item_groundings WHERE tenant_id = %s ORDER BY kind", (tenant,)
    ).fetchall()
    assert [r["kind"] for r in rows] == ["confirmed", "default", "document", "observed"]


@pytest.mark.parametrize(
    ("kind", "cols", "constraint"),
    [
        ("observed", {"observed_lo": "2.0"}, "work_item_groundings_observed_complete"),
        ("default", {}, "work_item_groundings_default_complete"),
        ("confirmed", {"confirmed_by": "'owner-1'"}, "work_item_groundings_confirmed_complete"),
        (
            "document",
            {"doc_id": "'manual-2026'", "page_idx": "7"},
            "work_item_groundings_document_complete",
        ),
    ],
)
def test_an_incomplete_grounding_is_refused(
    pg_admin: Any, seed_tenants: dict[str, str], kind: str, cols: dict[str, str], constraint: str
) -> None:
    """🔒 **제약 이름까지 확인한다.** `CheckViolation` 만 보면 다른 제약에 막힌 것을
    내 제약으로 오독한다([[4xx-without-reaching-authz]])."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, tenant)

    with pytest.raises(psycopg.errors.CheckViolation, match=constraint):
        _insert(pg_admin, tenant=tenant, template_id=template_id, kind=kind, **cols)


def test_an_inverted_observed_range_is_refused(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 뒤집힌 범위는 조용히 **아무것도 안 맞는** 범위가 된다 — 판정이 언제나 '벗어남'."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, tenant)

    with pytest.raises(psycopg.errors.CheckViolation, match="observed_ordered"):
        _insert(
            pg_admin,
            tenant=tenant,
            template_id=template_id,
            kind="observed",
            observed_lo="9.0",
            observed_hi="1.0",
            observed_n="30",
            observed_window_days="14",
            observed_metric="'degrees_celsius'",
        )


def test_a_doc_id_with_a_hash_is_refused(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 `doc_id#p{n}` 접기가 성립하려면 `#` 이 없어야 한다 — 있으면 왕복이 **다른 쪽**을 준다."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, tenant)

    with pytest.raises(psycopg.errors.CheckViolation, match="document_complete"):
        _insert(
            pg_admin,
            tenant=tenant,
            template_id=template_id,
            kind="document",
            doc_id="'manual#2026'",
            page_idx="7",
            excerpt_hash=f"'{_HASH64}'",
        )


def test_a_non_sha256_excerpt_hash_is_refused(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    import psycopg

    tenant = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, tenant)

    with pytest.raises(psycopg.errors.CheckViolation, match="excerpt_hash"):
        _insert(
            pg_admin,
            tenant=tenant,
            template_id=template_id,
            kind="document",
            doc_id="'manual-2026'",
            page_idx="7",
            excerpt_hash="'not-a-hash'",
        )


# ── 경계 ─────────────────────────────────────────────────────────────────────


def test_groundings_are_tenant_isolated(
    pg_admin: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 근거가 새면 남의 매장 기준으로 판정하게 된다."""
    a, b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    template_id = _template(pg_admin, a)
    _insert(
        pg_admin,
        tenant=a,
        template_id=template_id,
        kind="default",
        default_source="'industry:cafe'",
    )

    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (b,))
        assert conn.execute("SELECT grounding_id FROM work_item_groundings").fetchall() == []
        # 🥇 양성 대조 — 자기 테넌트에서는 보인다. 없으면 0행이 격리 때문인지
        #    아무것도 안 심겨서인지 구별되지 않는다.
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (a,))
        assert len(conn.execute("SELECT grounding_id FROM work_item_groundings").fetchall()) == 1


def test_a_confirmation_cannot_be_edited_or_deleted(
    pg_admin: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 확인을 **취소**하려면 행을 지우는 것이 아니라 철회 행이 필요하다.

    누가 언제 무엇을 되돌렸는지가 감사 대상이기 때문이다. 지우면 그 기록이 사라진다 —
    철회의 설계는 **Phase 6** 이 소유한다.
    """
    import psycopg

    a = seed_tenants["tenant_a"]
    template_id = _template(pg_admin, a)
    _insert(
        pg_admin,
        tenant=a,
        template_id=template_id,
        kind="confirmed",
        confirmed_by="'owner-1'",
        confirmed_at="now()",
    )

    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (a,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE work_item_groundings SET confirmed_by = 'someone'")
    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (a,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM work_item_groundings")


def test_a_grounding_must_point_at_a_real_item(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 없는 항목의 근거는 **아무도 안 읽는 행**이 된다 — FK 가 막는다."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    _template(pg_admin, tenant)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _insert(
            pg_admin,
            tenant=tenant,
            template_id=str(uuid.uuid4()),
            kind="default",
            default_source="'industry:cafe'",
        )
