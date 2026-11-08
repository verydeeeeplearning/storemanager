"""PLAN70 8.3 후속: writer 역할 정리와 책임 접수 표 제거 (migration 0293, 보안 검토 결함 3).

## 이 파일이 확인하는 것

1. 책임 접수 표 2개와 writer 소유 조회 함수 5개가 없다. 어떤 함수 본문, 정책, 뷰도 지운 이름을
   담지 않는다.
2. writer 전용 RLS 정책 5개가 없고, 이 데이터베이스 안에서 `manager_decision_writer` 역할에 걸린
   의존(소유, 권한 목록, 정책)이 하나도 없다. 같은 질의가 `app` 역할의 의존은 본다(양성 대조).
   역할 자체와 `app` 구성원 관계는 클러스터 전역 정보라 남는다.
3. 책임 부모 표(`agent_responsibilities`)가 지운 스냅샷 표를 가리키던 외래 키는 없고, 스냅샷을
   가리키는 행은 트리거가 거부한다.
4. 업그레이드 경로. 두 표 중 하나라도 행이 있으면 아무것도 지우기 전에 ERRCODE 55000으로 거부한다.
   운영자가 보존하고 비우면 그대로 적용된다.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from test.conftest import _ADMIN_DSN, _MIGRATIONS
from test.support.removed_writer_objects import (
    REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES,
    REMOVED_RESPONSIBILITY_PARENT_FK,
    REMOVED_WRITER_LOOKUP_FUNCTIONS,
    REMOVED_WRITER_POLICIES,
    WRITER_ROLE,
)

pytestmark = pytest.mark.integration

_NUMBER = "0293"
_BEFORE_UNLINK = "0290"


def _word(names: tuple[str, ...]) -> str:
    return r"\m(" + "|".join(names) + r")\M"


def _migration() -> Path:
    found = [path for path in sorted(_MIGRATIONS.glob("*.sql")) if path.name[:4] == _NUMBER]
    assert len(found) == 1, found
    return found[0]


def _code(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )


# --- migration 형태 -------------------------------------------------------------------------


def test_the_cleanup_is_one_forward_only_migration_without_cascade_or_if_exists() -> None:
    code = _code(_migration())
    assert "DROP TABLE" in code and "DROP FUNCTION" in code and "DROP POLICY" in code
    assert "REVOKE" in code and "55000" in code
    assert not re.search(r"\bCASCADE\b", code, re.IGNORECASE)
    assert not re.search(r"\bIF\s+EXISTS\b", code, re.IGNORECASE)
    # 역할은 클러스터 전역 객체다. 다른 데이터베이스가 같은 역할을 쓸 수 있으므로 지우지 않는다.
    assert not re.search(r"\bDROP\s+ROLE\b", code, re.IGNORECASE)
    assert not re.search(r"\bDROP\s+OWNED\b", code, re.IGNORECASE), (
        "이름 없는 일괄 삭제는 쓰지 않는다"
    )
    assert not re.search(r"\bREVOKE\b[^;]*\bFROM\s+app\b", code, re.IGNORECASE | re.DOTALL)


def test_the_snapshot_foreign_key_is_dropped_only_when_it_is_present() -> None:
    """운영자가 이 외래 키를 먼저 끊고 접수 표 2개만 비울 수 있어야 한다 (보안 검토 결함 1).

    조건 없는 DROP CONSTRAINT는 이미 끊긴 DB에서 migration을 멈춘다. `IF EXISTS` 대신 카탈로그
    존재 검사를 거친 DO 블록 안에서만 끊는다. 이 한 곳이 '`IF EXISTS` 금지' 원칙의 의도된 예외다.
    """
    code = _code(_migration())
    statement = (
        "ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk;"
    )
    assert code.count(statement) == 1
    before = code[: code.index(statement)]
    block = before[before.rindex("DO $$") :]
    assert "pg_constraint" in block and "conname" in block, "존재 검사가 DO 블록 안에 있어야 한다"
    assert block.count("DO $$") == 1 and "END IF" not in block, "DROP은 존재 검사와 같은 분기"


def test_the_row_check_holds_an_exclusive_lock_until_the_drop() -> None:
    """행 검사의 `count(*)`는 ACCESS SHARE만 잡는다.

    검사 뒤 DROP 전에 커밋된 행이 검사 없이 사라지지 않도록, 검사보다 먼저 두 표를
    ACCESS EXCLUSIVE로 잠가야 한다(0291, 0292와 같은 규칙).
    """
    code = _code(_migration())
    lock = re.search(
        r"LOCK\s+TABLE\s+([\w\s,]+?)\s+IN\s+ACCESS\s+EXCLUSIVE\s+MODE", code, re.IGNORECASE
    )
    assert lock is not None, "0293에 표 잠금이 없다"
    locked = {name.strip() for name in lock.group(1).split(",")}
    assert locked == set(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES)
    assert lock.start() < code.index("count(*)") < code.index("DROP TABLE")


# --- 카탈로그 확인 (공유 DB, 모든 migration 적용 뒤) -----------------------------------------


def test_the_responsibility_acceptance_tables_are_gone(pg_admin) -> None:
    assert len(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES) == 2
    remaining = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
        (list(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES),),
    ).fetchall()
    assert remaining == []
    # 양성 대조: 같은 질의가 같은 계열의 살아 있는 표는 본다.
    live = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
        (["agent_accepted_intent_links", "agent_accepted_intent_snapshots"],),
    ).fetchall()
    assert len(live) == 2


def test_the_writer_lookup_functions_are_gone_and_none_was_overloaded(pg_admin) -> None:
    assert len(REMOVED_WRITER_LOOKUP_FUNCTIONS) == 5
    remaining = pg_admin.execute(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname IN ('app','public') AND p.proname = ANY(%s)",
        (list(REMOVED_WRITER_LOOKUP_FUNCTIONS),),
    ).fetchall()
    assert remaining == []
    # 양성 대조: 같은 질의가 남아 있어야 하는 native 접수 검증 함수는 본다.
    kept = pg_admin.execute(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.proname = 'require_autonomous_accepted_bundle'"
    ).fetchall()
    assert len(kept) == 1


def test_no_function_body_names_a_removed_table_or_lookup_function(pg_admin) -> None:
    """남은 함수 본문이 지운 표나 함수를 부르면, 그 경로는 호출되는 순간에야 실패한다."""
    names = REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES + REMOVED_WRITER_LOOKUP_FUNCTIONS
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


def test_no_policy_view_or_foreign_key_depends_on_a_removed_table(pg_admin) -> None:
    names = _word(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES)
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
    table, constraint = REMOVED_RESPONSIBILITY_PARENT_FK
    assert (
        pg_admin.execute(
            "SELECT 1 FROM pg_constraint WHERE conrelid=%s::regclass AND conname=%s",
            (table, constraint),
        ).fetchone()
        is None
    )
    # 양성 대조: 같은 표의 다른 외래 키와 컬럼은 남아 있다.
    # 컬럼은 옛 행을 보존하고 CHECK 3개가 읽는다.
    others = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_constraint WHERE contype='f' AND conrelid=%s::regclass",
        (table,),
    ).fetchone()["n"]
    assert others >= 3
    column = pg_admin.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s AND column_name='accepted_snapshot_id'",
        (table,),
    ).fetchone()
    assert column is not None


def test_the_replaced_trigger_function_keeps_its_path_and_ends_it_with_pg_temp(pg_admin) -> None:
    """임시 스키마가 감사 표를 가리지 못하도록 `pg_temp`를 경로 끝에 둔다 (0276 규약, 결함 2)."""
    config = pg_admin.execute(
        "SELECT p.proconfig, p.prosecdef FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.proname='require_responsibility_command_audit'"
    ).fetchone()
    assert config["prosecdef"] is False, "SECURITY INVOKER를 유지한다"
    assert config["proconfig"] == ["search_path=pg_catalog, public, app, pg_temp"]
    # 양성 대조: 같은 질의 모양이 pg_temp로 끝나는 다른 함수의 경로는 본다.
    guard = pg_admin.execute(
        "SELECT count(*) AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='app' AND p.proconfig::text LIKE '%%pg_temp%%'"
    ).fetchone()
    assert guard["n"] > 0


def test_the_writer_policies_are_gone_and_the_app_policies_stay(pg_admin) -> None:
    present = {
        (row["tablename"], row["policyname"])
        for row in pg_admin.execute("SELECT tablename, policyname FROM pg_policies").fetchall()
    }
    assert not present & set(REMOVED_WRITER_POLICIES)
    for_writer = pg_admin.execute(
        "SELECT tablename, policyname FROM pg_policies WHERE %s = ANY(roles)", (WRITER_ROLE,)
    ).fetchall()
    assert for_writer == []
    # 양성 대조: 같은 표들에서 `app` 역할의 정책은 남아 있다.
    for kept in (
        ("agent_intent_commands", "autonomous_command_insert"),
        ("agent_accepted_intent_snapshots", "autonomous_snapshot_insert"),
        ("agent_responsibilities", "manager_responsibility_read"),
    ):
        assert kept in present, kept


_DEPENDENCIES = (
    "SELECT d.deptype, d.classid::regclass::text AS catalog FROM pg_shdepend d "
    "JOIN pg_roles r ON r.oid=d.refobjid "
    "WHERE r.rolname=%s AND d.dbid=(SELECT oid FROM pg_database WHERE datname=current_database())"
)


def test_the_writer_role_has_no_owned_object_privilege_or_policy_left_in_this_database(
    pg_admin,
) -> None:
    assert pg_admin.execute(_DEPENDENCIES, (WRITER_ROLE,)).fetchall() == []
    # 양성 대조: 같은 질의가 `app` 역할의 권한 의존은 본다. 질의가 눈먼 것이 아니다.
    assert pg_admin.execute(_DEPENDENCIES, ("app",)).fetchall() != []


def test_the_writer_role_itself_and_its_app_membership_are_kept(pg_admin) -> None:
    """역할과 구성원 관계는 클러스터 전역이다.

    다른 데이터베이스의 적용 전 함수가 쓸 수 있으므로 남긴다.
    """
    role = pg_admin.execute(
        "SELECT rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=%s", (WRITER_ROLE,)
    ).fetchone()
    assert role == {"rolcanlogin": False, "rolsuper": False, "rolbypassrls": False}
    member = pg_admin.execute(
        "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member "
        "JOIN pg_roles g ON g.oid=m.roleid WHERE r.rolname=%s AND g.rolname='app'",
        (WRITER_ROLE,),
    ).fetchone()
    assert member is not None


def test_an_accepted_parent_row_naming_a_snapshot_is_refused_by_the_trigger(
    pg_admin, seed_tenants
) -> None:
    """외래 키가 사라졌으므로, 스냅샷을 가리키는 책임 부모 행은 트리거가 명시적으로 거부해야 한다.

    `accepted_snapshot_id`는 payload의 `acceptance_ref`에서 생성되는 컬럼이다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    responsibility, snapshot = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    starts, ends = now - timedelta(hours=1), now + timedelta(days=3)
    payload = {
        "responsibility_id": responsibility,
        "scope": {"tenant_id": tenant, "store_id": store},
        "state": "ACTIVE",
        "version": 1,
        "stop_epoch": 0,
        "policy": {
            "policy_ref": "delegation-policy:server-conservative-default",
            "version": 1,
            "content_hash": "c" * 64,
        },
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
        "acceptance_ref": f"accepted-responsibility:{snapshot}",
        "wakeup_ref": f"wakeup:{uuid4()}",
        "control_ref": None,
        "completion_ref": None,
        "recurring": "true",
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
    }
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as refused:
        pg_admin.execute(
            "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,"
            "version,stop_epoch,policy_id,policy_version,policy_hash,payload,created_at,"
            "updated_at,recorded_by,recorded_by_kind,retention_policy_ref,expires_at) "
            "VALUES (%s,%s,%s,'ACTIVE',1,0,NULL,1,%s,%s,%s,%s,%s,'human','retention:test',%s)",
            (
                tenant,
                store,
                responsibility,
                "c" * 64,
                Jsonb(payload),
                now,
                now,
                str(uuid4()),
                ends + timedelta(hours=1),
            ),
        )
    assert "accepted responsibility snapshots were removed" in str(refused.value)


# --- 업그레이드 경로 (scratch DB) -----------------------------------------------------------


def _numbers(first: str, last: str) -> list[Path]:
    return [path for path in sorted(_MIGRATIONS.glob("*.sql")) if first <= path.name[:4] <= last]


@contextmanager
def _scratch_database(*, before: str) -> Iterator[str]:
    """`before` 번호 앞의 migration만 적용한 새 DB의 관리자 DSN을 돌려준다."""
    database = "storeos_p71_p8h3_wr_" + uuid4().hex[:12]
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


def _apply(dsn: str, first: str, last: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        for path in _numbers(first, last):
            conn.execute(path.read_text(encoding="utf-8"))


def _count_present(dsn: str) -> dict[str, int]:
    policies = [f"{table}.{policy}" for table, policy in REMOVED_WRITER_POLICIES]
    with psycopg.connect(dsn, autocommit=True) as conn:
        return {
            "tables": conn.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
                (list(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES),),
            ).fetchone()[0],
            "functions": conn.execute(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='app' AND p.proname = ANY(%s)",
                (list(REMOVED_WRITER_LOOKUP_FUNCTIONS),),
            ).fetchone()[0],
            "policies": conn.execute(
                "SELECT count(*) FROM pg_policies WHERE tablename||'.'||policyname = ANY(%s)",
                (policies,),
            ).fetchone()[0],
        }


_BEFORE = {"tables": 2, "functions": 5, "policies": 5}
_AFTER = {"tables": 0, "functions": 0, "policies": 0}


def _seed_legacy_link(conn: psycopg.Connection) -> None:
    """0290이 CHECK를 걸기 전의 옛 책임 접수 링크를 흉내 낸다.

    외래 키와 트리거를 건너뛰는 시험 장치다.
    """
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_accepted_responsibility_links"
            "(tenant_id,command_receipt_id,outcome_index,snapshot_id,responsibility_id,"
            "decision_id) VALUES (%s,%s,0,%s,%s,%s)",
            (uuid4(), uuid4(), uuid4(), uuid4(), uuid4()),
        )


def _seed_legacy_snapshot(conn: psycopg.Connection) -> None:
    """옛 책임 접수 스냅샷을 흉내 낸다. CHECK는 그대로 만족하고 외래 키와 트리거만 건너뛴다."""
    tenant, store, actor = str(uuid4()), str(uuid4()), str(uuid4())
    snapshot, receipt, intent, responsibility = (str(uuid4()) for _ in range(4))
    tombstone, decision, run = str(uuid4()), str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    starts, ends = now + timedelta(hours=1), now + timedelta(days=3)
    expires = ends + timedelta(hours=1)
    payload = {
        "snapshot_id": snapshot,
        "scope": {"tenant_id": tenant, "store_id": store},
        "accepted_by": actor,
        "command_receipt_id": receipt,
        "intent_id": intent,
        "draft_version": 1,
        "item_index": 0,
        "source_message_tombstone_id": tombstone,
        "review_hash": "d" * 64,
        "initial_decision_id": decision,
        "producer_run_id": run,
        "producer_run_version": 1,
        "responsibility_id": responsibility,
        "accepted_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "retention_policy_ref": "retention:test",
        "reviewed_payload": {
            "kind": "responsibility",
            "schema_version": 3,
            "schedule": {
                "starts_at": starts.isoformat(),
                "ends_at": ends.isoformat(),
                "recurrence_seconds": 3600,
                "restart_mode": "latest_only",
            },
        },
    }
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_accepted_responsibility_snapshots(tenant_id,snapshot_id,"
            "responsibility_id,store_id,accepted_by,command_receipt_id,intent_id,draft_version,"
            "item_index,source_message_tombstone_id,review_hash,initial_decision_id,"
            "producer_run_id,producer_run_version,payload,accepted_at,expires_at,"
            "retention_policy_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,1,0,%s,%s,%s,%s,1,%s,%s,%s,"
            "'retention:test')",
            (
                tenant,
                snapshot,
                responsibility,
                store,
                actor,
                receipt,
                intent,
                tombstone,
                "d" * 64,
                decision,
                run,
                Jsonb(payload),
                now,
                expires,
            ),
        )


#: 운영자 경로. 외래 키를 먼저 끊으면 TRUNCATE가 접수 표 2개만 비우면 된다.
#: 책임 부모 표(`agent_responsibilities`)와 명령 표는 지우지 않는 반환 원천이자 감사 원장이므로
#: 비우지 않는다 (보안 검토 결함 1).
_OPERATOR_STEPS = (
    "ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk",
    "TRUNCATE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots",
)


def _seed_parent_and_command(conn: psycopg.Connection) -> None:
    """보존 대상인 책임 부모 행 1개와 명령 행 1개를 시드한다. 외래 키와 트리거는 건너뛴다."""
    tenant, store, actor = str(uuid4()), str(uuid4()), str(uuid4())
    responsibility, policy, event = str(uuid4()), str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    payload = {
        "responsibility_id": responsibility,
        "scope": {"tenant_id": tenant, "store_id": store},
        "state": "PROPOSED",
        "version": 1,
        "stop_epoch": 0,
        "policy": {
            "policy_ref": f"delegation-policy:{policy}",
            "version": 1,
            "content_hash": "e" * 64,
        },
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
        "acceptance_ref": None,
        "wakeup_ref": None,
        "control_ref": None,
        "completion_ref": None,
    }
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,"
            "version,stop_epoch,policy_id,policy_version,policy_hash,payload,created_at,"
            "updated_at,recorded_by,recorded_by_kind,retention_policy_ref,expires_at) "
            "VALUES (%s,%s,%s,'PROPOSED',1,0,%s,1,%s,%s,%s,%s,%s,'human','retention:test',%s)",
            (
                tenant,
                store,
                responsibility,
                policy,
                "e" * 64,
                Jsonb(payload),
                now,
                now,
                actor,
                now + timedelta(days=30),
            ),
        )
        conn.execute(
            "INSERT INTO agent_responsibility_commands(tenant_id,store_id,principal_kind,"
            "principal_id,operation,idempotency_key,request_hash,responsibility_id,"
            "result_version,event_id,snapshot,expires_at) "
            "VALUES (%s,%s,'human',%s,'create','key-1',%s,%s,1,%s,%s,%s)",
            (
                tenant,
                store,
                actor,
                "f" * 64,
                responsibility,
                event,
                Jsonb(payload),
                now + timedelta(days=30),
            ),
        )


def _preserved_counts(dsn: str) -> tuple[int, int]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        return (
            conn.execute("SELECT count(*) FROM agent_responsibilities").fetchone()[0],
            conn.execute("SELECT count(*) FROM agent_responsibility_commands").fetchone()[0],
        )


def test_the_clean_upgrade_applies_and_removes_everything(pg_migrated) -> None:
    with _scratch_database(before=_NUMBER) as dsn:
        assert _count_present(dsn) == _BEFORE
        _apply(dsn, _NUMBER, _NUMBER)
        assert _count_present(dsn) == _AFTER


@pytest.mark.parametrize(
    ("seed", "table"),
    [
        (_seed_legacy_link, "agent_accepted_responsibility_links"),
        (_seed_legacy_snapshot, "agent_accepted_responsibility_snapshots"),
    ],
    ids=["link-row", "snapshot-row"],
)
def test_a_row_in_either_table_stops_the_drop_and_the_operator_path_then_succeeds(
    pg_migrated, seed, table
) -> None:
    with _scratch_database(before=_BEFORE_UNLINK) as dsn:
        with psycopg.connect(dsn, autocommit=True) as conn:
            seed(conn)
            _seed_parent_and_command(conn)
        assert _preserved_counts(dsn) == (1, 1), "통제: 보존 대상 행이 실제로 시드되었다"
        _apply(dsn, _BEFORE_UNLINK, "0292")
        before = _count_present(dsn)
        assert before == _BEFORE
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refused:
            _apply(dsn, _NUMBER, _NUMBER)
        assert table in str(refused.value)
        assert _count_present(dsn) == before, "거부는 아무것도 지우지 않아야 한다"
        # 운영자 경로: 접수 표 2개를 pg_dump로 보존한 뒤 외래 키를 끊고 두 표만 비운다.
        # 불변 트리거는 TRUNCATE에 발화하지 않는다.
        with psycopg.connect(dsn, autocommit=True) as conn:
            for step in _OPERATOR_STEPS:
                conn.execute(step)
        _apply(dsn, _NUMBER, _NUMBER)
        assert _count_present(dsn) == _AFTER
        # 지우지 않는 반환 원천과 감사 원장은 한 행도 사라지지 않는다.
        assert _preserved_counts(dsn) == (1, 1)


def test_the_migration_runs_through_the_real_runner_twice(pg_migrated) -> None:
    """실제 러너가 0293을 포함한 현재 이력을 적용하고 재실행은 모두 건너뛴다."""
    from scripts.db.migrate_storeos import apply_migrations

    database = "storeos_p71_p8h3_run_" + uuid4().hex[:12]
    with psycopg.connect(_ADMIN_DSN, autocommit=True) as admin:
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            dsn = make_conninfo(_ADMIN_DSN, dbname=database)
            applied, skipped = apply_migrations(dsn)
            expected = [path.name for path in sorted(_MIGRATIONS.glob("*.sql")) if path.is_file()]
            assert _migration().name in expected
            assert skipped == [] and applied == expected
            again_applied, again_skipped = apply_migrations(dsn)
            assert again_applied == [] and again_skipped == applied
            assert _count_present(dsn) == _AFTER
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
