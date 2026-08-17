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
    """⚠️ 예시 역할이 2026-08-17 에 `owner` → `store_manager` 로 바뀌었다.

    **명제는 그대로다** — "tenant-wide 가 아닌 역할은 범위 밖 매장에서 거부된다". 바뀐 것은
    *어떤 역할이 그 예시인가* 뿐이다. `owner` 가 tenant-wide 로 올라가면서(D-A) 더 이상
    이 명제의 예시가 될 수 없다. 명제를 지운 것이 아니라 예시를 고친 것이다.
    """
    cur = _Cursor(results=[[{"store_id": "s1"}]])
    with pytest.raises(PermissionDenied, match="active membership scope"):
        require_store_in_scope(cur, _Identity(role="store_manager"), "s9")


def test_the_owner_is_tenant_wide_by_default() -> None:
    """🔒 위 테스트가 예시를 바꾼 **이유**를 고정한다.

    이것이 없으면 누가 `owner` 를 tenant-wide 목록에서 빼도 위 테스트만 도로 초록이 되고
    (예시가 다시 맞아떨어지므로) 신규 가입 점주가 자기 매장을 못 보는 상태로 돌아간다.
    """
    cur = _Cursor(results=[[{"store_id": None}], {"?column?": 1}])
    require_store_in_scope(cur, _Identity(role="owner"), "s9")


def test_tenant_wide_role_passes_scope_but_store_must_exist() -> None:
    cur = _Cursor(results=[[{"store_id": None}], None])
    with pytest.raises(PermissionDenied, match="tenant scope"):
        require_store_in_scope(cur, _Identity(role="hq_admin"), "s9")


def test_in_scope_store_passes_and_returns_membership_ids() -> None:
    cur = _Cursor(results=[[{"store_id": "s1"}], {"?column?": 1}])
    assert require_store_in_scope(cur, _Identity(), "s1") == ("s1",)


def test_custom_tenant_wide_roles_extend_scope() -> None:
    """호출부가 기본 집합을 **넓힐 수 있다**.

    ⚠️ 2026-08-17 에 예시를 `owner` → `store_manager` 로 바꿨다. 그 전에는
    `frozenset({"owner","hq_admin"})` 를 넘겼는데, `owner` 가 기본값에 들어오면서
    **인자를 넘기든 말든 결과가 같아져 이 테스트가 아무것도 검증하지 않게 됐다.**
    기본값에 없는 역할을 예시로 써야 "넓히기" 가 실제로 동작하는지 확인된다.
    """
    cur = _Cursor(results=[[{"store_id": None}], {"?column?": 1}])
    require_store_in_scope(
        cur,
        _Identity(role="store_manager"),
        "s9",
        tenant_wide_roles=frozenset({"store_manager"}),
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
