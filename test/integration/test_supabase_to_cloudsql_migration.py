"""Supabase 에서 Cloud SQL 로의 데이터 이전 (PLAN_62 Phase 7).

## 🔴 대역으로는 이 이전을 검증할 수 없다

이 이전이 조용히 실패하는 경로는 **RLS 정책이 행을 걸러 내는 것**인데, 그것은 진짜
PostgreSQL 안에서만 일어난다. 그래서 이 파일은 실제 데이터베이스 두 개를 세우고,
`src/infrastructure/persistence/migrations/` 의 실 스키마(표 173개)를 대상에 적용한 뒤
끝까지 옮긴다. 축소판 스키마를 쓰지 않는 이유는 위험이 표의 **개수와 성질**에 있기
때문이다(전부 FORCE RLS · 외래키 358개).

⚠️ 실 스키마 적용은 1.5초다(실측). 축소판을 만들 이유가 없다.

## 🔒 이 파일은 자기 대상 DB 를 스스로 만들고 지운다

공유 테스트 DB 를 대상으로 쓰면 이전이 그것을 채우고, 그 행이 다음 테스트로 샌다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from src.infrastructure.persistence.data_migration import (
    OWNER,
    SKIPPED_TABLES,
    MigrationRefused,
    assert_can_bypass_rls,
    assert_schemas_match,
    assert_target_can_write_everything,
    assert_target_is_empty,
    real_tables,
    relaxed_force_rls,
    sync_sequences,
    table_counts,
    transfer,
    verify,
)

from test.conftest import _ADMIN_DSN, _APP_DSN

pytestmark = pytest.mark.usefixtures("pg_migrated")

# Use the same cluster/database that pg_migrated actually prepares.
# conninfo preserves host, port, SSL and connection options from the explicit test DSNs.
_ADMIN = _ADMIN_DSN
_APP = _APP_DSN
_SOURCE_DB = conninfo_to_dict(_ADMIN)["dbname"]
#: 🔒 이 이름은 이 파일만 쓴다. 공유 DB 를 대상으로 삼으면 이전이 그것을 채운다.
_TARGET_DB = f"storeos_migration_target_{uuid4().hex[:12]}"

_MIGRATIONS = Path("src/infrastructure/persistence/migrations")
_CONTRACTS = Path("src/infrastructure/persistence/contracts")


def _connect(dbname: str, *, dsn: str = _ADMIN) -> Any:
    import psycopg

    return psycopg.connect(make_conninfo(dsn, dbname=dbname), autocommit=True)


@pytest.fixture
def target_db() -> Any:
    """실 스키마가 적용된 빈 대상 DB 를 만들고, 끝나면 지운다."""
    import psycopg

    with psycopg.connect(make_conninfo(_ADMIN, dbname="postgres"), autocommit=True) as maintenance:
        maintenance.execute(f"DROP DATABASE IF EXISTS {_TARGET_DB} WITH (FORCE)")
        maintenance.execute(f"CREATE DATABASE {_TARGET_DB}")
    try:
        with _connect(_TARGET_DB) as conn:
            for sql_file in sorted(_MIGRATIONS.glob("*.sql")):
                conn.execute(sql_file.read_text(encoding="utf-8"))
            for sql_file in sorted(_CONTRACTS.glob("*.sql")):
                conn.execute(sql_file.read_text(encoding="utf-8"))
        yield
    finally:
        with psycopg.connect(
            make_conninfo(_ADMIN, dbname="postgres"), autocommit=True
        ) as maintenance:
            maintenance.execute(f"DROP DATABASE IF EXISTS {_TARGET_DB} WITH (FORCE)")


def _seed(conn: Any, *, tenants: int = 3) -> dict[str, int]:
    """옮길 것을 만든다. 표 둘에 외래키로 이어진 행을 넣는다."""
    planted: dict[str, int] = {"tenants": 0, "stores": 0}
    for index in range(tenants):
        tenant_id = uuid4()
        conn.execute(
            "INSERT INTO tenants (id, name, plan, status) VALUES (%s, %s, %s, %s)",
            (tenant_id, f"이전 시험 {index}", "basic", "active"),
        )
        planted["tenants"] += 1
        conn.execute(
            "INSERT INTO stores (id, tenant_id, name) VALUES (%s, %s, %s)",
            (uuid4(), tenant_id, f"시험 매장 {index}"),
        )
        planted["stores"] += 1
    return planted


# ── 실제로 옮겨지는가 ─────────────────────────────────────────────────────────
def test_the_real_schema_transfers_with_every_row_accounted_for(target_db: None) -> None:
    """🥇 실 스키마(표 173개)를 끝까지 옮기고 표마다 행 수를 견준다."""
    with _connect(_SOURCE_DB) as source, _connect(_TARGET_DB) as target:
        assert_can_bypass_rls(source, label="원본")

        planted = _seed(source)
        tables = assert_schemas_match(source, target)
        assert len(tables) > 150, f"표를 {len(tables)}개밖에 못 찾았다. 스키마 조회가 빗나갔다"
        # 스크립트와 같은 순서다 — 대상은 경로를 측정해서 고른다. 여기서는 superuser 라 bypass 다.
        access = assert_target_can_write_everything(target, tables)

        before = table_counts(source, tables)
        with relaxed_force_rls(target, tables, access=access):
            assert_target_is_empty(table_counts(target, tables))

            transfer(source, target, tables)
            sync_sequences(source, target)

            deltas = verify(before, table_counts(target, tables))
        assert len(deltas) == len(tables)

        # 🥇 양성 대조. 전부 0행이면 위 비교는 공허하게 통과한다.
        moved = {d.table: d.target for d in deltas if d.target > 0}
        for table, count in planted.items():
            assert moved.get(table, 0) >= count, f"{table} 이 옮겨지지 않았다: {moved.get(table)}"


def test_the_checkpoint_tables_are_left_behind(target_db: None) -> None:
    """LangGraph 체크포인터 표는 옮기지 않는다. 진행 중 run 의 중간 상태다."""
    with _connect(_SOURCE_DB) as source:
        assert set(SKIPPED_TABLES) & set(real_tables(source)) == set(), (
            "건너뛰기로 등재한 표가 이전 목록에 들어 있다"
        )
    assert "checkpoints" in SKIPPED_TABLES


def test_sequences_are_carried_over(target_db: None) -> None:
    """🔴 빠뜨리면 대상 시퀀스가 1부터 시작해 **다음 삽입이 PK 충돌로 죽는다.**

    그 죽음은 이전 직후가 아니라 첫 쓰기 요청에서 일어나므로, 이전은 성공한 것처럼 보인다.
    """
    with _connect(_SOURCE_DB) as source, _connect(_TARGET_DB) as target:
        source.execute("SELECT setval('okf_upload_events_id_seq', 4242, true)")
        moved = sync_sequences(source, target)
        assert "okf_upload_events_id_seq" in moved

        row = target.execute("SELECT last_value FROM okf_upload_events_id_seq").fetchone()
        assert row is not None and int(row[0]) == 4242, (
            f"시퀀스가 옮겨지지 않았다: {row}. 다음 삽입이 PK 충돌로 죽는다"
        )


# ── 거부해야 하는 자리 ────────────────────────────────────────────────────────
def test_a_role_that_cannot_bypass_rls_is_refused() -> None:
    """🔴 **이 파일에서 가장 중요한 단언이다.**

    표 173개가 전부 FORCE RLS 이므로 우회하지 못하는 역할로 읽으면 정책이 행을 걸러 낸다.
    그 결과는 오류가 아니라 **빈 결과**이고, 옮기는 쪽은 성공을 보고한다. 그러므로 읽기
    전에 거부해야 한다.
    """
    with _connect(_SOURCE_DB, dsn=_APP) as app_conn:
        with pytest.raises(MigrationRefused) as caught:
            assert_can_bypass_rls(app_conn, label="원본")
        message = str(caught.value)
        assert "RLS" in message and "빈 결과" in message, (
            f"거부 사유가 RLS 를 설명하지 않는다: {message[:120]}"
        )


def test_a_non_empty_target_is_refused(target_db: None) -> None:
    """⚠️ 두 번 실행하면 행이 두 배가 되거나 PK 충돌로 **부분 이전** 상태를 남긴다."""
    with _connect(_TARGET_DB) as target:
        _seed(target, tenants=1)
        with pytest.raises(MigrationRefused) as caught:
            assert_target_is_empty(table_counts(target, ("tenants", "stores")))
        assert "tenants" in str(caught.value)


def test_a_table_missing_from_the_target_is_refused(target_db: None) -> None:
    """대상에 표가 없으면 그 표의 데이터는 통째로 사라지는데 이전은 성공을 보고한다."""
    with _connect(_SOURCE_DB) as source, _connect(_TARGET_DB) as target:
        target.execute("DROP TABLE IF EXISTS stores CASCADE")
        with pytest.raises(MigrationRefused) as caught:
            assert_schemas_match(source, target)
        assert "stores" in str(caught.value)


def test_a_column_order_difference_is_refused(target_db: None) -> None:
    """🔒 BINARY COPY 는 열 순서에 의존한다.

    이름이 같아도 순서가 다르면 형이 맞는 열끼리 조용히 뒤바뀌고, 그 손상은 오류를 내지
    않는다.
    """
    with _connect(_SOURCE_DB) as source, _connect(_TARGET_DB) as target:
        # 열을 지웠다 다시 붙이면 맨 뒤로 가서 순서가 달라진다.
        target.execute("ALTER TABLE tenants DROP COLUMN plan")
        target.execute("ALTER TABLE tenants ADD COLUMN plan text")
        with pytest.raises(MigrationRefused) as caught:
            assert_schemas_match(source, target)
        assert "tenants" in str(caught.value)


def test_a_row_count_mismatch_is_reported_per_table() -> None:
    """🔴 명령이 0으로 끝난 것은 배달의 증거가 아니다."""
    with pytest.raises(MigrationRefused) as caught:
        verify({"tenants": 3, "stores": 3}, {"tenants": 3, "stores": 1})
    message = str(caught.value)
    assert "stores" in message and "tenants" not in message.split("\n", 1)[1]


# ── 소유자 경로 (감사 2026-09-03 · 치명적 #9) ─────────────────────────────────
_OWNER_ROLE = f"storeos_migration_owner_test_{uuid4().hex[:12]}"
_OWNER_DSN = make_conninfo(_ADMIN, user=_OWNER_ROLE, password=_OWNER_ROLE)

_FORCED_COUNT_SQL = (
    "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' AND c.relforcerowsecurity"
)


def test_a_table_owner_without_bypassrls_can_still_migrate_and_force_is_restored(
    target_db: None,
) -> None:
    """🥇 **Cloud SQL 이 놓이는 모양을 실 Postgres 로 잰다.** 우회 권한이 없는 소유자가 옮긴다.

    🔴 종전에는 이 역할이 `assert_can_bypass_rls` 에서 거부됐다. 문서가 적은 대안(소유자가
    `NO FORCE` 로 풀고 쓴다)을 택해도 거부가 같았고, 그 단언을 끄면 원본 쪽 방어가 함께
    사라졌다.

    🔒 세 가지를 한 번에 잰다. 소유자 경로가 열리는가, 행이 실제로 들어가는가(대역이 말할 수
    없는 것), 그리고 커밋 뒤에 FORCE 가 **표 전부**에 되돌아와 있고 소유자가 다시 정책에
    걸리는가.
    """
    import psycopg

    with psycopg.connect(make_conninfo(_ADMIN, dbname="postgres"), autocommit=True) as cluster:
        cluster.execute(f"DROP ROLE IF EXISTS {_OWNER_ROLE}")
        # NOSUPERUSER NOBYPASSRLS 가 요점이다 — Cloud SQL 이 주는 것과 같은 모양이다.
        cluster.execute(
            f"CREATE ROLE {_OWNER_ROLE} LOGIN PASSWORD '{_OWNER_ROLE}' "
            "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
        )
    try:
        with _connect(_TARGET_DB) as admin_target:
            admin_target.execute(f"GRANT CONNECT ON DATABASE {_TARGET_DB} TO {_OWNER_ROLE}")
            admin_target.execute(f"GRANT ALL ON SCHEMA public TO {_OWNER_ROLE}")
            # ⚠️ `REASSIGN OWNED BY postgres` 는 안 된다 — 그 역할이 데이터베이스 자체와
            #    시스템 객체도 소유하므로 *"required by the database system"* 으로 거부된다.
            #    public 의 표와 시퀀스만 하나씩 넘긴다.
            for (relname,) in admin_target.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'r'"
            ).fetchall():
                admin_target.execute(f'ALTER TABLE "{relname}" OWNER TO {_OWNER_ROLE}')
            # 표에 묶인(serial·identity) 시퀀스는 표와 함께 넘어간다. 그 소유자 변경은 거부되므로
            # 아직 postgres 소유로 남은 독립 시퀀스만 따로 넘긴다.
            for (relname,) in admin_target.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'S' "
                "AND pg_get_userbyid(c.relowner) = 'postgres'"
            ).fetchall():
                admin_target.execute(f'ALTER SEQUENCE "{relname}" OWNER TO {_OWNER_ROLE}')
            admin_target.execute(
                f"GRANT SET ON PARAMETER session_replication_role TO {_OWNER_ROLE}"
            )
            forced_before = admin_target.execute(_FORCED_COUNT_SQL).fetchone()[0]
            assert forced_before > 150, f"FORCE RLS 표가 {forced_before}개뿐이다 — 전제가 틀렸다"

        with _connect(_SOURCE_DB) as source:
            assert_can_bypass_rls(source, label="원본")
            planted = _seed(source)

        # 스크립트와 같이 대상은 autocommit=False 다. 풀림이 트랜잭션 안에 있어야 부분 복원이
        # 불가능하다.
        with (
            _connect(_SOURCE_DB) as source,
            psycopg.connect(
                make_conninfo(_OWNER_DSN, dbname=_TARGET_DB), autocommit=False
            ) as target,
        ):
            tables = assert_schemas_match(source, target)
            access = assert_target_can_write_everything(target, tables)
            assert access == OWNER, f"소유자 경로가 아니라 {access} 로 판정했다"

            before = table_counts(source, tables)
            with relaxed_force_rls(target, tables, access=access):
                assert_target_is_empty(table_counts(target, tables))
                transfer(source, target, tables)
                sync_sequences(source, target)
                deltas = verify(before, table_counts(target, tables))
            target.commit()

        moved = {d.table: d.target for d in deltas if d.target > 0}
        for table, count in planted.items():
            assert moved.get(table, 0) >= count, f"{table} 이 옮겨지지 않았다: {moved.get(table)}"

        # 🔴 커밋 뒤에 FORCE 가 표 전부에 되돌아와 있어야 한다. 하나라도 빠지면 그 표는 영구히
        #    열린다.
        with _connect(_TARGET_DB) as admin_target:
            forced_after = admin_target.execute(_FORCED_COUNT_SQL).fetchone()[0]
            assert forced_after == forced_before, (
                f"FORCE RLS 가 되돌아오지 않았다: 전 {forced_before}, 후 {forced_after}"
            )
        # 그리고 소유자가 다시 정책에 걸리는지 — 풀림이 정말 끝났는지 — 를 행으로 확인한다.
        with psycopg.connect(
            make_conninfo(_OWNER_DSN, dbname=_TARGET_DB), autocommit=True
        ) as owner_again:
            visible = owner_again.execute("SELECT count(*) FROM tenants").fetchone()[0]
            assert visible == 0, (
                f"FORCE 가 복원됐는데 소유자가 tenants 를 {visible}행 본다 — 정책이 적용되지 않는다"
            )
    finally:
        with _connect(_TARGET_DB) as admin_target:
            admin_target.execute(f"REASSIGN OWNED BY {_OWNER_ROLE} TO postgres")
            admin_target.execute(f"DROP OWNED BY {_OWNER_ROLE}")
        with psycopg.connect(make_conninfo(_ADMIN, dbname="postgres"), autocommit=True) as cluster:
            cluster.execute(f"DROP ROLE IF EXISTS {_OWNER_ROLE}")
