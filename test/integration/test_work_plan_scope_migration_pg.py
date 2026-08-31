"""PLAN_61 — `0097` 이 연 선언 층위가 실제 스키마에서 성립하는가.

🔴 **이 파일은 두 번 산다.**

*Phase 0.1(탐침)* 에서는 `0097` 을 만들기 **전에** DDL 을 트랜잭션 안에서 실행하고 롤백해
*"이 마이그레이션이 안전한가"* 를 쟀다. 그때 계획이 몰랐던 셋을 찾았다:

  ① 참조가 **둘**이다 — `operation_template_items` 와 **`operation_sessions`**
  ② 제약 이름이 63자에서 잘린다 (명명 규칙에서 유도하면 전부 틀린다)
  ③ 한 `ALTER TABLE` 에서 PK 드롭과 `DROP NOT NULL` 을 함께 못 쓴다

🥇 **그리고 `0097` 이 들어오자 그 탐침이 낡았다.** 같은 DDL 을 이미 적용된 스키마에 다시
실행하니 4건이 빨개졌다 — 결함이 아니라 **탐침의 수명이 끝난 것**이다(전체 스위트가
`5662 passed, 4 failed` 로 그것만 짚었다). 검증된 DDL 전문은 이제 `0097_work_plan_scope.sql`
에 있다.

*지금(회귀)* 이 파일은 **결과를 지킨다**: 브랜드/매장 공존 · 층위별 유일성 · 복합 FK 의
NULL 허용 · 세션 참조의 모양. 누가 `0097` 을 되돌리거나 제약을 다시 좁히면 여기가 빨개진다.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytestmark = pytest.mark.integration

_SHA_A = "a" * 64
_SHA_B = "b" * 64
_SHA_C = "c" * 64


def _insert_template(
    conn: Any, *, tenant: str, store: str | None, template_id: str, kind: str, sha: str
) -> None:
    conn.execute(
        "INSERT INTO operation_templates"
        " (tenant_id, store_id, template_id, version, operation_kind, effective_from,"
        "  timezone, calendar_rule, content_sha256, created_by)"
        " VALUES (%s, %s, %s, 1, %s, now(), 'Asia/Seoul', 'daily', %s, 'test')",
        (tenant, store, template_id, kind, sha),
    )


def test_store_id_is_nullable(pg_admin: Any) -> None:
    """🔒 `0097` 의 핵심 — NOT NULL 로 돌아가면 40개 매장이면 40벌이 된다."""
    row = pg_admin.execute(
        "SELECT a.attnotnull FROM pg_attribute a"
        " WHERE a.attrelid = 'operation_templates'::regclass AND a.attname = 'store_id'"
    ).fetchone()
    assert row["attnotnull"] is False


def test_primary_key_no_longer_includes_store(pg_admin: Any) -> None:
    """PK 에서 `store_id` 가 빠졌다 — PK 컬럼은 NULL 을 담을 수 없기 때문이다."""
    row = pg_admin.execute(
        "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint"
        " WHERE conrelid = 'operation_templates'::regclass AND contype = 'p'"
    ).fetchone()
    assert "store_id" not in row["def"], row["def"]
    assert "tenant_id, template_id, version" in row["def"]


def test_brand_row_and_store_row_coexist(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """`store_id IS NULL`(브랜드) 행이 매장 행과 나란히 산다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    store_tpl, brand_tpl = str(uuid.uuid4()), str(uuid.uuid4())
    _insert_template(
        pg_admin, tenant=tenant, store=store, template_id=store_tpl, kind="open", sha=_SHA_A
    )
    _insert_template(
        pg_admin, tenant=tenant, store=None, template_id=brand_tpl, kind="open", sha=_SHA_B
    )

    rows = pg_admin.execute(
        "SELECT store_id IS NULL AS is_brand FROM operation_templates"
        " WHERE template_id IN (%s, %s) ORDER BY 1",
        (store_tpl, brand_tpl),
    ).fetchall()
    assert [r["is_brand"] for r in rows] == [False, True]


def test_partial_unique_admits_one_brand_plan_per_kind(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """브랜드 선언은 (테넌트, 종류, 버전)당 하나다 — NULL != NULL 을 partial index 가 메운다."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    _insert_template(
        pg_admin, tenant=tenant, store=None, template_id=str(uuid.uuid4()), kind="open", sha=_SHA_A
    )
    with pytest.raises(psycopg.errors.UniqueViolation):
        _insert_template(
            pg_admin,
            tenant=tenant,
            store=None,
            template_id=str(uuid.uuid4()),
            kind="open",
            sha=_SHA_B,
        )


def test_two_stores_may_hold_the_same_kind(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 **양성 대조.** 위 유일성이 '아무것도 못 넣는다' 로 통과하는 것을 막는다."""
    tenant, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    store_a2 = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A2')", (store_a2, tenant)
    )
    _insert_template(
        pg_admin,
        tenant=tenant,
        store=store_a,
        template_id=str(uuid.uuid4()),
        kind="open",
        sha=_SHA_A,
    )
    _insert_template(
        pg_admin,
        tenant=tenant,
        store=store_a2,
        template_id=str(uuid.uuid4()),
        kind="open",
        sha=_SHA_B,
    )
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_templates"
        " WHERE tenant_id = %s AND store_id IS NOT NULL",
        (tenant,),
    ).fetchone()
    assert count["n"] == 2


def test_composite_fk_admits_a_null_store(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 복합 FK 는 MATCH SIMPLE 이라 한 컬럼이 NULL 이면 검사를 건너뛴다.

    `automation_registry.store_id` 가 이미 이 성질에 기대고 있다(`0024:8,21`).
    거짓이면 브랜드 행 자체가 못 들어간다.
    """
    _insert_template(
        pg_admin,
        tenant=seed_tenants["tenant_a"],
        store=None,
        template_id=str(uuid.uuid4()),
        kind="close",
        sha=_SHA_C,
    )
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_templates WHERE store_id IS NULL"
    ).fetchone()
    assert count["n"] == 1


def test_store_fk_still_rejects_an_unknown_store(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 NULL 을 허용한다고 **아무 매장이나** 허용하지는 않는다 — FK 가 살아 있다."""
    import psycopg

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _insert_template(
            pg_admin,
            tenant=seed_tenants["tenant_a"],
            store=str(uuid.uuid4()),
            template_id=str(uuid.uuid4()),
            kind="open",
            sha=_SHA_A,
        )


def test_template_items_follow_the_same_shape(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """브랜드 선언의 **항목**도 들어간다 — items 의 PK·FK 도 함께 좁혀졌다."""
    tenant = seed_tenants["tenant_a"]
    template_id = str(uuid.uuid4())
    _insert_template(
        pg_admin, tenant=tenant, store=None, template_id=template_id, kind="open", sha=_SHA_A
    )
    pg_admin.execute(
        "INSERT INTO operation_template_items"
        " (tenant_id, store_id, template_id, template_version, item_id, label, required_role,"
        "  due_offset_minutes, severity_on_miss, allowed_evidence_kinds,"
        "  minimum_evidence_count, privacy_class)"
        " VALUES (%s, NULL, %s, 1, 'i1', '냉장고 온도', 'staff', 0, 'warning',"
        "         ARRAY['photo']::text[], 1, 'internal')",
        (tenant, template_id),
    )
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_template_items WHERE template_id = %s", (template_id,)
    ).fetchone()
    assert count["n"] == 1


def test_sessions_reference_templates_without_store(pg_admin: Any) -> None:
    """🔴 Phase 0.1 이 찾은 **둘째 참조** — 세션의 템플릿 참조에서 `store_id` 가 빠졌다.

    세션 **자신의** `store_id` 컬럼은 그대로다. 세션은 언제나 한 매장의 것이다.
    """
    row = pg_admin.execute(
        "SELECT pg_get_constraintdef(c.oid) AS def FROM pg_constraint c"
        " WHERE c.conrelid = 'operation_sessions'::regclass AND c.contype = 'f'"
        "   AND c.confrelid = 'operation_templates'::regclass"
    ).fetchone()
    assert row is not None, "세션 → 템플릿 FK 가 사라졌다"
    referencing = row["def"].split("REFERENCES")[0]
    assert "store_id" not in referencing, row["def"]
    assert "template_sha256" in referencing, "버전 핀(sha256)이 참조에서 빠졌다"

    notnull = pg_admin.execute(
        "SELECT a.attnotnull FROM pg_attribute a"
        " WHERE a.attrelid = 'operation_sessions'::regclass AND a.attname = 'store_id'"
    ).fetchone()
    assert notnull["attnotnull"] is True, "세션의 store_id 가 nullable 이 됐다"
