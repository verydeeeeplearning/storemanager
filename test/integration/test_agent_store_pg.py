"""도너 에이전트 저장소 ↔ 실 PostgreSQL·RLS (PLAN_45 Phase 5).

**왜 필요했나.** `build_container()`가 인자 없이 불려 `InMemoryStore()`로 떨어져 있었다
(실측 2026-08-15, `composition.py:1897` · `container.py:118`). 도너 `retrieve_*` 5종이
매 tick 빈 저장소를 읽고 `emit_signal` 원장이 증발한다 — MON-03 지시의 "이미 처분한
건인지 확인해 중복 알림을 내지 마십시오"가 성립할 수 없는 상태였다.

여기서 고정하는 두 성질:
1. **durability** — tick이 바뀌어도(= store 인스턴스가 새로 만들어져도) 남는다
2. **테넌트 격리** — namespace 문자열이 같아도 다른 테넌트의 것은 보이지 않는다.
   특히 도너 `('shared',)` namespace는 *매장* 무관 공용이지 *테넌트* 무관이 아니다
"""

from __future__ import annotations

import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration]


def _store(conn_factory, tenant_id: str):
    from src.infrastructure.agents.store_seam import PostgresTenantStore

    return PostgresTenantStore(conn_factory, scope=GucTenantScope(tenant_id))


def test_written_values_survive_a_new_store_instance(seed_tenants, app_conn_factory):
    """🚨 tick이 바뀌어도 남는다 — InMemoryStore였다면 여기서 죽는다."""
    ns = ("store", "s-1")
    _store(app_conn_factory, seed_tenants["tenant_a"]).put(ns, "obs-1", {"text": "공고 A"})

    # 다음 tick = 새 인스턴스. 상태를 물려받지 않는다.
    item = _store(app_conn_factory, seed_tenants["tenant_a"]).get(ns, "obs-1")

    assert item is not None
    assert item.value == {"text": "공고 A"}


@pytest.mark.security
def test_a_tenant_cannot_read_another_tenants_namespace(seed_tenants, app_conn_factory):
    """🔒 같은 namespace·key라도 테넌트를 넘지 못한다."""
    ns = ("store", "s-1")
    _store(app_conn_factory, seed_tenants["tenant_a"]).put(ns, "obs-1", {"text": "A의 것"})

    other = _store(app_conn_factory, seed_tenants["tenant_b"]).get(ns, "obs-1")

    assert other is None


@pytest.mark.security
def test_the_shared_namespace_is_still_tenant_scoped(seed_tenants, app_conn_factory):
    """🔒 도너 `('shared',)`는 **매장** 무관일 뿐 테넌트 무관이 아니다.

    도너는 이 namespace를 lazy 수집 비용을 흡수하는 공용 공간으로 쓴다(`namespaces.py`).
    매장 스코프가 없다는 이유로 테넌트까지 열리면 한 테넌트의 수집 결과가 다른 테넌트에
    새어나간다. 앱 코드가 아니라 RLS가 막는지 본다.
    """
    shared = ("shared",)
    _store(app_conn_factory, seed_tenants["tenant_a"]).put(shared, "notice-1", {"body": "A 수집"})

    assert _store(app_conn_factory, seed_tenants["tenant_b"]).get(shared, "notice-1") is None
    found = _store(app_conn_factory, seed_tenants["tenant_b"]).search(shared)
    assert [item.key for item in found] == []


@pytest.mark.security
def test_search_by_prefix_never_crosses_tenants(seed_tenants, app_conn_factory):
    """🔒 prefix 검색도 테넌트를 넘지 않는다 — 도너 repo는 전부 search로 읽는다."""
    a = _store(app_conn_factory, seed_tenants["tenant_a"])
    b = _store(app_conn_factory, seed_tenants["tenant_b"])
    a.put(("ledger", "s-1"), "d-1", {"disposition": "notified"})
    b.put(("ledger", "s-1"), "d-2", {"disposition": "skipped"})

    assert sorted(i.key for i in a.search(("ledger",))) == ["d-1"]
    assert sorted(i.key for i in b.search(("ledger",))) == ["d-2"]


def test_put_overwrites_and_delete_removes(seed_tenants, app_conn_factory):
    """같은 key 재기록은 덮어쓴다(도너 원장이 상태를 갱신하며 쓴다)."""
    store = _store(app_conn_factory, seed_tenants["tenant_a"])
    ns = ("store", "s-1")

    store.put(ns, "k", {"v": 1})
    store.put(ns, "k", {"v": 2})
    assert store.get(ns, "k").value == {"v": 2}
    assert len(store.search(ns)) == 1

    store.delete(ns, "k")
    assert store.get(ns, "k") is None


def test_search_prefix_matches_deeper_namespaces(seed_tenants, app_conn_factory):
    """prefix 검색은 더 깊은 namespace를 포함한다 — LangGraph 계약."""
    store = _store(app_conn_factory, seed_tenants["tenant_a"])
    store.put(("store", "s-1"), "k1", {"v": 1})
    store.put(("store", "s-1", "deep"), "k2", {"v": 2})
    store.put(("store", "s-2"), "k3", {"v": 3})

    assert sorted(i.key for i in store.search(("store", "s-1"))) == ["k1", "k2"]
    assert sorted(i.key for i in store.search(("store",))) == ["k1", "k2", "k3"]


def test_list_namespaces_stays_within_the_tenant(seed_tenants, app_conn_factory):
    """🔒 namespace 목록 자체도 테넌트 밖을 드러내지 않는다."""
    a = _store(app_conn_factory, seed_tenants["tenant_a"])
    b = _store(app_conn_factory, seed_tenants["tenant_b"])
    a.put(("store", "only-a"), "k", {"v": 1})
    b.put(("store", "only-b"), "k", {"v": 1})

    assert ("store", "only-b") not in a.list_namespaces()
    assert ("store", "only-a") in a.list_namespaces()


def test_tenant_ids_are_distinct_fixtures() -> None:
    """위 격리 테스트들이 같은 테넌트를 두 번 쓰고 있지 않음을 못박는다."""
    assert DB_TENANT_A != DB_TENANT_B


@pytest.mark.security
def test_agent_store_isolation_is_enforced_by_rls_not_by_the_adapter(pg_admin):
    """🔒 격리의 주체가 RLS임을 **직접** 못박는다.

    위 격리 테스트들은 어댑터가 `WHERE tenant_id=…`를 걸어도, RLS가 걸어도 똑같이
    통과한다(실측: WHERE에서 tenant_id를 빼는 뮤테이션이 통과했다 — RLS가 막고 있어서다).
    그래서 정책이 꺼지는 회귀는 저 테스트들이 잡지 못한다. 여기서 정책 자체를 본다.

    `FORCE`가 중요하다 — 없으면 테이블 소유자 역할이 정책을 우회한다.
    """
    row = pg_admin.execute(
        "SELECT c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname='public' AND c.relname='agent_store'",
    ).fetchone()
    assert (row["relrowsecurity"], row["relforcerowsecurity"]) == (True, True)

    policies = pg_admin.execute(
        "SELECT policyname, permissive, cmd, roles FROM pg_policies "
        "WHERE schemaname='public' AND tablename='agent_store' ORDER BY policyname",
    ).fetchall()
    assert [(p["policyname"], p["permissive"], p["cmd"], p["roles"]) for p in policies] == [
        ("tenant_isolation", "PERMISSIVE", "ALL", ["app"]),
        ("verified_purge_read_fence", "RESTRICTIVE", "SELECT", ["app"]),
    ]
