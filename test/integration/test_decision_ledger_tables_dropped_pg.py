"""PLAN70 8.3 후속: 판단 원장 표 4개와 접수 트리거, 결정 함수가 DB에서 사라졌다 (0290~0291).

## 이 파일이 확인하는 것

1. 표 4개(`agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`,
   `manager_decision_signing_keys`)가 없다. 보류 표 5개 중 마지막 `agent_manager_work_evidence`는
   0292가 지웠고 `test_work_evidence_table_dropped_pg.py`가 확인한다.
2. 접수 트리거 5개와 결정 함수 16개가 없고, native 접수 트리거는 남아 있다. 어떤 함수 본문도 지운
   표나 함수의 이름을 담지 않는다.
3. 접수 링크 표가 판단 표를 가리키는 외래 키는 없지만 `decision_id` 컬럼은 남아 있다. 외래 키와
   트리거가 지키던 불변식은 `NOT VALID` CHECK가 옮겨 받았고, 새 옛 모양 행은 거부한다.
   책임 접수 링크 표는 0293이 지웠으므로, 그 표의 외래 키와 CHECK는 0290 직후 상태의
   scratch DB에서만 확인한다.
4. 업그레이드 경로. 0290은 비파괴라 행이 있어도 적용되고, 0291은 원장 행이 있으면 아무것도 지우기
   전에 거부한다. 운영자가 원장을 보존하고 비우면 그대로 적용되며 옛 접수 행은 남는다. 서명 키 행은
   적용을 막지 않는다.
5. 통제. 0290 없이 표만 지우려 하면 PG가 링크 표의 외래 키 때문에 거부한다. 이 거부가 두 migration의
   순서가 계약이라는 증거다.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from test.conftest import _ADMIN_DSN, _MIGRATIONS
from test.support.removed_ledger_objects import (
    KEPT_NATIVE_ACCEPTANCE_TRIGGERS,
    KEPT_RELATED_FUNCTIONS,
    LEDGER_ROW_GUARDED_TABLES,
    NATIVE_LINK_CHECK,
    NO_NEW_RESPONSIBILITY_LINK_CHECK,
    REMOVED_ACCEPTED_BUNDLE_TRIGGERS,
    REMOVED_LEDGER_FUNCTIONS,
    REMOVED_LEDGER_TABLES,
    REMOVED_LINK_FOREIGN_KEYS,
)

pytestmark = pytest.mark.integration

_FIRST = "0290"
_STEPS = ("0290", "0291")


def _word(names: tuple[str, ...]) -> str:
    return r"\m(" + "|".join(names) + r")\M"


def _new_migrations() -> list[Path]:
    return [path for path in sorted(_MIGRATIONS.glob("*.sql")) if path.name[:4] in _STEPS]


def _code(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )


# --- 카탈로그 확인 (공유 DB, 모든 migration 적용 뒤) -----------------------------------------


def test_the_ledger_drop_is_two_ordered_migrations_with_no_cascade() -> None:
    files = _new_migrations()
    assert [path.name[:4] for path in files] == list(_STEPS)
    code = {path.name[:4]: _code(path) for path in files}
    # 0290은 비파괴다: 외래 키, CHECK, 트리거만 다루고 표와 함수는 지우지 않는다.
    assert "DROP CONSTRAINT" in code["0290"] and "DROP TRIGGER" in code["0290"]
    assert "NOT VALID" in code["0290"]
    assert "DROP TABLE" not in code["0290"] and "DROP FUNCTION" not in code["0290"]
    # 0291은 파괴다: 행 검사 뒤 표와 함수를 지운다.
    assert "DROP TABLE" in code["0291"] and "DROP FUNCTION" in code["0291"]
    assert "55000" in code["0291"]
    for name, body in code.items():
        assert not re.search(r"\bCASCADE\b", body, re.IGNORECASE), name
        assert not re.search(r"\bIF\s+EXISTS\b", body, re.IGNORECASE), name


def test_the_row_check_holds_an_exclusive_lock_until_the_drop() -> None:
    """행 검사의 `count(*)`는 ACCESS SHARE만 잡는다. 검사 뒤 DROP 전에 커밋된 원장 행이 검사 없이
    사라지지 않도록, 검사보다 먼저 세 원장 표를 ACCESS EXCLUSIVE로 잠가야 한다
    (보안 검토 2026-10-12).
    """
    code = _code(next(path for path in _new_migrations() if path.name.startswith("0291")))
    lock = re.search(
        r"LOCK\s+TABLE\s+([\w\s,]+?)\s+IN\s+ACCESS\s+EXCLUSIVE\s+MODE", code, re.IGNORECASE
    )
    assert lock is not None, "0291에 원장 표 잠금이 없다"
    locked = {name.strip() for name in lock.group(1).split(",")}
    assert locked == set(LEDGER_ROW_GUARDED_TABLES)
    assert lock.start() < code.index("count(*)") < code.index("DROP TABLE")


def test_the_four_ledger_tables_are_gone(pg_admin) -> None:
    assert len(REMOVED_LEDGER_TABLES) == 4
    remaining = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
        (list(REMOVED_LEDGER_TABLES),),
    ).fetchall()
    assert remaining == []
    # 양성 대조: 같은 질의가 이 표들과 같은 계열의 살아 있는 표는 본다.
    live = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
        (["agent_accepted_intent_links", "agent_accepted_intent_snapshots"],),
    ).fetchall()
    assert len(live) == 2


def test_the_accepted_bundle_triggers_are_gone_and_the_native_ones_stay(pg_admin) -> None:
    present = {
        (row["relname"], row["tgname"])
        for row in pg_admin.execute(
            "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "WHERE NOT t.tgisinternal"
        ).fetchall()
    }
    assert not present & set(REMOVED_ACCEPTED_BUNDLE_TRIGGERS)
    # 양성 대조: 같은 질의가 남아 있어야 하는 native 접수 트리거는 본다.
    for kept in KEPT_NATIVE_ACCEPTANCE_TRIGGERS:
        assert kept in present, kept


def test_every_removed_ledger_function_is_gone_and_none_was_overloaded(pg_admin) -> None:
    assert len(REMOVED_LEDGER_FUNCTIONS) == 16
    remaining = pg_admin.execute(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.proname = ANY(%s)",
        (list(REMOVED_LEDGER_FUNCTIONS),),
    ).fetchall()
    assert remaining == []
    kept = {
        row["proname"]
        for row in pg_admin.execute(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname IN ('app','public') AND p.proname = ANY(%s)",
            (list(KEPT_RELATED_FUNCTIONS),),
        ).fetchall()
    }
    assert kept == set(KEPT_RELATED_FUNCTIONS)


def test_no_function_body_names_a_removed_ledger_table_or_function(pg_admin) -> None:
    """남은 함수 본문이 지운 표나 함수를 부르면, 그 경로는 호출되는 순간에야 실패한다."""
    names = REMOVED_LEDGER_TABLES + REMOVED_LEDGER_FUNCTIONS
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
        (_word(("agent_accepted_intent_links",)),),
    ).fetchone()["n"]
    assert live > 0


def test_no_policy_view_or_constraint_depends_on_a_removed_ledger_table(pg_admin) -> None:
    names = _word(REMOVED_LEDGER_TABLES)
    views = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_views WHERE schemaname='public' AND definition ~ %s",
        (names,),
    ).fetchone()["n"]
    policies = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_policies "
        "WHERE coalesce(qual,'')||coalesce(with_check,'') ~ %s",
        (names,),
    ).fetchone()["n"]
    assert (views, policies) == (0, 0)
    # 책임 접수 링크 표는 0293이 지웠다. 그 표의 외래 키는 0290 직후 scratch DB 시험이 확인한다.
    for relation, constraint in REMOVED_LINK_FOREIGN_KEYS[:1]:
        found = pg_admin.execute(
            "SELECT 1 FROM pg_constraint WHERE conrelid=%s::regclass AND conname=%s",
            (relation, constraint),
        ).fetchone()
        assert found is None, (relation, constraint)
    # 양성 대조: 같은 표의 다른 외래 키(스냅샷, 사례, 명령, 실행)는 남아 있다.
    kept_foreign_keys = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_constraint WHERE contype='f' AND conrelid = %s::regclass",
        ("agent_accepted_intent_links",),
    ).fetchone()["n"]
    assert kept_foreign_keys >= 4


def test_the_intent_link_table_keeps_a_decision_id_column_without_a_reference(pg_admin) -> None:
    """컬럼은 살아 있는 코드(native INSERT, 트리거 함수, 기존 CHECK)가 읽으므로 남긴다."""
    column = pg_admin.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='agent_accepted_intent_links' "
        "AND column_name='decision_id'"
    ).fetchone()
    assert column is not None


# --- 외래 키와 트리거가 지키던 불변식은 CHECK가 옮겨 받았다 ------------------------------------


def test_the_replacement_check_exists_and_leaves_old_rows_alone(pg_admin) -> None:
    table, check = NATIVE_LINK_CHECK
    row = pg_admin.execute(
        "SELECT convalidated FROM pg_constraint WHERE conrelid=%s::regclass AND conname=%s",
        (table, check),
    ).fetchone()
    assert row is not None, check
    assert row["convalidated"] is False, "옛 행이 있는 DB에도 적용되도록 NOT VALID여야 한다"


class _Rollback(Exception):
    pass


def _try_intent_link(pg_admin, *, decision, run) -> None:
    """외래 키와 트리거는 건너뛰고 CHECK만 남기는 시험 장치(superuser 전용). 제품 경로가 아니다.

    CHECK를 통과하면 `_Rollback`으로 트랜잭션을 되돌려 행을 남기지 않는다.
    """
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL session_replication_role = replica")
        pg_admin.execute(
            "INSERT INTO agent_accepted_intent_links"
            "(tenant_id,command_receipt_id,outcome_index,snapshot_id,case_id,decision_id,"
            "producer_run_id) VALUES (%s,%s,0,%s,%s,%s,%s)",
            (uuid4(), uuid4(), uuid4(), uuid4(), decision, run),
        )
        raise _Rollback


def test_an_old_shaped_intent_link_is_refused_and_a_native_one_passes(pg_admin) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as refused:
        _try_intent_link(pg_admin, decision=uuid4(), run=None)
    assert NATIVE_LINK_CHECK[1] in str(refused.value)
    # 통제: 같은 장치로 native 모양(decision NULL, run 있음)은 CHECK를 통과한다.
    with pytest.raises(_Rollback):
        _try_intent_link(pg_admin, decision=None, run=uuid4())


# --- 업그레이드 경로 (scratch DB) -----------------------------------------------------------


@contextmanager
def _scratch_database(*, before: str) -> Iterator[str]:
    """`before` 번호 앞의 migration만 적용한 새 DB의 관리자 DSN을 돌려준다."""
    database = "storeos_p71_p8h_ledger_" + uuid4().hex[:12]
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
            yield dsn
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


def _count_present(dsn: str) -> dict[str, int]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return {
            "tables": conn.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
                (list(REMOVED_LEDGER_TABLES),),
            ).fetchone()[0],
            "functions": conn.execute(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='app' AND p.proname = ANY(%s)",
                (list(REMOVED_LEDGER_FUNCTIONS),),
            ).fetchone()[0],
            "triggers": conn.execute(
                "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                "WHERE NOT t.tgisinternal AND c.relname || '.' || t.tgname = ANY(%s)",
                ([f"{table}.{trigger}" for table, trigger in REMOVED_ACCEPTED_BUNDLE_TRIGGERS],),
            ).fetchone()[0],
        }


_BEFORE = {"tables": 4, "functions": 16, "triggers": 5}
_AFTER = {"tables": 0, "functions": 0, "triggers": 0}


def _seed_selection_row(conn: psycopg.Connection) -> None:
    """옛 파이프라인이 남긴 선택 감사 행을 흉내 낸다. 외래 키와 트리거를 건너뛰는 시험 장치다."""
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_decision_selections"
            "(tenant_id,source,source_event_id,decision_id,head_version,request_hash,event_id,"
            "principal_id,principal_kind) VALUES (%s,'p8h','e1',%s,1,%s,%s,'actor','human')",
            (uuid4(), uuid4(), "a" * 64, uuid4()),
        )


def _seed_legacy_link(conn: psycopg.Connection) -> str:
    """결정 참조가 있는 옛 접수 링크를 흉내 낸다. 가리키는 결정 행은 만들지 않는다."""
    receipt = str(uuid4())
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_accepted_intent_links"
            "(tenant_id,command_receipt_id,outcome_index,snapshot_id,case_id,decision_id,"
            "producer_run_id) VALUES (%s,%s,0,%s,%s,%s,NULL)",
            (uuid4(), receipt, uuid4(), uuid4(), uuid4()),
        )
    return receipt


def test_the_non_destructive_step_applies_even_when_ledger_rows_exist(pg_migrated) -> None:
    """0290은 지우지 않으므로 원장 행이 있어도 적용되고, 외래 키만 사라진다."""
    with _scratch_database(before=_FIRST) as dsn:
        with psycopg.connect(dsn, autocommit=True) as conn:
            _seed_selection_row(conn)
        assert _count_present(dsn) == _BEFORE
        _apply(dsn, "0290")
        after = _count_present(dsn)
        assert after["tables"] == 4 and after["functions"] == 16 and after["triggers"] == 0
        with psycopg.connect(dsn, autocommit=True) as conn:
            remaining = conn.execute(
                "SELECT count(*) FROM pg_constraint WHERE contype='f' AND conname = ANY(%s)",
                ([name for _, name in REMOVED_LINK_FOREIGN_KEYS],),
            ).fetchone()[0]
            assert remaining == 0


def test_the_non_destructive_step_still_refuses_a_new_responsibility_link(pg_migrated) -> None:
    """책임 접수 링크 표는 0293이 지웠다.

    0290 직후 상태에서 `CHECK (false)`가 새 행을 거부했음을 남긴다.
    """
    with _scratch_database(before=_FIRST) as dsn:
        _apply(dsn, "0290")
        with psycopg.connect(dsn, autocommit=True) as conn:
            table, check = NO_NEW_RESPONSIBILITY_LINK_CHECK
            row = conn.execute(
                "SELECT convalidated FROM pg_constraint WHERE conrelid=%s::regclass AND conname=%s",
                (table, check),
            ).fetchone()
            assert row == (False,), "옛 행이 있는 DB에도 적용되도록 NOT VALID여야 한다"
            with pytest.raises(psycopg.errors.CheckViolation) as refused, conn.transaction():
                conn.execute("SET LOCAL session_replication_role = replica")
                conn.execute(
                    "INSERT INTO agent_accepted_responsibility_links"
                    "(tenant_id,command_receipt_id,outcome_index,snapshot_id,responsibility_id,"
                    "decision_id) VALUES (%s,%s,0,%s,%s,%s)",
                    (uuid4(), uuid4(), uuid4(), uuid4(), uuid4()),
                )
            assert check in str(refused.value)


def test_ledger_rows_stop_the_destructive_step_and_the_operator_path_then_succeeds(
    pg_migrated,
) -> None:
    """원장 행이 있으면 0291이 거부한다. 보존하고 비우면 적용되고 옛 링크는 남는다."""
    with _scratch_database(before=_FIRST) as dsn:
        with psycopg.connect(dsn, autocommit=True) as conn:
            _seed_selection_row(conn)
            receipt = _seed_legacy_link(conn)
        _apply(dsn, "0290")
        before = _count_present(dsn)
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refused:
            _apply(dsn, "0291")
        assert "agent_decision_selections" in str(refused.value)
        assert "agent_decision_selections" in LEDGER_ROW_GUARDED_TABLES
        assert _count_present(dsn) == before, "거부는 아무것도 지우지 않아야 한다"
        # 운영자 경로: 원장을 pg_dump로 보존한 뒤 세 표를 함께 비운다.
        # 불변 트리거는 TRUNCATE에 발화하지 않는다.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "TRUNCATE agent_action_decisions, agent_action_heads, agent_decision_selections"
            )
        _apply(dsn, "0291")
        assert _count_present(dsn) == _AFTER
        with psycopg.connect(dsn, autocommit=True) as conn:
            kept = conn.execute(
                "SELECT count(*) FROM agent_accepted_intent_links WHERE command_receipt_id=%s",
                (receipt,),
            ).fetchone()[0]
        assert kept == 1, "옛 접수 행은 결정 참조가 끊긴 채 남아야 한다"


def test_a_signing_key_row_does_not_block_the_drop(pg_migrated) -> None:
    """키 표는 처리 장치다. 원장이 비어 있으면 키는 쓸 곳이 없으므로 행이 있어도 함께 지운다."""
    with _scratch_database(before=_FIRST) as dsn:
        tenant = str(uuid4())
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO tenants(id,name) VALUES (%s,'p8h')", (tenant,))
            conn.execute(
                "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s)",
                (tenant, b"p8h-test-key-not-a-secret-32-bytes!!"),
            )
        _apply(dsn, *_STEPS)
        assert _count_present(dsn) == _AFTER


def test_the_clean_upgrade_applies_both_steps(pg_migrated) -> None:
    with _scratch_database(before=_FIRST) as dsn:
        assert _count_present(dsn) == _BEFORE
        _apply(dsn, *_STEPS)
        assert _count_present(dsn) == _AFTER


def test_control_dropping_the_tables_without_the_first_step_is_refused(pg_migrated) -> None:
    """통제: 0290 없이 0291만 적용하면 접수 링크 표의 외래 키가 표 삭제를 막는다.

    이 시험이 통과한다는 것은 두 migration의 순서가 계약이라는 뜻이다. 외래 키를 끊지 않고 표를
    지우려면 CASCADE가 필요하고, 그러면 링크 행이 함께 사라진다.
    """
    with _scratch_database(before=_FIRST) as dsn:
        with pytest.raises(psycopg.errors.DependentObjectsStillExist):
            _apply(dsn, "0291")
        assert _count_present(dsn) == _BEFORE
