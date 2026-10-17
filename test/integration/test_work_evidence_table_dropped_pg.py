"""PLAN70 8.3 후속: 업무 근거 표 `agent_manager_work_evidence`가 DB에서 사라졌다 (0292).

보류 표 5개 중 마지막이다. 앞 4개는 `test_decision_ledger_tables_dropped_pg.py`가 확인한다.

## 이 파일이 확인하는 것

1. 표와 이 표의 INSERT 트리거 전용 함수가 없다. 어떤 함수 본문, 정책, 뷰도 지운 이름을 담지 않는다.
2. 업그레이드 경로. 이 표는 대화에 묶인 반환 대상이므로 행이 있으면 0292가 아무것도 지우기 전에
   `55000`으로 거부한다. 운영자가 행을 보존하고 비우면 그대로 적용된다.
3. 통제. 같은 질의가 살아 있는 표는 잡는다(눈먼 센서가 아니다). 행 시드 장치가 실제 행을 만든다.
4. 읽기 경로. 점주 비공개 검토 목록이 이 표를 읽는 SQL을 더 이상 실행하지 않는다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.infrastructure.persistence.manager_intent_codecs import intent_review_items

from test.conftest import _ADMIN_DSN, _MIGRATIONS
from test.support.removed_work_evidence_objects import (
    REMOVED_WORK_EVIDENCE_FUNCTION,
    REMOVED_WORK_EVIDENCE_POLICIES,
    REMOVED_WORK_EVIDENCE_TABLE,
    REMOVED_WORK_EVIDENCE_TRIGGER,
)
from test.unit.domain.test_manager_intent_contracts import draft

pytestmark = pytest.mark.integration

_STEP = "0292"


def _word(*names: str) -> str:
    return r"\m(" + "|".join(names) + r")\M"


def _step_file() -> Path:
    files = [path for path in sorted(_MIGRATIONS.glob("*.sql")) if path.name[:4] == _STEP]
    assert len(files) == 1, files
    return files[0]


def _code(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )


# --- 카탈로그 확인 (공유 DB, 모든 migration 적용 뒤) -----------------------------------------


def test_the_drop_is_one_guarded_migration_with_no_cascade() -> None:
    body = _code(_step_file())
    assert "DROP TABLE" in body and "DROP FUNCTION" in body
    assert "55000" in body, "행이 있으면 아무것도 지우기 전에 거부해야 한다"
    assert not re.search(r"\bCASCADE\b", body, re.IGNORECASE)
    assert not re.search(r"\bIF\s+EXISTS\b", body, re.IGNORECASE)


def test_the_row_check_holds_an_exclusive_lock_until_the_drop() -> None:
    """행 검사의 `count(*)`는 ACCESS SHARE만 잡는다. 검사 뒤 DROP 전에 커밋된 행이 검사 없이
    사라지지 않도록, 검사보다 먼저 표를 ACCESS EXCLUSIVE로 잠가야 한다(보안 검토 2026-10-12).
    """
    code = _code(_step_file())
    lock = re.search(
        r"LOCK\s+TABLE\s+([\w\s,]+?)\s+IN\s+ACCESS\s+EXCLUSIVE\s+MODE", code, re.IGNORECASE
    )
    assert lock is not None, "0292에 표 잠금이 없다"
    assert {name.strip() for name in lock.group(1).split(",")} == {REMOVED_WORK_EVIDENCE_TABLE}
    assert lock.start() < code.index("count(*)") < code.index("DROP TABLE")


def test_the_work_evidence_table_is_gone(pg_admin) -> None:
    table = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename=%s",
        (REMOVED_WORK_EVIDENCE_TABLE,),
    ).fetchall()
    assert table == []
    # 양성 대조: 같은 질의가 이 표와 같은 계열의 살아 있는 표는 본다.
    live = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename=%s",
        ("agent_manager_message_publications",),
    ).fetchall()
    assert len(live) == 1


def test_the_insert_trigger_function_trigger_and_policies_are_gone(pg_admin) -> None:
    functions = pg_admin.execute(
        "SELECT p.oid::regprocedure::text AS signature FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.proname=%s",
        (REMOVED_WORK_EVIDENCE_FUNCTION,),
    ).fetchall()
    assert functions == []
    triggers = pg_admin.execute(
        "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgname=%s",
        (REMOVED_WORK_EVIDENCE_TRIGGER[1],),
    ).fetchall()
    assert triggers == []
    policies = pg_admin.execute(
        "SELECT policyname FROM pg_policies WHERE policyname = ANY(%s)",
        (list(REMOVED_WORK_EVIDENCE_POLICIES),),
    ).fetchall()
    assert policies == []


def test_no_function_body_policy_or_view_names_the_removed_objects(pg_admin) -> None:
    """남은 함수 본문이 지운 표나 함수를 부르면, 그 경로는 호출되는 순간에야 실패한다."""
    pattern = _word(REMOVED_WORK_EVIDENCE_TABLE, REMOVED_WORK_EVIDENCE_FUNCTION)
    bodies = pg_admin.execute(
        "SELECT p.oid::regprocedure::text AS signature FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.prosrc ~ %s ORDER BY 1",
        (pattern,),
    ).fetchall()
    assert [row["signature"] for row in bodies] == []
    views = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_views WHERE schemaname='public' AND definition ~ %s",
        (pattern,),
    ).fetchone()["n"]
    policies = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_policies "
        "WHERE coalesce(qual,'')||coalesce(with_check,'') ~ %s",
        (pattern,),
    ).fetchone()["n"]
    assert (views, policies) == (0, 0)
    # 양성 대조: 같은 정규식이 살아 있는 표 이름은 잡는다.
    live = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.prosrc ~ %s",
        (_word("agent_accepted_intent_links"),),
    ).fetchone()["n"]
    assert live > 0


# --- 업그레이드 경로 (scratch DB) -----------------------------------------------------------


@contextmanager
def _scratch_database(*, before: str) -> Iterator[str]:
    """`before` 번호 앞의 migration만 적용한 새 DB의 관리자 DSN을 돌려준다."""
    database = "storeos_p71_p8h2_evidence_" + uuid4().hex[:12]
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


def _apply(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(_step_file().read_text(encoding="utf-8"))


def _present(dsn: str) -> dict[str, int]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return {
            "table": conn.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename=%s",
                (REMOVED_WORK_EVIDENCE_TABLE,),
            ).fetchone()[0],
            "function": conn.execute(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='app' AND p.proname=%s",
                (REMOVED_WORK_EVIDENCE_FUNCTION,),
            ).fetchone()[0],
        }


_BEFORE = {"table": 1, "function": 1}
_AFTER = {"table": 0, "function": 0}


def _seed_evidence_row(conn: psycopg.Connection) -> None:
    """옛 파이프라인이 남긴 업무 근거 행을 흉내 낸다. 외래 키와 트리거를 건너뛰는 시험 장치다."""
    tenant, conversation, message, owner, evidence = (uuid4() for _ in range(5))
    observed = datetime.now(UTC)
    expires = observed + timedelta(hours=1)
    digest = "a" * 64
    payload = json.dumps(
        {
            "scope": {"tenant_id": str(tenant)},
            "evidence_id": str(evidence),
            "conversation_id": str(conversation),
            "message_id": str(message),
            "owner_actor_id": str(owner),
            "claim_generation": 1,
            "item_index": 0,
            "version": 1,
            "source_sha256": digest,
            "observed_at": observed.isoformat(),
            "expires_at": expires.isoformat(),
        }
    )
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_manager_work_evidence(tenant_id,conversation_id,message_id,"
            "owner_actor_id,claim_generation,item_index,evidence_id,evidence_version,"
            "source_sha256,payload,observed_at,expires_at) "
            "VALUES (%s,%s,%s,%s,1,0,%s,1,%s,%s::jsonb,%s,%s)",
            (tenant, conversation, message, owner, evidence, digest, payload, observed, expires),
        )


def _row_count(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT count(*) FROM agent_manager_work_evidence").fetchone()[0]


def test_the_clean_upgrade_applies_and_removes_both_objects(pg_migrated) -> None:
    with _scratch_database(before=_STEP) as dsn:
        assert _present(dsn) == _BEFORE
        _apply(dsn)
        assert _present(dsn) == _AFTER


def test_a_work_evidence_row_stops_the_drop_and_the_operator_path_then_succeeds(
    pg_migrated,
) -> None:
    """행이 있으면 0292가 거부한다. 보존하고 비우면 적용된다."""
    with _scratch_database(before=_STEP) as dsn:
        with psycopg.connect(dsn, autocommit=True) as conn:
            _seed_evidence_row(conn)
            assert _row_count(conn) == 1
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refused:
            _apply(dsn)
        assert "agent_manager_work_evidence" in str(refused.value)
        assert _present(dsn) == _BEFORE, "거부는 아무것도 지우지 않아야 한다"
        # 운영자 경로: 표를 pg_dump로 보존한 뒤 비운다.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("TRUNCATE agent_manager_work_evidence")
        _apply(dsn)
        assert _present(dsn) == _AFTER


def test_control_the_row_seed_makes_a_row_that_is_really_there(pg_migrated) -> None:
    """통제: 시드 장치가 CHECK를 통과하는 행을 만든다. 만들지 못하면 위 거부 시험은 헛돈다."""
    with _scratch_database(before=_STEP) as dsn, psycopg.connect(dsn, autocommit=True) as conn:
        _seed_evidence_row(conn)
        assert _row_count(conn) == 1


# --- 읽기 경로 -------------------------------------------------------------------------------


class _RecordingCursor:
    """실행한 SQL을 기록하는 가짜 커서. 비공개 검토 목록의 읽기 경로가 어떤 표를 읽는지 본다."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, statement: str, _params: object = None) -> None:
        self.statements.append(statement)

    def fetchall(self) -> list[dict[str, object]]:
        return []


def test_the_private_review_list_does_not_read_the_work_evidence_table() -> None:
    now = datetime.now(UTC)
    value = draft()
    legacy_basis = ManagerActionBasis(
        f"manager-work-evidence:{uuid4()}", 1, now, now + timedelta(hours=1)
    )
    value = replace(value, payload=replace(value.payload, basis=(legacy_basis,)))
    cursor = _RecordingCursor()
    items = intent_review_items(cursor, str(uuid4()), (value,))
    assert len(items) == 1
    assert items[0].business_date is None
    assert cursor.statements, "검토 항목은 기각 기록을 읽는다(통제: 가짜 커서가 호출을 본다)"
    assert not [s for s in cursor.statements if REMOVED_WORK_EVIDENCE_TABLE in s]
