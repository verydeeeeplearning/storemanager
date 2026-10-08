"""PLAN_70 Phase 3 D-23: migration 0178 이 `rendered_results` 표를 지우고, 행 수 가드가 지킨다.

## 무엇을 지키는가

`0178_plan70_drop_rendered_results.sql` 은 점검 사진 AI 판독 사슬(`evaluate_manual_check` →
`PostgresRenderedResultStore`)의 저장 쪽 표를 지운다. 사슬을 지우기로 한 사용자 결정(2026-10-08)이
근거다. 이 파일은 세 가지를 확인한다.

1. 마이그레이션을 끝까지 적용한 스키마에 `public.rendered_results` 가 없다.
2. 같은 점검 영역의 살아 있는 표(`manual_checks`, `manual_check_judgments`)는 남아 있다. 이 확인이
   없으면 위 1번은 '카탈로그 질의가 빗나가서 무엇이든 없다고 답하는' 경우와 구별되지 않는다.
3. 행이 남은 표를 지우려는 시도를 migration 의 행 수 가드가 멈춘다. 가드는 `row_security = off` 를
   쓰므로, RLS 를 우회하지 못하는 역할이 실행하면 0 으로 통과하지 않고 오류로 멈춘다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from psycopg.errors import InsufficientPrivilege, ObjectNotInPrerequisiteState

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0178_plan70_drop_rendered_results.sql"
)

_DROPPED_TABLE = "rendered_results"

_KEPT_TABLES = ("manual_checks", "manual_check_judgments")


class _Undo(Exception):
    """시험이 만든 임시 표를 트랜잭션째 되돌리기 위한 신호."""


def test_rendered_results_is_gone(pg_admin: Any) -> None:
    row = pg_admin.execute(
        "SELECT to_regclass(%s) IS NULL AS gone", (f"public.{_DROPPED_TABLE}",)
    ).fetchone()
    assert row["gone"], f"public.{_DROPPED_TABLE} 이 마이그레이션 뒤에도 남아 있다"


@pytest.mark.parametrize("table", _KEPT_TABLES)
def test_neighbouring_live_tables_are_still_there(pg_admin: Any, table: str) -> None:
    row = pg_admin.execute(
        "SELECT to_regclass(%s) IS NOT NULL AS present", (f"public.{table}",)
    ).fetchone()
    assert row["present"], f"남기기로 한 public.{table} 이 사라졌다"


def _guard_block() -> str:
    text = _MIGRATION.read_text(encoding="utf-8")
    assert text.count("DO $$") == 1, "행 수 가드 DO 블록은 migration 안에 하나여야 한다"
    match = re.search(r"^DO \$\$\n.*?^\$\$;$", text, re.DOTALL | re.MULTILINE)
    assert match is not None, "행 수 가드 DO 블록을 찾지 못했다"
    return match.group(0)


def _create_guarded_table(conn: Any, *, forced_rls: bool) -> None:
    conn.execute(f"CREATE TABLE public.{_DROPPED_TABLE} (id int)")
    if forced_rls:
        conn.execute(f"ALTER TABLE public.{_DROPPED_TABLE} ENABLE ROW LEVEL SECURITY")
        conn.execute(f"ALTER TABLE public.{_DROPPED_TABLE} FORCE ROW LEVEL SECURITY")
        conn.execute(f"CREATE POLICY hide_all ON public.{_DROPPED_TABLE} USING (false)")
        conn.execute(f"GRANT SELECT ON public.{_DROPPED_TABLE} TO app")


def test_migration_drops_the_table_without_cascade_or_if_exists() -> None:
    """예상 밖 의존 객체나 틀린 이름은 조용히 사라지지 않고 migration 을 멈춰야 한다."""
    text = _MIGRATION.read_text(encoding="utf-8")
    statements = [line for line in text.splitlines() if line.startswith("DROP ")]
    assert statements == [f"DROP TABLE public.{_DROPPED_TABLE};"]


def test_row_guard_passes_when_the_table_is_empty(pg_admin: Any) -> None:
    guard = _guard_block()
    with pytest.raises(_Undo):
        with pg_admin.transaction():
            _create_guarded_table(pg_admin, forced_rls=False)
            pg_admin.execute(guard)
            raise _Undo


def test_row_guard_refuses_to_drop_the_table_while_it_still_has_rows(pg_admin: Any) -> None:
    guard = _guard_block()
    with pytest.raises(_Undo):
        with pg_admin.transaction():
            _create_guarded_table(pg_admin, forced_rls=False)
            pg_admin.execute(f"INSERT INTO public.{_DROPPED_TABLE} (id) VALUES (1)")
            with pytest.raises(
                ObjectNotInPrerequisiteState, match=f"public.{_DROPPED_TABLE}"
            ) as raised:
                pg_admin.execute(guard)
            assert raised.value.sqlstate == "55000"
            raise _Undo


def test_row_guard_does_not_pass_as_zero_for_a_role_that_rls_hides_rows_from(
    pg_admin: Any,
) -> None:
    """FORCE RLS 표를 BYPASSRLS 없는 역할이 세면 오류 없이 0 이 나온다.

    가드는 그 0 을 믿지 않고 오류로 멈춰야 한다.
    """
    guard = _guard_block()
    with pytest.raises(_Undo):
        with pg_admin.transaction():
            _create_guarded_table(pg_admin, forced_rls=True)
            pg_admin.execute(f"INSERT INTO public.{_DROPPED_TABLE} (id) VALUES (1)")
            pg_admin.execute("SET LOCAL ROLE app")
            # 대조: 가드 없이 세면 행이 있어도 0 으로 보인다.
            hidden = pg_admin.execute(
                f"SELECT count(*) AS n FROM public.{_DROPPED_TABLE}"
            ).fetchone()
            assert hidden["n"] == 0
            with pytest.raises(InsufficientPrivilege, match="row-level security"):
                pg_admin.execute(guard)
            raise _Undo
