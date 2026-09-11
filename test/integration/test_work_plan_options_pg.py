"""PLAN_61 Phase 2 — `0099` 의 옵션이 실제 스키마에서 도메인 계약과 맞는가.

🥇 **도메인 단위 테스트만으로는 부족하다.** 도메인이 막는 것을 DB 도 막아야 한다 —
API 를 우회한 시드나 마이그레이션이 들어오는 문이 있고, 그때 도메인은 관여하지 않는다.
반대로 도메인이 **허용**하는 것을 DB 가 막으면 그 기능은 production 에서만 죽는다.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytestmark = pytest.mark.integration

_SHA = "a" * 64


def _insert(conn: Any, *, tenant: str, kind: str = "open", **cols: Any) -> str:
    template_id = str(uuid.uuid4())
    extra_names = "".join(f", {name}" for name in cols)
    extra_values = "".join(f", {value}" for value in cols.values())
    conn.execute(
        "INSERT INTO operation_templates"
        " (tenant_id, store_id, template_id, version, operation_kind, effective_from,"
        f"  timezone, calendar_rule, content_sha256, created_by{extra_names})"
        " VALUES (%s, NULL, %s, 1, %s, now(), 'Asia/Seoul', 'daily', %s, 'test'"
        f"{extra_values})",
        (tenant, template_id, kind, _SHA),
    )
    return template_id


def test_operation_kind_admits_a_new_name(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """`open`·`close` 밖의 종류가 산다 — 주간 재고실사가 같은 표를 쓴다."""
    template_id = _insert(pg_admin, tenant=seed_tenants["tenant_a"], kind="weekly_inventory")
    row = pg_admin.execute(
        "SELECT operation_kind FROM operation_templates WHERE template_id = %s", (template_id,)
    ).fetchone()
    assert row["operation_kind"] == "weekly_inventory"


def test_sessions_admit_the_same_new_kind(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔴 세션 쪽 CHECK 도 함께 풀렸다 — 안 풀면 템플릿은 만들어지는데 세션이 안 열린다.

    그 실패는 *"선언은 됐는데 실행이 안 된다"* 로 나타나 원인을 안 닮는다.
    """
    row = pg_admin.execute(
        "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint"
        " WHERE conname = 'operation_sessions_operation_kind_check'"
    ).fetchone()
    assert "'open'" not in row["def"], row["def"]


def test_cron_without_an_expression_is_rejected(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 이름만 있고 식이 없으면 조용히 안 돈다 — DB 도 막는다."""
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        _insert(pg_admin, tenant=seed_tenants["tenant_a"], recurrence="'cron'")


def test_cron_with_an_expression_is_admitted(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 **양성 대조.** 위 거부가 'cron 을 아예 못 쓴다' 로 통과하는 것을 막는다."""
    template_id = _insert(
        pg_admin,
        tenant=seed_tenants["tenant_a"],
        recurrence="'cron'",
        recurrence_expr="'0 9 * * 1'",
    )
    row = pg_admin.execute(
        "SELECT recurrence, recurrence_expr FROM operation_templates WHERE template_id = %s",
        (template_id,),
    ).fetchone()
    assert row["recurrence"] == "cron" and row["recurrence_expr"] == "0 9 * * 1"


def test_lead_days_round_trip(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    template_id = _insert(
        pg_admin,
        tenant=seed_tenants["tenant_a"],
        trigger_kind="'deadline'",
        lead_days="ARRAY[90,30,7]",
    )
    row = pg_admin.execute(
        "SELECT lead_days FROM operation_templates WHERE template_id = %s", (template_id,)
    ).fetchone()
    assert row["lead_days"] == [90, 30, 7]


def test_defaults_keep_existing_rows_unchanged(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 옵션을 안 주면 기존 의미 그대로 — 주기 없음 · schedule · forward · 예고 없음."""
    template_id = _insert(pg_admin, tenant=seed_tenants["tenant_a"])
    row = pg_admin.execute(
        "SELECT recurrence, trigger_kind, anchor, lead_days FROM operation_templates"
        " WHERE template_id = %s",
        (template_id,),
    ).fetchone()
    assert row == {
        "recurrence": None,
        "trigger_kind": "schedule",
        "anchor": "forward",
        "lead_days": [],
    }


def _insert_item(conn: Any, *, tenant: str, template_id: str, **cols: Any) -> None:
    extra_names = "".join(f", {name}" for name in cols)
    extra_values = "".join(f", {value}" for value in cols.values())
    conn.execute(
        "INSERT INTO operation_template_items"
        " (tenant_id, store_id, template_id, template_version, item_id, label, required_role,"
        "  due_offset_minutes, severity_on_miss, allowed_evidence_kinds,"
        f"  minimum_evidence_count, privacy_class{extra_names})"
        " VALUES (%s, NULL, %s, 1, 'i1', '항목', 'staff', 0, 'warning',"
        f"         ARRAY['photo']::text[], 1, 'internal'{extra_values})",
        (tenant, template_id),
    )


def test_provisional_item_must_name_its_source(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 출처 없는 임시 기준은 '임시' 라고 말할 근거가 없다 — DB 도 막는다."""
    import psycopg

    tenant = seed_tenants["tenant_a"]
    template_id = _insert(pg_admin, tenant=tenant)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_item(pg_admin, tenant=tenant, template_id=template_id, provisional="true")


def test_provisional_with_source_is_admitted(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 **양성 대조.**"""
    tenant = seed_tenants["tenant_a"]
    template_id = _insert(pg_admin, tenant=tenant)
    _insert_item(
        pg_admin,
        tenant=tenant,
        template_id=template_id,
        provisional="true",
        default_source="'industry:cafe'",
    )
    row = pg_admin.execute(
        "SELECT provisional, default_source FROM operation_template_items WHERE template_id = %s",
        (template_id,),
    ).fetchone()
    assert row["provisional"] is True and row["default_source"] == "industry:cafe"


def test_offset_beyond_one_day_is_admitted_by_the_schema(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 P3 역산은 90일 전에 시작한다 — 스키마가 그것을 담아야 한다.

    ⚠️ 주기가 있는 선언(P1)에는 도메인이 여전히 ±1440 을 강제한다. 항목만 보면 어느
    패턴의 것인지 알 수 없으므로 그 좁은 규칙은 `WorkPlan` 이 소유한다.
    """
    tenant = seed_tenants["tenant_a"]
    template_id = _insert(pg_admin, tenant=tenant, kind="new_store")
    pg_admin.execute(
        "INSERT INTO operation_template_items"
        " (tenant_id, store_id, template_id, template_version, item_id, label, required_role,"
        "  due_offset_minutes, severity_on_miss, allowed_evidence_kinds,"
        "  minimum_evidence_count, privacy_class)"
        " VALUES (%s, NULL, %s, 1, 'permit', '인허가', 'owner', %s, 'critical',"
        "         ARRAY['text']::text[], 1, 'internal')",
        (tenant, template_id, -90 * 1440),
    )
    row = pg_admin.execute(
        "SELECT due_offset_minutes FROM operation_template_items WHERE template_id = %s",
        (template_id,),
    ).fetchone()
    assert row["due_offset_minutes"] == -129600


def test_depends_on_round_trips(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    tenant = seed_tenants["tenant_a"]
    template_id = _insert(pg_admin, tenant=tenant)
    _insert_item(pg_admin, tenant=tenant, template_id=template_id, depends_on="ARRAY['a','b']")
    row = pg_admin.execute(
        "SELECT depends_on FROM operation_template_items WHERE template_id = %s", (template_id,)
    ).fetchone()
    assert row["depends_on"] == ["a", "b"]


def test_gates_are_tenant_isolated(
    pg_admin: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 게이트도 테넌트 경계 안에 있다 — 차단 규칙이 새면 남의 영업을 막을 수 있다."""
    a, b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    template_id = _insert(pg_admin, tenant=a)
    pg_admin.execute(
        "INSERT INTO work_plan_gates"
        " (tenant_id, template_id, template_version, gate_id, condition, on_violation)"
        " VALUES (%s, %s, 1, 'g1', 'temp_ok', 'block')",
        (a, template_id),
    )

    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    # Parent visibility now governs gate contents. Use real active readers in
    # both tenants while retaining the original isolation/positive assertions.
    for tenant_id, actor_id in ((a, "gate-reader-a"), (b, "gate-reader-b")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,%s,NULL,'hq_admin','active')",
            (str(uuid.uuid4()), tenant_id, actor_id),
        )
    with app_conn_factory() as conn:
        GucTenantScope(b, actor_id="gate-reader-b", actor_role="hq_admin").apply(conn)
        assert conn.execute("SELECT gate_id FROM work_plan_gates").fetchall() == []
        GucTenantScope(a, actor_id="gate-reader-a", actor_role="hq_admin").apply(conn)
        assert len(conn.execute("SELECT gate_id FROM work_plan_gates").fetchall()) == 1


def test_gates_are_append_only(
    pg_admin: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 선언은 고치는 것이 아니라 새 버전을 넣는다 — `P4` 배포의 전제다."""
    import psycopg

    a = seed_tenants["tenant_a"]
    template_id = _insert(pg_admin, tenant=a)
    pg_admin.execute(
        "INSERT INTO work_plan_gates"
        " (tenant_id, template_id, template_version, gate_id, condition, on_violation)"
        " VALUES (%s, %s, 1, 'g1', 'temp_ok', 'block')",
        (a, template_id),
    )

    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (a,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE work_plan_gates SET on_violation = 'warn'")
