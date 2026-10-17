"""PLAN70 8.1~8.3: 옛 단계 표 17개와 이를 읽는 트리거, 함수가 DB에서 사라졌다 (0275~0279).

## 왜 표 이름만 보는 시험으로는 부족한가

표를 지워도 plpgsql 트리거 본문은 실행할 때 해석된다. 남기는 표에 그 표를 읽는 트리거가 남아 있으면
DROP은 성공하고, native 쓰기 경로(자율 초안 INSERT, 접수 INSERT, 기각 INSERT, Case 담당 변경)가
처음 발화하는 순간 `relation does not exist`로 실패한다. 이 파일은 네 가지를 실제 DB에서 확인한다.

1. 17개 표가 없다 (8.3).
2. 남기는 표에 옛 트리거가 없고, 어떤 함수 본문도 지운 표나 지운 함수를 가리키지 않는다.
3. 지운 뒤에도 Case 갱신(근무, 마진, 지원사업)과 담당 변경이 성공한다 (8.1). 같은 시험을 트리거와
   함수를 지우지 않고 표만 지운 DB에 실행하면 실패한다(통제 시험). 통제가 실패하지 못하면 이
   시험은 아무것도 보지 못한다.
4. run 큐 claim SQL이 지운 표를 가리키지 않고 실제로 실행된다 (8.2).

옛 행이 남은 DB에서는 migration이 아무것도 지우기 전에 거부한다. 지운 표는 복구할 수 없으므로 행을
조용히 버리지 않는다(0177, 0178과 같은 규칙).

native 자율 초안, 접수, 기각 INSERT와 중지, 인계가 active 약속을 닫는 동작은 원래 시험이 맡는다.
`test_autonomous_manager_intents_pg.py`, `test_manager_next_check_owner_pg.py`,
`test_manager_native_responsibility_controls_pg.py`가 같은 DB에서 통과해야 한다.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from src.domain.entities.manager_case import CaseChange
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _ADMIN_DSN, _APP_DSN, _MIGRATIONS, DB_TENANT_A
from test.manager_case_support import make_case_change
from test.support.removed_stage_objects import (
    KEPT_SHARED_FUNCTIONS,
    REMOVED_FUNCTIONS,
    REMOVED_TABLES,
    REMOVED_TRIGGERS_ON_KEPT_TABLES,
)

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_FIRST = "0275"
_STEPS = ("0275", "0276", "0277", "0278", "0279")


def _word(names: tuple[str, ...]) -> str:
    return r"\m(" + "|".join(names) + r")\M"


def _new_migrations() -> list[Path]:
    return [path for path in sorted(_MIGRATIONS.glob("*.sql")) if path.name[:4] in _STEPS]


# --- 카탈로그 확인 (공유 DB, 모든 migration 적용 뒤) -----------------------------------------


def test_the_stage_drop_is_five_ordered_migrations_with_no_cascade() -> None:
    files = _new_migrations()
    assert [path.name[:4] for path in files] == list(_STEPS)
    code = {
        path.name[:4]: "\n".join(
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("--")
        )
        for path in files
    }
    assert "DROP TRIGGER" in code["0275"] and "DROP TABLE" not in code["0275"]
    assert "CREATE OR REPLACE FUNCTION" in code["0276"] and "DROP " not in code["0276"]
    assert "DROP FUNCTION" in code["0277"] and "DROP TABLE" not in code["0277"]
    assert "DROP CONSTRAINT" in code["0278"] and "DROP TABLE" not in code["0278"]
    assert "DROP TABLE" in code["0279"]
    for name, body in code.items():
        assert not re.search(r"\bCASCADE\b", body, re.IGNORECASE), name


def test_the_seventeen_stage_tables_are_gone(pg_admin) -> None:
    assert len(REMOVED_TABLES) == 17
    remaining = [
        row["tablename"]
        for row in pg_admin.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
            (list(REMOVED_TABLES),),
        ).fetchall()
    ]
    assert remaining == []


def test_no_trigger_on_a_kept_table_still_belongs_to_the_removed_stages(pg_admin) -> None:
    present = {
        (row["relname"], row["tgname"])
        for row in pg_admin.execute(
            "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "WHERE NOT t.tgisinternal"
        ).fetchall()
    }
    assert not present & set(REMOVED_TRIGGERS_ON_KEPT_TABLES)
    # 양성 대조: 같은 질의가 남아 있어야 하는 트리거(D-05, 약속 binding, Case 갱신 제한)는 본다.
    for kept in (
        ("manager_cases", "manager_case_cancels_monitoring_wakeup"),
        ("manager_cases", "restrict_manager_case_update"),
        ("agent_wakeup_commitments", "wakeup_commitment_binding"),
    ):
        assert kept in present, kept


def test_every_removed_function_is_gone_and_none_was_overloaded(pg_admin) -> None:
    assert len(REMOVED_FUNCTIONS) == 31
    remaining = pg_admin.execute(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.proname = ANY(%s)",
        (list(REMOVED_FUNCTIONS),),
    ).fetchall()
    assert remaining == []
    kept = {
        row["proname"]
        for row in pg_admin.execute(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname IN ('app','public') AND p.proname = ANY(%s)",
            (list(KEPT_SHARED_FUNCTIONS),),
        ).fetchall()
    }
    assert kept == set(KEPT_SHARED_FUNCTIONS)


def test_no_function_body_names_a_removed_table_or_function(pg_admin) -> None:
    """4.6절 질의 1: 이 질의가 0행이어야 '숨은 plpgsql 참조가 없다'는 증거가 된다."""
    names = tuple(REMOVED_TABLES) + tuple(REMOVED_FUNCTIONS)
    rows = pg_admin.execute(
        "SELECT p.oid::regprocedure::text AS signature FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.prosrc ~ %s ORDER BY 1",
        (_word(names),),
    ).fetchall()
    assert [row["signature"] for row in rows] == []
    # 양성 대조: 같은 정규식이 살아 있는 표 이름은 잡는다.
    live = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.prosrc ~ %s",
        (_word(("agent_wakeup_commitments",)),),
    ).fetchone()["n"]
    assert live > 0


def test_no_view_depends_on_a_removed_table(pg_admin) -> None:
    # 판단 원장 표(`round_decision_fk`가 걸려 있던 표)는 0291이, 업무 근거 표는 0292가 지웠다.
    # 두 표의 부재는 `test_decision_ledger_tables_dropped_pg.py`,
    # `test_work_evidence_table_dropped_pg.py`가 확인한다.
    views = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_views WHERE schemaname='public' AND definition ~ %s",
        (_word(tuple(REMOVED_TABLES)),),
    ).fetchone()["n"]
    assert views == 0


def test_a_legacy_responsibility_promise_is_refused_without_reading_removed_rounds(
    pg_admin,
) -> None:
    """옛 반복 책임 약속 분기는 지운 회차 표를 읽었다. 이제 분기를 없애고 native 부모를 요구한다."""
    with pytest.raises(psycopg.Error) as refused, pg_admin.transaction():
        pg_admin.execute(
            "INSERT INTO agent_wakeup_commitments(status,version,purpose,subject_kind) "
            "VALUES ('active',1,'responsibility_round','responsibility')"
        )
    assert refused.value.sqlstate == "42501"
    assert "requires its active native parent" in str(refused.value)


# --- run 큐 (8.2) -------------------------------------------------------------------------


def test_run_queue_claim_sql_names_no_removed_table_and_runs(app_conn_factory) -> None:
    source = (_ROOT / "src/infrastructure/kernel/run_queue.py").read_text(encoding="utf-8")
    strings = [
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    pattern = re.compile(r"\b(" + "|".join(REMOVED_TABLES) + r")\b")
    assert [text for text in strings if pattern.search(text)] == []
    # 양성 대조: 탐지기는 claim SQL이 실제로 읽는 표를 본다.
    assert any("schedule_approval_runtime_links" in text for text in strings)
    claimed = PostgresRunQueue(app_conn_factory).claim_due(
        "p8d-worker", GucTenantScope(DB_TENANT_A), limit=1
    )
    assert claimed == ()


# --- Case 갱신과 담당 변경 (8.1) -----------------------------------------------------------

_FEATURES = (("F03", "peo01"), ("F05", "mon02"), ("F06", "mon03"))


def _open_case(admin_dsn: str, app_dsn: str, feature: str, capability: str) -> tuple[str, str]:
    """관리자 연결로 매장을 만들고 app 역할로 Case를 연다. (tenant_id, case_id)를 돌려준다."""
    tenant, store = str(uuid4()), str(uuid4())
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'p8d')", (tenant,))
        admin.execute("INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'p8d')", (store, tenant))
    opened = make_case_change(tenant, store, source_fingerprint=uuid4().hex * 2)
    case = replace(
        opened.case,
        feature_id=feature,
        primary_capability_id=capability,
        run_refs=(),
        approval_refs=(),
        outbox_refs=(),
    )
    created = PostgresManagerCaseRepository(lambda: psycopg.connect(app_dsn)).create(
        CaseChange(case=case, event=opened.event), GucTenantScope(tenant), store_id=store
    )
    return tenant, created.case_id


def _change_owner(admin_dsn: str, tenant: str, case_id: str) -> tuple[str, str, int]:
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        row = admin.execute(
            "UPDATE manager_cases SET lifecycle='assessing', owner_kind='store_manager', "
            "owner_ref='store_manager:p8d', version=version+1, updated_at=clock_timestamp() "
            "WHERE tenant_id=%s AND case_id=%s RETURNING lifecycle, owner_kind, version",
            (tenant, case_id),
        ).fetchone()
    assert row is not None
    return row[0], row[1], row[2]


@pytest.mark.parametrize(("feature", "capability"), _FEATURES)
def test_work_cases_keep_updating_and_changing_owner_after_the_ledgers_are_gone(
    pg_admin, feature, capability
) -> None:
    tenant, case_id = _open_case(_ADMIN_DSN, _APP_DSN, feature, capability)
    assert _change_owner(_ADMIN_DSN, tenant, case_id) == ("assessing", "store_manager", 2)


# --- 옛 행이 남은 DB와 통제 (scratch DB) ---------------------------------------------------


@contextmanager
def _scratch_database(*, before: str) -> Iterator[tuple[str, str]]:
    """`before` 번호 앞의 migration만 적용한 새 DB. (관리자 DSN, app DSN)을 돌려준다."""
    database = "storeos_p71_p8d_stage_" + uuid4().hex[:12]
    created = False
    with psycopg.connect(_ADMIN_DSN, autocommit=True) as admin:
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
            dsn = make_conninfo(_ADMIN_DSN, dbname=database)
            with psycopg.connect(dsn, autocommit=True) as conn:
                for migration in sorted(_MIGRATIONS.glob("*.sql")):
                    if migration.name[:4] >= before:
                        break
                    conn.execute(migration.read_text(encoding="utf-8"))
            yield dsn, make_conninfo(_APP_DSN, dbname=database)
        finally:
            if created:
                # 이 시험이 방금 만든 DB 하나만 지운다.
                admin.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                )


def _apply(dsn: str, *steps: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        for path in _new_migrations():
            if path.name[:4] in steps:
                conn.execute(path.read_text(encoding="utf-8"))


def _catalog(dsn: str) -> dict[str, int]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return {
            "tables": conn.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
                (list(REMOVED_TABLES),),
            ).fetchone()[0],
            "functions": conn.execute(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='app' AND p.proname = ANY(%s)",
                (list(REMOVED_FUNCTIONS),),
            ).fetchone()[0],
            "triggers": conn.execute(
                "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                "WHERE NOT t.tgisinternal AND c.relname || '.' || t.tgname = ANY(%s)",
                ([f"{table}.{trigger}" for table, trigger in REMOVED_TRIGGERS_ON_KEPT_TABLES],),
            ).fetchone()[0],
        }


def test_old_rows_stop_the_migration_before_anything_is_dropped(pg_migrated) -> None:
    """운영 DB에 옛 단계 행이 있으면 첫 migration이 거부하고, 객체가 하나도 사라지지 않는다."""
    with _scratch_database(before=_FIRST) as (dsn, _app):
        before = _catalog(dsn)
        assert before == {"tables": 17, "functions": 31, "triggers": 11}
        with psycopg.connect(dsn, autocommit=True) as conn:
            with conn.transaction():
                # 이 행은 옛 파이프라인이 남긴 감사 행을 흉내 낸다. 외래 키와 트리거를 건너뛰는 것은
                # 시험 장치이며(superuser 전용), 제품 경로가 아니다.
                conn.execute("SET LOCAL session_replication_role = replica")
                conn.execute(
                    "INSERT INTO agent_manager_recheck_results"
                    "(tenant_id,commitment_id,case_id,outcome,reason_code,decided_at) "
                    "VALUES (%s,%s,%s,'skipped','p8d_old_row',now())",
                    (str(uuid4()), str(uuid4()), str(uuid4())),
                )
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refused:
            _apply(dsn, "0275")
        assert "agent_manager_recheck_results" in str(refused.value)
        assert _catalog(dsn) == before, "거부는 아무것도 지우지 않아야 한다"
        # 운영자가 행을 보존한 뒤 비우면 같은 migration 다섯 개가 그대로 적용된다.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("TRUNCATE agent_manager_recheck_results")
        _apply(dsn, *_STEPS)
        assert _catalog(dsn) == {"tables": 0, "functions": 0, "triggers": 0}


def test_the_upgraded_database_keeps_updating_work_cases(pg_migrated) -> None:
    """m25 상태(옛 객체가 모두 있는 DB)에 새 migration 다섯 개만 적용해도 Case 갱신이 성공한다."""
    with _scratch_database(before=_FIRST) as (dsn, app_dsn):
        for feature, capability in _FEATURES:
            tenant, case_id = _open_case(dsn, app_dsn, feature, capability)
            assert _change_owner(dsn, tenant, case_id)[1:] == ("store_manager", 2)
        _apply(dsn, *_STEPS)
        for feature, capability in _FEATURES:
            tenant, case_id = _open_case(dsn, app_dsn, feature, capability)
            assert _change_owner(dsn, tenant, case_id) == ("assessing", "store_manager", 2)


def test_control_dropping_only_the_tables_breaks_case_owner_changes(pg_migrated) -> None:
    """통제: 트리거와 함수를 지우지 않고 표만 지우면 위 시험이 실패해야 한다.

    이 시험이 통과한다는 것은 '표를 먼저 지우는 순서 실수'를 8.1 시험이 실제로 잡는다는 뜻이다.
    """
    with _scratch_database(before=_FIRST) as (dsn, app_dsn):
        tenant, case_id = _open_case(dsn, app_dsn, "F06", "mon03")
        _apply(dsn, "0278", "0279")
        assert _catalog(dsn)["tables"] == 0
        assert _catalog(dsn)["triggers"] == 11
        # 트리거 본문이 `DECLARE h manager_reassign_heads`로 지운 표의 행 타입을 먼저 해석하므로
        # 오류는 '타입 없음'(UndefinedObject)으로 나온다. 다른 함수는 '표 없음'으로 난다.
        with pytest.raises((psycopg.errors.UndefinedTable, psycopg.errors.UndefinedObject)):
            _change_owner(dsn, tenant, case_id)
