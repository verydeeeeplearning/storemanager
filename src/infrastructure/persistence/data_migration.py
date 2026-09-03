"""Supabase 에서 Cloud SQL 로 데이터를 옮긴다 (PLAN_62 Phase 7).

## 🔴 이 이전에서 가장 위험한 것은 실패가 아니라 조용한 손실이다

이 스키마의 표 **173개가 전부** `FORCE ROW LEVEL SECURITY` 다(실측 2026-09-03). FORCE 는
표 소유자에게도 정책을 적용한다는 뜻이므로, RLS 를 우회하지 못하는 역할로 읽으면 정책이
행을 걸러 낸다. 그때 읽기는 **오류가 아니라 빈 결과**로 끝나고, 옮기는 쪽은 성공을
보고하며, 손실은 서비스를 열고 나서야 드러난다.

🔒 그래서 이 모듈의 첫 번째 단언은 옮기는 일과 무관하다. *"이 역할이 RLS 를 우회하는가"*
를 먼저 묻고, 아니면 **아무것도 하지 않고 죽는다.**

## 🔴 왜 `pg_dump` 를 부르지 않는가

계획서는 `pg_dump`/`pg_restore` 라고 적었다. 그런데 이 이전에서 확인해야 하는 것은
*"명령이 0으로 끝났는가"* 가 아니라 **표마다 몇 행이 건너갔는가**다. 외부 명령을 감싸면
그 수를 표 단위로 되읽어야 하는데, 그럴 바에는 옮기는 경로 자체를 표 단위로 두는 편이
검증이 짧다. 그리고 그렇게 하면 이 스크립트를 **로컬 두 DB 로 끝까지 실행해 볼 수 있다**.
대역만으로는 "돈다" 를 말할 수 없다.

⚠️ 대신 `pg_dump` 가 공짜로 해 주던 것을 직접 해야 한다. 이 모듈이 그것을 다룬다:

| `pg_dump` 가 하던 일 | 여기서 하는 일 |
|---|---|
| 외래키 순서 정렬 | `session_replication_role = replica` 로 트리거를 끈다(FK 358개) |
| 시퀀스 `setval` | `sync_sequences` 가 옮긴다. 빠뜨리면 다음 삽입이 PK 충돌로 죽는다 |
| 열 순서 일치 | `assert_schemas_match` 가 이름과 **순서**까지 본다(BINARY COPY 전제) |

## ⚠️ 덤프를 디스크에 쓰지 않는다

내용이 실 사용자 데이터다. 파일로 떨어뜨리면 그 파일의 수명과 권한을 따로 관리해야 하고,
관리하지 않으면 `.env.bak.20260815` 과 같은 사고가 반복된다. 여기서는 두 연결 사이로
바로 흘린다.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

#: 옮기지 않는 표. 값은 옮기지 않는 이유다.
#:
#: 🔒 이유 없이 목록에 넣지 않는다. 이유가 없으면 다음 사람이 그것을 실수로 읽고 지운다.
SKIPPED_TABLES: dict[str, str] = {
    # LangGraph 가 자기 setup 으로 만드는 표다. 진행 중인 run 의 중간 상태이므로 옮기면
    # 대상 환경에서 이어서 돌 수 없는 체크포인트가 살아난다. 첫 배포에는 진행 중인 run 이
    # 없어야 하고, 있다면 그것을 먼저 정리하는 것이 옳다.
    "checkpoints": "LangGraph 체크포인터가 소유한다. 진행 중 run 의 중간 상태다",
    "checkpoint_blobs": "위와 같다",
    "checkpoint_writes": "위와 같다",
    "checkpoint_migrations": "LangGraph 가 자기 스키마 판을 적는다",
}


class Connection(Protocol):
    """psycopg 연결 중 이 모듈이 쓰는 표면만 좁게 적는다."""

    def execute(self, query: str, params: Sequence[Any] | None = ..., /) -> Any: ...
    def cursor(self) -> Any: ...


class MigrationRefused(RuntimeError):
    """옮기지 않고 멈춘다. 부분 이전보다 아무것도 안 한 상태가 낫다."""


@dataclass(frozen=True)
class TableDelta:
    table: str
    source: int
    target: int

    @property
    def matched(self) -> bool:
        return self.source == self.target


def assert_can_bypass_rls(conn: Connection, *, label: str) -> None:
    """🔴 **이 단언이 이 모듈의 존재 이유다.**

    표 173개가 전부 FORCE RLS 이므로, 우회하지 못하는 역할로 읽으면 정책이 행을 걸러
    낸다. 그 결과는 오류가 아니라 **빈 결과**이고, 옮기는 쪽은 성공을 보고한다.

    ⚠️ `rolsuper` 만 보면 안 된다. Cloud SQL 의 `cloudsqlsuperuser` 는 `rolsuper` 가
    아니면서 `rolbypassrls` 를 가질 수 있다. 둘 중 하나면 통과시킨다.
    """
    row = conn.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    if row is None:
        raise MigrationRefused(f"{label}: current_user 를 pg_roles 에서 찾지 못했다")
    is_super, bypasses = bool(row[0]), bool(row[1])
    if not (is_super or bypasses):
        raise MigrationRefused(
            f"{label}: 이 역할은 RLS 를 우회하지 못한다(super={is_super}, bypassrls={bypasses}).\n"
            "  이 스키마는 표 전부가 FORCE ROW LEVEL SECURITY 라, 이대로 읽으면 정책이\n"
            "  행을 걸러 내고 **빈 결과가 성공처럼** 보인다. 손실은 서비스를 연 뒤에 드러난다.\n"
            "  superuser 또는 BYPASSRLS 를 가진 역할로 다시 실행하라."
        )


def real_tables(conn: Connection) -> tuple[str, ...]:
    """옮길 표 목록. 건너뛰기로 등재된 것과 라이브러리가 만든 것은 뺀다."""
    rows = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' "
        # LightRAG 는 라이브러리가 런타임에 만든다. 기계마다 있고 없고가 갈리므로
        # 목록에 넣으면 이전이 환경에 따라 달라진다.
        "AND tablename NOT LIKE 'lightrag[_]%' ORDER BY tablename"
    ).fetchall()
    names = [row[0] for row in rows]
    return tuple(name for name in names if name not in SKIPPED_TABLES)


def _columns(conn: Connection, table: str) -> tuple[str, ...]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",
        (table,),
    ).fetchall()
    return tuple(row[0] for row in rows)


def assert_schemas_match(source: Connection, target: Connection) -> tuple[str, ...]:
    """두 쪽의 표와 **열 순서**가 같은지 본다.

    🔒 순서까지 보는 이유는 BINARY COPY 가 열 순서에 의존하기 때문이다. 이름만 같고
    순서가 다르면 형이 맞는 열끼리 조용히 뒤바뀐다. 그 손상은 오류를 내지 않는다.
    """
    src_tables, dst_tables = set(real_tables(source)), set(real_tables(target))
    missing = sorted(src_tables - dst_tables)
    if missing:
        raise MigrationRefused(
            f"대상에 없는 표가 있다: {missing}\n"
            "  대상 DB 에 마이그레이션을 먼저 적용하라. 표가 없으면 그 표의 데이터는\n"
            "  통째로 사라지고, 이전은 나머지만 옮기고 성공을 보고한다."
        )

    shared = tuple(sorted(src_tables & dst_tables))
    for table in shared:
        src_cols, dst_cols = _columns(source, table), _columns(target, table)
        if src_cols != dst_cols:
            raise MigrationRefused(
                f"{table} 의 열이 다르다.\n  원본: {src_cols}\n  대상: {dst_cols}\n"
                "  이름이 같아도 순서가 다르면 형이 맞는 열끼리 조용히 뒤바뀐다."
            )
    return shared


def table_counts(conn: Connection, tables: Sequence[str]) -> dict[str, int]:
    """표마다 행 수를 센다.

    ⚠️ `pg_class.reltuples` 를 쓰지 않는다. 그것은 통계이지 사실이 아니라, 이전 검증의
    근거로 쓰면 **틀린 수를 맞다고 보고**할 수 있다.
    """
    counts: dict[str, int] = {}
    for table in tables:
        row = conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()
        counts[table] = int(row[0]) if row else 0
    return counts


def assert_target_is_empty(counts: dict[str, int]) -> None:
    """🔒 비어 있지 않은 대상에 덮어쓰지 않는다.

    ⚠️ 두 번 실행하면 행이 두 배가 되거나 PK 충돌로 중간에 죽는다. 후자는 **부분 이전**
    상태를 남기는데, 그 상태는 성공도 실패도 아니라 진단하기 가장 어렵다.
    """
    occupied = {table: n for table, n in counts.items() if n > 0}
    if occupied:
        raise MigrationRefused(
            f"대상이 비어 있지 않다: {sorted(occupied)[:10]} (총 {len(occupied)}개 표)\n"
            "  이미 옮겼다면 다시 옮길 것이 없다. 정말로 덮어써야 한다면 대상을 비운 뒤\n"
            "  실행하라. 부분 이전 상태는 성공도 실패도 아니라 진단이 가장 어렵다."
        )


@contextmanager
def _triggers_disabled(conn: Connection) -> Iterator[None]:
    """FK 트리거를 끈 채로 옮긴다. 외래키가 358개라 순서를 맞추는 것보다 안전하다.

    🔴 `finally` 로 반드시 되돌린다. 되돌리지 못하면 그 연결 뒤의 모든 쓰기가 FK 검사
    없이 들어간다.
    """
    conn.execute("SET session_replication_role = replica")
    try:
        yield
    finally:
        conn.execute("SET session_replication_role = DEFAULT")


def transfer(source: Connection, target: Connection, tables: Sequence[str]) -> None:
    """표마다 COPY 로 흘려보낸다. 디스크를 거치지 않는다."""
    with _triggers_disabled(target):
        for table in tables:
            with (
                source.cursor().copy(f'COPY "{table}" TO STDOUT (FORMAT BINARY)') as reader,
                target.cursor().copy(f'COPY "{table}" FROM STDIN (FORMAT BINARY)') as writer,
            ):
                for chunk in reader:
                    writer.write(chunk)


def sync_sequences(source: Connection, target: Connection) -> tuple[str, ...]:
    """시퀀스의 현재 값을 옮긴다.

    🔴 빠뜨리면 대상의 시퀀스가 1부터 시작해 **다음 삽입이 PK 충돌로 죽는다.** 그 죽음은
    이전 직후가 아니라 첫 쓰기 요청에서 일어나므로, 이전은 성공한 것처럼 보인다.
    """
    rows = source.execute(
        "SELECT schemaname, sequencename FROM pg_sequences WHERE schemaname='public'"
    ).fetchall()
    moved: list[str] = []
    for schema, name in rows:
        current = source.execute(
            f'SELECT last_value, is_called FROM "{schema}"."{name}"'
        ).fetchone()
        if current is None:
            continue
        last_value, is_called = current
        target.execute(
            "SELECT setval(%s, %s, %s)", (f'"{schema}"."{name}"', int(last_value), bool(is_called))
        )
        moved.append(name)
    return tuple(moved)


def verify(source_counts: dict[str, int], target_counts: dict[str, int]) -> tuple[TableDelta, ...]:
    """옮기기 전후의 행 수를 표 단위로 견준다.

    🔴 **명령이 0으로 끝난 것은 배달의 증거가 아니다.** 실패는 반환 뒤 다른 자리에서
    일어날 수 있고, 이 이전에서는 RLS 가 조용히 거른 결과가 정확히 그 모양이다.
    """
    deltas = tuple(
        TableDelta(table, count, target_counts.get(table, 0))
        for table, count in sorted(source_counts.items())
    )
    mismatched = [d for d in deltas if not d.matched]
    if mismatched:
        detail = "\n".join(
            f"  {d.table}: 원본 {d.source} → 대상 {d.target}" for d in mismatched[:20]
        )
        raise MigrationRefused(
            f"행 수가 맞지 않는 표가 {len(mismatched)}개다:\n{detail}\n"
            "  RLS 를 우회하지 못했거나 옮기는 중에 원본이 바뀌었다. 대상을 비우고 다시 하라."
        )
    return deltas
