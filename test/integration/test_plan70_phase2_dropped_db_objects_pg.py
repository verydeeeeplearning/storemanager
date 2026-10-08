"""PLAN_70 Phase 2: migration 0177 이 지운 DB 객체는 없고, 남기기로 한 객체는 있다.

## 무엇을 지키는가

`0177_plan70_drop_unused_db_objects.sql` 은 읽고 쓰는 코드가 모두 사라진 표 6개와
sandbox v1 래퍼 함수 5개를 지운다. 이 파일은 세 가지를 확인한다.

1. 지운 표와 함수가 마이그레이션을 끝까지 적용한 스키마에 실제로 없다.
2. 남기기로 한 표와 함수가 그대로 있다. 이 확인이 없으면 위 1번은 '카탈로그 질의가
   빗나가서 무엇이든 없다고 답하는' 경우와 구별되지 않는다.
3. 행이 남은 표를 지우려는 시도를 migration 의 행 수 가드가 멈춘다. 가드는
   `row_security = off` 를 쓰므로, RLS 를 우회하지 못하는 역할이 실행하면 0 으로 통과하지
   않고 오류로 멈춘다.

## 남기기로 한 것 (PLAN_70 Phase 2 사용자 결정)

`rendered_results` 도 이때는 남겼으나 사진 판정 사슬을 지우기로 한 Phase 3 D-23 결정으로
migration 0178 이 지웠다(`test_plan70_phase3_drop_rendered_results_pg.py`).

inner model replay 일체(P2-Q8), `app.heartbeat_sandbox_execution_v2`(P2-Q8 은 v1 만 지운다),
`pos_connections`, `review_connections`, `telemetry`, `labor_calcs`.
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
    / "src/infrastructure/persistence/migrations/0177_plan70_drop_unused_db_objects.sql"
)

#: 외래 키 순서(`messages` 가 `sessions` 의 자식)를 지켜 적는다.
_DROPPED_TABLES = (
    "messages",
    "sessions",
    "break_glass_grants",
    "tax_review_packages",
    "sales_snapshots",
    "payment_obligations",
)

_DROPPED_SANDBOX_V1_FUNCTIONS = (
    "admit_sandbox_execution",
    "heartbeat_sandbox_execution",
    "record_sandbox_teardown",
    "finalize_sandbox_execution",
    "recover_sandbox_execution",
)

#: 이름이 비슷하거나(`inquiry_messages`, `operation_sessions`) 같은 묶음에 있던
#: (`inner_model_results`) 표가 함께 사라지지 않았음을 확인한다.
_KEPT_TABLES = (
    "inner_model_results",
    "pos_connections",
    "review_connections",
    "telemetry",
    "labor_calcs",
    "autonomy_state",
    "delegation_policy_revocations",
    "agent_soft_memories",
    "agent_soft_memory_events",
    "soft_memory_retention_health",
    "sandbox_executions",
    "sandbox_execution_attempts",
    "pos_webhook_events",
    "review_webhook_events",
    "sales",
    "operation_sessions",
    "inquiry_messages",
)

_KEPT_APP_FUNCTIONS = (
    "admit_sandbox_execution_v2",
    "heartbeat_sandbox_execution_v2",
    "mark_sandbox_execute_submitted_v2",
    "record_sandbox_teardown_v2",
    "finalize_sandbox_execution_v2",
    "recover_sandbox_execution_v2",
    "claim_inner_model_result",
    "complete_inner_model_result",
)


class _Undo(Exception):
    """시험이 만든 임시 표를 트랜잭션째 되돌리기 위한 신호."""


@pytest.mark.parametrize("table", _DROPPED_TABLES)
def test_dropped_table_is_gone(pg_admin: Any, table: str) -> None:
    row = pg_admin.execute(
        "SELECT to_regclass(%s) IS NULL AS gone", (f"public.{table}",)
    ).fetchone()
    assert row["gone"], f"public.{table} 이 마이그레이션 뒤에도 남아 있다"


@pytest.mark.parametrize("table", _KEPT_TABLES)
def test_kept_table_is_still_there(pg_admin: Any, table: str) -> None:
    row = pg_admin.execute(
        "SELECT to_regclass(%s) IS NOT NULL AS present", (f"public.{table}",)
    ).fetchone()
    assert row["present"], f"남기기로 한 public.{table} 이 사라졌다"


def test_sandbox_v1_wrappers_are_gone_under_every_signature(pg_admin: Any) -> None:
    """시그니처가 아니라 이름으로 찾는다. 인자 형식이 다른 과적재가 남아도 잡힌다."""
    rows = pg_admin.execute(
        "SELECT p.oid::regprocedure::text AS signature FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'app' AND p.proname = ANY(%s)",
        (list(_DROPPED_SANDBOX_V1_FUNCTIONS),),
    ).fetchall()
    assert rows == [], f"sandbox v1 함수가 남아 있다: {[row['signature'] for row in rows]}"


def test_sandbox_v2_and_inner_model_functions_are_kept_and_executable_by_app(
    pg_admin: Any,
) -> None:
    rows = pg_admin.execute(
        "SELECT p.proname, has_function_privilege('app', p.oid, 'EXECUTE') AS app_can_execute "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'app' AND p.proname = ANY(%s)",
        (list(_KEPT_APP_FUNCTIONS),),
    ).fetchall()
    assert {row["proname"] for row in rows} == set(_KEPT_APP_FUNCTIONS)
    assert all(row["app_can_execute"] for row in rows)


def test_inner_model_replay_trigger_and_function_are_kept(pg_admin: Any) -> None:
    row = pg_admin.execute(
        "SELECT "
        "to_regprocedure('public.enforce_inner_model_result_immutability()') IS NOT NULL AS fn, "
        "EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'inner_model_result_first_completion' "
        "AND NOT tgisinternal) AS trg"
    ).fetchone()
    assert row["fn"] and row["trg"]


def _guard_block() -> str:
    text = _MIGRATION.read_text(encoding="utf-8")
    assert text.count("DO $$") == 1, "행 수 가드 DO 블록은 migration 안에 하나여야 한다"
    match = re.search(r"^DO \$\$\n.*?^\$\$;$", text, re.DOTALL | re.MULTILINE)
    assert match is not None, "행 수 가드 DO 블록을 찾지 못했다"
    return match.group(0)


def _create_guarded_tables(conn: Any, *, forced_rls: bool) -> None:
    for table in _DROPPED_TABLES:
        conn.execute(f"CREATE TABLE public.{table} (id int)")
        if forced_rls:
            conn.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
            conn.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
            conn.execute(f"CREATE POLICY hide_all ON public.{table} USING (false)")
            conn.execute(f"GRANT SELECT ON public.{table} TO app")


def test_row_guard_passes_when_every_dropped_table_is_empty(pg_admin: Any) -> None:
    guard = _guard_block()
    with pytest.raises(_Undo):
        with pg_admin.transaction():
            _create_guarded_tables(pg_admin, forced_rls=False)
            pg_admin.execute(guard)
            raise _Undo


@pytest.mark.parametrize("table", _DROPPED_TABLES)
def test_row_guard_refuses_to_drop_a_table_that_still_has_rows(pg_admin: Any, table: str) -> None:
    guard = _guard_block()
    with pytest.raises(_Undo):
        with pg_admin.transaction():
            _create_guarded_tables(pg_admin, forced_rls=False)
            pg_admin.execute(f"INSERT INTO public.{table} (id) VALUES (1)")
            with pytest.raises(ObjectNotInPrerequisiteState, match=f"public.{table}"):
                pg_admin.execute(guard)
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
            _create_guarded_tables(pg_admin, forced_rls=True)
            pg_admin.execute("INSERT INTO public.sessions (id) VALUES (1)")
            pg_admin.execute("SET LOCAL ROLE app")
            # 대조: 가드 없이 세면 행이 있어도 0 으로 보인다.
            hidden = pg_admin.execute("SELECT count(*) AS n FROM public.sessions").fetchone()
            assert hidden["n"] == 0
            with pytest.raises(InsufficientPrivilege, match="row-level security"):
                pg_admin.execute(guard)
            raise _Undo
