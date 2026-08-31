"""PLAN_61 Phase 1.3 — `store_id` 를 nullable 로 열었을 때 **누가 브랜드 선언을 보는가**.

🔴 **계획서 §2.4 가 틀렸었다.** *"`operation_templates` 의 RLS 술어는 `tenant_id` 만 보고
`store_id` 를 보지 않는다"* 고 적었는데, 실측한 정책은 이렇다:

    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager','auditor'])

`store_id` 를 **함수에 넘긴다.** 그리고 그 함수는 `store_id IS NULL` 일 때 이렇게 갈린다:

    AND ( app.current_actor_role() IN ('owner','hq_admin')   -- ← NULL 이어도 통과
          OR membership.store_id = p_store_id )              -- ← NULL 이면 NULL(=거짓)

⇒ **`owner`·`hq_admin` 만 브랜드 선언을 읽고, `store_manager`·`auditor` 는 못 읽는다.**
그런데 상속이 성립하려면 **점장이 본사 표준을 읽어야 한다** — 그가 그것을 실행하는 사람이다.
`0098` 이 그 한 줄을 넓힌다. 이 파일이 넓힌 뒤에도 **cross-tenant 가 막히는지**를 지킨다.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytestmark = pytest.mark.security

_SHA_A = "a" * 64
_SHA_B = "b" * 64


def _insert(conn: Any, *, tenant: str, store: str | None, kind: str, sha: str) -> str:
    template_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO operation_templates"
        " (tenant_id, store_id, template_id, version, operation_kind, effective_from,"
        "  timezone, calendar_rule, content_sha256, created_by)"
        " VALUES (%s, %s, %s, 1, %s, now(), 'Asia/Seoul', 'daily', %s, 'test')",
        (tenant, store, template_id, kind, sha),
    )
    return template_id


def _member(conn: Any, *, tenant: str, store: str | None, user: str, role: str) -> None:
    conn.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status)"
        " VALUES (%s,%s,%s,%s,%s,'active')",
        (str(uuid.uuid4()), tenant, user, store, role),
    )


def _as_actor(conn: Any, *, tenant: str, user: str, role: str) -> None:
    """이 연결을 그 사람으로 만든다 — 테넌트 GUC + JWT claims 둘 다 세운다."""
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant,))
    conn.execute(
        "SELECT set_config('request.jwt.claims', %s, false)",
        (json.dumps({"sub": user, "app_metadata": {"tenant_id": tenant, "role": role}}),),
    )


def _visible(conn: Any, template_id: str) -> bool:
    rows = conn.execute(
        "SELECT template_id FROM operation_templates WHERE template_id = %s", (template_id,)
    ).fetchall()
    return bool(rows)


@pytest.fixture
def brand_and_store(pg_admin: Any, seed_tenants: dict[str, str]) -> dict[str, str]:
    """A 테넌트에 브랜드 선언 1 + A1 매장 선언 1, 그리고 사람 셋."""
    a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    owner, manager, outsider = (str(uuid.uuid4()) for _ in range(3))
    _member(pg_admin, tenant=a, store=None, user=owner, role="owner")
    _member(pg_admin, tenant=a, store=store_a, user=manager, role="store_manager")
    _member(
        pg_admin,
        tenant=seed_tenants["tenant_b"],
        store=seed_tenants["store_b"],
        user=outsider,
        role="owner",
    )
    return {
        "brand": _insert(pg_admin, tenant=a, store=None, kind="open", sha=_SHA_A),
        "store": _insert(pg_admin, tenant=a, store=store_a, kind="close", sha=_SHA_B),
        "owner": owner,
        "manager": manager,
        "outsider": outsider,
    }


def test_owner_reads_the_brand_plan(
    app_conn_factory: Any, seed_tenants: dict[str, str], brand_and_store: dict[str, str]
) -> None:
    """🥇 **양성 대조.** 아래 거부 단언들이 '아무것도 안 보인다' 로 통과하는 것을 막는다."""
    with app_conn_factory() as conn:
        _as_actor(
            conn, tenant=seed_tenants["tenant_a"], user=brand_and_store["owner"], role="owner"
        )
        assert _visible(conn, brand_and_store["brand"]), "본사가 자기 브랜드 선언을 못 읽는다"


def test_store_manager_reads_the_brand_plan(
    app_conn_factory: Any, seed_tenants: dict[str, str], brand_and_store: dict[str, str]
) -> None:
    """🔴 **상속의 전제다.** 점장이 본사 표준을 읽어야 그것을 실행한다.

    `0098` 전에는 실패한다 — `f02_has_store_role(NULL, ...)` 이 `membership.store_id = NULL`
    을 평가해 거짓이 되기 때문이다. 그 실패가 이 Phase 의 발견이다.
    """
    with app_conn_factory() as conn:
        _as_actor(
            conn,
            tenant=seed_tenants["tenant_a"],
            user=brand_and_store["manager"],
            role="store_manager",
        )
        assert _visible(conn, brand_and_store["brand"]), (
            "점장이 브랜드 선언을 못 읽는다 — 상속이 RLS 에서 막힌다"
        )


def test_store_manager_reads_its_own_store_plan(
    app_conn_factory: Any, seed_tenants: dict[str, str], brand_and_store: dict[str, str]
) -> None:
    with app_conn_factory() as conn:
        _as_actor(
            conn,
            tenant=seed_tenants["tenant_a"],
            user=brand_and_store["manager"],
            role="store_manager",
        )
        assert _visible(conn, brand_and_store["store"])


def test_brand_plan_is_invisible_across_tenants(
    app_conn_factory: Any, seed_tenants: dict[str, str], brand_and_store: dict[str, str]
) -> None:
    """🔒 넓힌 뒤에도 테넌트 경계는 그대로다 — 이것이 `0098` 의 조건이다."""
    with app_conn_factory() as conn:
        _as_actor(
            conn,
            tenant=seed_tenants["tenant_b"],
            user=brand_and_store["outsider"],
            role="owner",
        )
        assert not _visible(conn, brand_and_store["brand"]), "브랜드 선언이 다른 테넌트에게 보인다"
        assert not _visible(conn, brand_and_store["store"])


def test_guc_unset_sees_nothing(app_conn_factory: Any, brand_and_store: dict[str, str]) -> None:
    """🔒 GUC 미설정이면 fail-closed. nullable 이 이 성질을 흔들지 않는다."""
    with app_conn_factory() as conn:
        assert not _visible(conn, brand_and_store["brand"])
        assert not _visible(conn, brand_and_store["store"])


def test_member_of_another_store_cannot_read_this_store_plan(
    pg_admin: Any, app_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 같은 테넌트 안에서도 **매장** 선언은 그 매장 사람만 읽는다.

    브랜드를 넓히는 것이 매장 격리까지 넓히면 안 된다 — 다점포 점장이 남의 매장 표준을
    읽게 된다.
    """
    a, store_a, store_b2 = seed_tenants["tenant_a"], seed_tenants["store_a"], str(uuid.uuid4())
    pg_admin.execute("INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A2')", (store_b2, a))
    other = str(uuid.uuid4())
    _member(pg_admin, tenant=a, store=store_b2, user=other, role="store_manager")
    a1_plan = _insert(pg_admin, tenant=a, store=store_a, kind="open", sha=_SHA_A)

    with app_conn_factory() as conn:
        _as_actor(conn, tenant=a, user=other, role="store_manager")
        assert not _visible(conn, a1_plan), "A2 점장이 A1 의 매장 선언을 읽는다"


def test_cross_tenant_write_is_rejected(
    app_conn_factory: Any, seed_tenants: dict[str, str], brand_and_store: dict[str, str]
) -> None:
    """🔒 A 세션이 B 의 브랜드 선언을 만들 수 없다 (`WITH CHECK`)."""
    import psycopg

    with app_conn_factory() as conn:
        _as_actor(
            conn, tenant=seed_tenants["tenant_a"], user=brand_and_store["owner"], role="owner"
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _insert(conn, tenant=seed_tenants["tenant_b"], store=None, kind="open", sha="c" * 64)
