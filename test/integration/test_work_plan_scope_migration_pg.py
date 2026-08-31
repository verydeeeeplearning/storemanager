"""PLAN_61 Phase 0.1 (V1) — `store_id` 를 nullable 로 여는 것이 안전한가.

🔒 **탐침이다.** 실제 마이그레이션(0097)을 만들기 **전에** 재려는 것이므로, DDL 을
트랜잭션 안에서 실행하고 검증한 뒤 **롤백**한다. 스키마를 영구히 바꾸지 않는다.
(PostgreSQL 은 DDL 이 트랜잭션 안전이라 이게 가능하다.)

무엇을 재나:
  ① 기존 매장 템플릿 행이 ALTER 뒤에도 같은 값으로 읽히는가
  ② `store_id IS NULL`(브랜드) 행과 매장 행이 공존하는가
  ③ partial unique 가 브랜드 선언의 유일성을 지키는가

🔴 계획서 §2.4 는 참조가 하나(`operation_template_items`)라고 적었지만 실측은 **둘**이다 —
`operation_sessions` 도 `(tenant_id, store_id, template_id, version, content_sha256)` 으로
UNIQUE ② 를 참조한다. 그래서 세션의 템플릿 참조에서 `store_id` 를 빼야 한다(세션 자신의
`store_id` 컬럼은 그대로 둔다 — 세션은 언제나 한 매장의 것이다).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytestmark = pytest.mark.integration

# 실물 제약 이름. 🔴 Postgres 가 63자에서 자르므로 규칙에서 유도하면 틀린다 — `\d` 로 확인했다.
#
# 🔴 **문을 반드시 나눈다** (2026-08-31 실측). 한 `ALTER TABLE` 안에서
# `DROP CONSTRAINT ..._pkey` 와 `ALTER COLUMN store_id DROP NOT NULL` 을 함께 쓰면
# `InvalidTableDefinition: column "store_id" is in a primary key` 로 죽는다 —
# Postgres 가 문 전체를 평가할 때 PK 가 아직 살아 있다고 본다.
DROP_SQL = """
-- ① 참조하는 FK 를 먼저 뗀다. **둘이다** — items 와 sessions.
ALTER TABLE operation_sessions
  DROP CONSTRAINT operation_sessions_tenant_id_store_id_template_id_template_fkey;
ALTER TABLE operation_template_items
  DROP CONSTRAINT operation_template_items_tenant_id_store_id_template_id_te_fkey;

-- ② 제약을 뗀다.
ALTER TABLE operation_templates
  DROP CONSTRAINT operation_templates_pkey,
  DROP CONSTRAINT operation_templates_tenant_id_store_id_operation_kind_versi_key,
  DROP CONSTRAINT operation_templates_tenant_id_store_id_template_id_version__key;

-- ③ 그다음에야 NOT NULL 을 풀 수 있다.
ALTER TABLE operation_templates ALTER COLUMN store_id DROP NOT NULL;

-- ④ 새 키.
ALTER TABLE operation_templates
  ADD PRIMARY KEY (tenant_id, template_id, version),
  ADD UNIQUE (tenant_id, template_id, version, content_sha256);

-- ⑤ 층위별 유일성. NULL != NULL 이라 한 인덱스로는 안 된다.
CREATE UNIQUE INDEX operation_templates_brand_kind_version_uq
  ON operation_templates (tenant_id, operation_kind, version)
  WHERE store_id IS NULL;
CREATE UNIQUE INDEX operation_templates_store_kind_version_uq
  ON operation_templates (tenant_id, store_id, operation_kind, version)
  WHERE store_id IS NOT NULL;

-- ⑥ items 도 같은 순서를 지킨다.
ALTER TABLE operation_template_items DROP CONSTRAINT operation_template_items_pkey;
ALTER TABLE operation_template_items ALTER COLUMN store_id DROP NOT NULL;
ALTER TABLE operation_template_items
  ADD PRIMARY KEY (tenant_id, template_id, template_version, item_id),
  ADD FOREIGN KEY (tenant_id, template_id, template_version)
    REFERENCES operation_templates(tenant_id, template_id, version);

-- ⑦ 세션의 템플릿 참조에서 store_id 를 뺀다. 세션 자신의 store_id 컬럼은 그대로다.
ALTER TABLE operation_sessions
  ADD FOREIGN KEY (tenant_id, template_id, template_version, template_sha256)
    REFERENCES operation_templates(tenant_id, template_id, version, content_sha256);
"""

_SHA_A = "a" * 64
_SHA_B = "b" * 64


def _insert_template(
    conn: Any, *, tenant: str, store: str | None, template_id: str, kind: str, sha: str
) -> None:
    conn.execute(
        "INSERT INTO operation_templates"
        " (tenant_id, store_id, template_id, version, operation_kind, effective_from,"
        "  timezone, calendar_rule, content_sha256, created_by)"
        " VALUES (%s, %s, %s, 1, %s, now(), 'Asia/Seoul', 'daily', %s, 'probe')",
        (tenant, store, template_id, kind, sha),
    )


@pytest.fixture
def probe(admin_conn_factory: Any, seed_tenants: dict[str, str]) -> Any:
    """DDL 을 적용한 뒤 **롤백하는** 연결. 스키마를 영구히 바꾸지 않는다."""
    conn = admin_conn_factory()
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def test_nullable_store_id_preserves_existing_rows(
    pg_admin: Any, probe: Any, seed_tenants: dict[str, str]
) -> None:
    """마이그레이션 전에 넣은 매장 템플릿이 ALTER 뒤에도 같은 값으로 읽힌다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    template_id = str(uuid.uuid4())
    _insert_template(
        pg_admin, tenant=tenant, store=store, template_id=template_id, kind="open", sha=_SHA_A
    )
    pg_admin.execute(
        "INSERT INTO operation_template_items"
        " (tenant_id, store_id, template_id, template_version, item_id, label, required_role,"
        "  due_offset_minutes, severity_on_miss, allowed_evidence_kinds,"
        "  minimum_evidence_count, privacy_class)"
        " VALUES (%s, %s, %s, 1, 'i1', '냉장고 온도', 'staff', 0, 'warning',"
        "         ARRAY['photo']::text[], 1, 'internal')",
        (tenant, store, template_id),
    )

    before = probe.execute(
        "SELECT store_id, content_sha256 FROM operation_templates WHERE template_id = %s",
        (template_id,),
    ).fetchone()

    probe.execute(DROP_SQL)

    after = probe.execute(
        "SELECT store_id, content_sha256 FROM operation_templates WHERE template_id = %s",
        (template_id,),
    ).fetchone()
    items = probe.execute(
        "SELECT count(*) FROM operation_template_items WHERE template_id = %s", (template_id,)
    ).fetchone()

    assert after == before, "ALTER 가 기존 행의 값을 바꿨다"
    assert items[0] == 1, "항목 행이 사라졌다 — PK 재구성이 데이터를 잃었다"


def test_brand_row_and_store_row_coexist(
    pg_admin: Any, probe: Any, seed_tenants: dict[str, str]
) -> None:
    """`store_id IS NULL`(브랜드) 행이 매장 행과 나란히 산다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    store_tpl, brand_tpl = str(uuid.uuid4()), str(uuid.uuid4())
    _insert_template(
        pg_admin, tenant=tenant, store=store, template_id=store_tpl, kind="open", sha=_SHA_A
    )

    probe.execute(DROP_SQL)
    _insert_template(
        probe, tenant=tenant, store=None, template_id=brand_tpl, kind="open", sha=_SHA_B
    )

    rows = probe.execute(
        "SELECT store_id IS NULL AS is_brand FROM operation_templates"
        " WHERE template_id IN (%s, %s) ORDER BY 1",
        (store_tpl, brand_tpl),
    ).fetchall()
    assert [r[0] for r in rows] == [False, True], "브랜드 행과 매장 행이 공존하지 않는다"


def test_partial_unique_admits_one_brand_plan_per_kind(
    probe: Any, seed_tenants: dict[str, str]
) -> None:
    """브랜드 선언은 (테넌트, 종류, 버전)당 하나다 — NULL != NULL 을 partial index 가 메운다."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    probe.execute(DROP_SQL)
    _insert_template(
        probe, tenant=tenant, store=None, template_id=str(uuid.uuid4()), kind="open", sha=_SHA_A
    )

    with pytest.raises(psycopg.errors.UniqueViolation):
        _insert_template(
            probe, tenant=tenant, store=None, template_id=str(uuid.uuid4()), kind="open", sha=_SHA_B
        )


def test_composite_fk_admits_a_null_store(probe: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 복합 FK 는 MATCH SIMPLE 이라 한 컬럼이 NULL 이면 검사를 건너뛴다.

    `automation_registry.store_id` 가 이미 이 성질에 기대고 있다(`0024:8,21`).
    그 전제가 참인지 여기서 직접 확인한다 — 거짓이면 브랜드 행 자체가 못 들어간다.
    """
    tenant = seed_tenants["tenant_a"]
    probe.execute(DROP_SQL)
    _insert_template(
        probe, tenant=tenant, store=None, template_id=str(uuid.uuid4()), kind="close", sha=_SHA_A
    )
    count = probe.execute(
        "SELECT count(*) FROM operation_templates WHERE store_id IS NULL"
    ).fetchone()
    assert count[0] == 1, "stores 를 향한 복합 FK 가 NULL store_id 를 거부했다"
