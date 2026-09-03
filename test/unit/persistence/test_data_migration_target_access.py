"""대상 쪽 쓰기 경로가 원본 쪽 검사와 **분리돼** 있는지 고정한다 (감사 2026-09-03 · 치명적 #9).

## 🔴 무엇이 잘못돼 있었나

종전에는 원본과 대상에 `assert_can_bypass_rls` **하나**를 걸었다. Cloud SQL 은 진짜
superuser 를 주지 않고 `BYPASSRLS` 는 superuser 만 부여할 수 있으므로, 대상 역할이 그것을
갖지 못할 수 있다. 운영 문서는 그때의 대안으로 *"소유자가 `NO FORCE` 로 잠시 풀고 되돌린다"*
를 적었는데, `NO FORCE` 는 `rolbypassrls` 를 바꾸지 않으므로 **그 대안을 택해도 같은 단언이
대상을 거부했다.**

⚠️ 그 자리에서 운영자가 할 수 있는 일은 단언을 끄는 것뿐이고, 함수가 하나라 끄면 원본 쪽
검사가 함께 사라진다. 원본 쪽 검사는 조용한 손실을 막는 유일한 장치다. 즉 대상 권한 문제를
풀려는 조치가 원본 손실 방어를 제거하는 모양이었다.

덧붙여 `NO FORCE` 를 표 173개에 걸고 되돌리는 절차에는 도구도, 테스트도, 사후 확인도
없었다. 되돌림이 하나라도 빠지면 그 표의 소유자 역할이 테넌트 경계를 넘는 접근을 영구히
갖고, 그것을 발견하는 센서가 없다.

## 이 파일이 재는 것

DB 없이 두 경로의 **판단과 순서**를 잰다. 실 Postgres 에서 정책이 실제로 행을 거르는지는
`test/integration/test_supabase_to_cloudsql_migration.py` 의 몫이다.

⚠️ 아래 대역은 Postgres 가 아니다. 여기서 재는 것은 *"어떤 SQL 을 어떤 순서로 보냈는가"*
이지 *"그 SQL 이 옳은가"* 가 아니다([[fakes-cannot-say-it-runs]]).
"""

from __future__ import annotations

from typing import Any

import pytest
from src.infrastructure.persistence.data_migration import (
    BYPASS,
    OWNER,
    MigrationRefused,
    assert_target_can_write_everything,
    relaxed_force_rls,
)


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _RlsFakeConn:
    """질의의 앞부분으로 답을 고르고, `ALTER TABLE` 은 상태를 바꾼다. 실행한 SQL 을 남긴다."""

    def __init__(
        self,
        *,
        role: tuple[bool, bool],
        ownership: dict[str, bool],
        forced: set[str],
        can_set_replication_role: bool = True,
    ) -> None:
        self.role = role
        self.ownership = ownership
        self.forced = set(forced)
        self.can_set_replication_role = can_set_replication_role
        self.executed: list[str] = []

    def execute(self, query: str, params: Any = None, /) -> _Result:
        self.executed.append(query)
        if query.startswith("SELECT rolsuper"):
            return _Result([self.role])
        if "has_parameter_privilege" in query:
            return _Result([(self.can_set_replication_role,)])
        if "pg_get_userbyid" in query:
            return _Result([(name, self.ownership.get(name, False)) for name in params[0]])
        if "relforcerowsecurity" in query:
            return _Result([(name,) for name in params[0] if name in self.forced])
        if query.startswith("ALTER TABLE"):
            table = query.split('"')[1]
            if "NO FORCE" in query:
                self.forced.discard(table)
            else:
                self.forced.add(table)
            return _Result([])
        raise AssertionError(f"대역이 모르는 질의: {query}")

    def cursor(self) -> Any:  # pragma: no cover - 이 파일은 COPY 를 쓰지 않는다
        raise NotImplementedError


# ── 경로 선택 ────────────────────────────────────────────────────────────────
def test_a_bypassing_role_takes_the_bypass_path() -> None:
    conn = _RlsFakeConn(role=(False, True), ownership={}, forced=set())
    assert assert_target_can_write_everything(conn, ("stores", "staff")) == BYPASS


def test_an_owner_without_bypass_takes_the_owner_path() -> None:
    """🔴 이것이 종전에 거부되던 경우다 — Cloud SQL 의 표 소유자."""
    conn = _RlsFakeConn(
        role=(False, False), ownership={"stores": True, "staff": True}, forced=set()
    )
    assert assert_target_can_write_everything(conn, ("stores", "staff")) == OWNER


def test_a_role_that_neither_bypasses_nor_owns_is_refused() -> None:
    """⚠️ 표 하나라도 남의 것이면 거부한다. 그 표만 조용히 비게 두는 것이 최악이다."""
    conn = _RlsFakeConn(
        role=(False, False), ownership={"stores": True, "staff": False}, forced=set()
    )
    with pytest.raises(MigrationRefused, match="소유자도 아니다"):
        assert_target_can_write_everything(conn, ("stores", "staff"))


def test_an_owner_who_cannot_disable_fk_triggers_is_refused_before_any_copy() -> None:
    """🔴 `session_replication_role` 을 못 바꾸면 전송 첫 줄에서 죽는다. 미리 거부한다."""
    conn = _RlsFakeConn(
        role=(False, False),
        ownership={"stores": True},
        forced=set(),
        can_set_replication_role=False,
    )
    with pytest.raises(MigrationRefused, match="session_replication_role"):
        assert_target_can_write_everything(conn, ("stores",))


# ── FORCE 풀기와 되돌리기 ────────────────────────────────────────────────────
def test_the_bypass_path_touches_no_table() -> None:
    conn = _RlsFakeConn(role=(False, True), ownership={}, forced={"stores"})
    with relaxed_force_rls(conn, ("stores",), access=BYPASS):
        pass
    assert not any(query.startswith("ALTER TABLE") for query in conn.executed)


def test_the_owner_path_relaxes_then_restores_and_recounts() -> None:
    """🔒 풀고, 되돌리고, **다시 센다.** 셋 다 있어야 한다."""
    conn = _RlsFakeConn(role=(False, False), ownership={}, forced={"stores", "staff"})
    with relaxed_force_rls(conn, ("stores", "staff", "audit"), access=OWNER):
        assert conn.forced == set(), "블록 안에서는 FORCE 가 풀려 있어야 한다"
    assert conn.forced == {"stores", "staff"}, "블록을 나가면 원래대로 돌아와야 한다"

    alters = [query for query in conn.executed if query.startswith("ALTER TABLE")]
    assert alters == [
        'ALTER TABLE "staff" NO FORCE ROW LEVEL SECURITY',
        'ALTER TABLE "stores" NO FORCE ROW LEVEL SECURITY',
        'ALTER TABLE "staff" FORCE ROW LEVEL SECURITY',
        'ALTER TABLE "stores" FORCE ROW LEVEL SECURITY',
    ]
    # 되돌린 뒤 한 번 더 센다 — 마지막 relforcerowsecurity 질의가 복원 ALTER 뒤에 있어야 한다.
    last_count = max(i for i, q in enumerate(conn.executed) if "relforcerowsecurity" in q)
    last_alter = max(i for i, q in enumerate(conn.executed) if q.startswith("ALTER TABLE"))
    assert last_count > last_alter, "복원 뒤에 다시 세지 않았다"


def test_the_owner_path_restores_even_when_the_body_fails() -> None:
    """🔴 전송이 죽어도 FORCE 는 되돌린다. 원인 예외는 그대로 전파된다."""
    conn = _RlsFakeConn(role=(False, False), ownership={}, forced={"stores"})
    with pytest.raises(RuntimeError, match="전송 실패"):
        with relaxed_force_rls(conn, ("stores",), access=OWNER):
            raise RuntimeError("전송 실패")
    assert conn.forced == {"stores"}


def test_an_incomplete_restore_is_refused_not_ignored() -> None:
    """🔴 되돌림이 빠지면 커밋하지 못하게 **던진다.** 조용히 넘어가면 그 표는 영구히 열린다."""
    conn = _RlsFakeConn(role=(False, False), ownership={}, forced={"stores", "staff"})
    original_execute = conn.execute

    def dropping_execute(query: str, params: Any = None, /) -> _Result:
        result = original_execute(query, params)
        # 복원 ALTER 가 성공했다고 보고하면서 실제로는 한 표를 되돌리지 않은 것처럼 만든다.
        if query == 'ALTER TABLE "staff" FORCE ROW LEVEL SECURITY':
            conn.forced.discard("staff")
        return result

    conn.execute = dropping_execute  # type: ignore[method-assign]
    with pytest.raises(MigrationRefused, match="복원이 불완전하다"):
        with relaxed_force_rls(conn, ("stores", "staff"), access=OWNER):
            pass


def test_an_unknown_access_value_is_rejected() -> None:
    """🔒 경로 값은 둘뿐이다. 오타가 `bypass` 도 `owner` 도 아니면 조용히 아무것도 안 푸는 것이
    최악이므로(소유자가 정책에 걸려 0행을 쓴다), 즉시 던진다."""
    conn = _RlsFakeConn(role=(False, False), ownership={}, forced=set())
    with pytest.raises(ValueError, match="알 수 없는 접근 경로"):
        with relaxed_force_rls(conn, ("stores",), access="admin"):
            pass
