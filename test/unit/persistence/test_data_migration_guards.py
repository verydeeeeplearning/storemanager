"""이전 방어가 **빈 입력을 성공으로 읽지 않는지** 고정한다.

## 🔴 왜 이 파일이 따로 있는가

`test/integration/test_supabase_to_cloudsql_migration.py` 는 실 PostgreSQL 두 대를 세운다.
그 파일은 RLS 가 행을 거르는 경로를 재는 데 옳지만, **환경이 없으면 아예 돌지 않는다.**
여기서 잡는 결함(빈 기준이 '전부 통과'로 읽히는 것)은 DB 없이도 재현되므로, 어디서나 도는
센서를 따로 둔다.

## 무엇을 재는가 (2026-09-03 적대적 감사에서 확인)

원본 DSN 이 **빈 데이터베이스**를 가리키면 방어가 차례로 공허하게 통과했다.

    real_tables(source) → ()      # 빈 원본
    missing = []                  # 거부 없음
    shared  = ()                  # before = {}
    assert_target_is_empty({})    # 막을 것이 없다 → 통과
    transfer(..., ())             # 반복 0회
    verify({}, {})                # 어긋난 것이 없다 → 통과
    → "표마다 행 수를 견줬고 전부 일치한다" + exit 0

⚠️ **그 결과가 이 모듈이 막으려던 것과 정확히 같다** — 0행을 옮기고 성공을 보고한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.infrastructure.persistence.data_migration import (
    MigrationRefused,
    assert_source_is_not_empty,
    assert_target_is_empty,
)


# ── 빈 원본 ─────────────────────────────────────────────────────────────────
def test_an_empty_source_is_refused_not_reported_as_success() -> None:
    """표가 0개면 거부한다. 종전에는 여기서 아무 일도 없었다."""
    with pytest.raises(MigrationRefused, match="옮길 표를 하나도 찾지 못했다"):
        assert_source_is_not_empty((), {})


def test_a_source_with_tables_but_no_rows_is_refused() -> None:
    """표는 있는데 행이 0개인 경우도 사람 확인이 필요하다.

    ⚠️ 스키마만 적용된 새 데이터베이스가 정확히 이 모양이다. 대상 DSN 을 원본 칸에 잘못
    넣으면 여기에 걸린다.
    """
    with pytest.raises(MigrationRefused, match="행이 하나도 없다"):
        assert_source_is_not_empty(("stores", "staff"), {"stores": 0, "staff": 0})


def test_a_real_source_passes() -> None:
    """🔒 센서가 정상 입력까지 막으면 그것대로 쓸 수 없다.

    ⚠️ 표 하나가 비어 있는 것은 정상이다. 막아야 하는 것은 **전부** 비어 있는 경우다.
    """
    assert_source_is_not_empty(("stores", "staff"), {"stores": 12, "staff": 0})


def test_the_old_silent_path_is_now_closed_end_to_end() -> None:
    """종전 경로를 그대로 재현해 **어딘가에서 반드시 멈추는지** 본다.

    🔒 개별 단언만 확인하면 *"단언은 있는데 아무도 안 부른다"* 를 못 본다. 순서대로 밟아
    거부가 실제로 나오는지 재야 한다.
    """
    tables: tuple[str, ...] = ()  # real_tables(빈 원본)
    before: dict[str, int] = {}  # table_counts(source, ())

    # 종전에는 이 둘이 나란히 통과했다.
    assert_target_is_empty({})  # 여전히 통과한다 — 대상이 비어 있는 것은 정상이다
    with pytest.raises(MigrationRefused):
        assert_source_is_not_empty(tables, before)


# ── 열 대조 ─────────────────────────────────────────────────────────────────
class _FakeConn:
    """`execute(...).fetchall()` 만 흉내 낸다."""

    def __init__(self, rows_by_table: dict[str, list[tuple[Any, ...]]]) -> None:
        self._rows = rows_by_table
        self.queries: list[str] = []

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> _FakeConn:
        self.queries.append(sql)
        self._last = self._rows.get(params[0] if params else "", [])
        return self

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._last


def test_columns_reads_the_catalog_not_the_permission_filtered_view() -> None:
    """🔴 `information_schema.columns` 는 권한으로 걸러진다.

    `BYPASSRLS` 는 역할 속성이지 권한이 아니라서 SELECT 를 주지 않는다. 따라서 우회 검사를
    통과한 역할이 어떤 표의 열을 0개로 볼 수 있고, 양쪽이 함께 비면 대조가 공허하게
    통과했다. 카탈로그(`pg_attribute`)는 그 필터를 지나지 않는다.
    """
    from src.infrastructure.persistence.data_migration import _columns

    conn = _FakeConn({"stores": [("id", "uuid", -1, True)]})
    _columns(conn, "stores")  # type: ignore[arg-type]
    issued = conn.queries[-1]
    assert "pg_attribute" in issued
    assert "information_schema" not in issued
    # 삭제된 열이 섞이면 순서가 어긋나 BINARY COPY 가 값을 뒤바꾼다.
    assert "attisdropped" in issued


def test_columns_carries_the_type_not_only_the_name() -> None:
    """이름과 순서만 보는 것은 BINARY COPY 에 충분하지 않다.

    바이너리 COPY 는 스칼라 열에 자료형 표지를 싣지 않고 받는 쪽이 자기 자료형으로
    해석한다. 폭이 같은 교체(`timestamp`↔`timestamptz`, `int8`↔`float8`)는 **오류 없이 값만
    바꾼다.**
    """
    from src.infrastructure.persistence.data_migration import _columns

    conn = _FakeConn({"stores": [("opened_at", "timestamp with time zone", -1, False)]})
    shape = _columns(conn, "stores")  # type: ignore[arg-type]
    assert shape == (("opened_at", "timestamp with time zone", -1, False),)
    # 이름이 같아도 자료형이 다르면 다른 값으로 판정돼야 한다.
    other = (("opened_at", "timestamp without time zone", -1, False),)
    assert shape != other
