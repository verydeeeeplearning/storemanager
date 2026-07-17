"""인가 프리미티브 단일 정본 계약 — 진단 #16.

12개 api 모듈에 복붙되던 멤버십/스코프 판정의 코어 의미를 고정한다:
멤버십 0 → 거부, 비-tenant-wide의 범위 밖 store → 거부, store 미실재 → 거부,
tenant-wide role은 매장 멤버십 없이 통과, lock 모드는 SQL에 그대로 반영.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    require_store_in_scope,
)


@dataclass(frozen=True)
class _Identity:
    tenant_id: str = "t1"
    actor_id: str = "u1"
    role: str = "owner"


@dataclass
class _Cursor:
    """스크립트된 결과를 순서대로 돌려주는 커서 페이크 — 실행 SQL을 기록한다."""

    results: list[Any]
    executed: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)
    _last: Any = None

    def execute(self, sql: str, params: tuple[Any, ...]) -> None:
        self.executed.append((sql, params))
        self._last = self.results.pop(0)

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._last)

    def fetchone(self) -> Any:
        return self._last


def test_no_membership_is_denied() -> None:
    cur = _Cursor(results=[[]])
    with pytest.raises(PermissionDenied, match="active tenant membership"):
        active_membership_store_ids(cur, _Identity())


def test_store_ids_are_deduped_sorted_and_null_rows_count_as_membership() -> None:
    cur = _Cursor(results=[[{"store_id": "s2"}, {"store_id": "s1"}, {"store_id": None}]])
    assert active_membership_store_ids(cur, _Identity()) == ("s1", "s2")
    sql, params = cur.executed[0]
    assert "status='active'" in sql and "FOR SHARE" in sql
    assert params == ("t1", "u1", "owner")


def test_out_of_scope_store_is_denied_for_non_tenant_wide_role() -> None:
    cur = _Cursor(results=[[{"store_id": "s1"}]])
    with pytest.raises(PermissionDenied, match="active membership scope"):
        require_store_in_scope(cur, _Identity(role="owner"), "s9")


def test_tenant_wide_role_passes_scope_but_store_must_exist() -> None:
    cur = _Cursor(results=[[{"store_id": None}], None])
    with pytest.raises(PermissionDenied, match="tenant scope"):
        require_store_in_scope(cur, _Identity(role="hq_admin"), "s9")


def test_in_scope_store_passes_and_returns_membership_ids() -> None:
    cur = _Cursor(results=[[{"store_id": "s1"}], {"?column?": 1}])
    assert require_store_in_scope(cur, _Identity(), "s1") == ("s1",)


def test_custom_tenant_wide_roles_extend_scope() -> None:
    """operation_sessions 의미 보존 — owner도 tenant-wide인 표면."""
    cur = _Cursor(results=[[{"store_id": None}], {"?column?": 1}])
    require_store_in_scope(
        cur, _Identity(role="owner"), "s9", tenant_wide_roles=frozenset({"owner", "hq_admin"})
    )


@pytest.mark.parametrize(
    ("store_lock", "fragment"),
    [("share", "FOR SHARE"), ("update", "FOR UPDATE")],
)
def test_store_lock_mode_is_reflected_in_sql(store_lock: str, fragment: str) -> None:
    cur = _Cursor(results=[[{"store_id": "s1"}], {"?column?": 1}])
    require_store_in_scope(cur, _Identity(), "s1", store_lock=store_lock)
    store_sql = cur.executed[1][0]
    assert store_sql.endswith(fragment)


def test_store_lock_none_omits_lock_clause() -> None:
    """incidents 의미 보존 — stores 실재 확인에 잠금 없음."""
    cur = _Cursor(results=[[{"store_id": "s1"}], {"?column?": 1}])
    require_store_in_scope(cur, _Identity(), "s1", store_lock=None)
    store_sql = cur.executed[1][0]
    assert "FOR SHARE" not in store_sql and "FOR UPDATE" not in store_sql
