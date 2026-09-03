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

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any, Protocol

_log = logging.getLogger(__name__)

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


class MigrationTransferFailed(RuntimeError):
    """전송 도중 멈췄다. **거부와 구별한다.**

    🔴 둘을 같은 예외로 두면 호출부가 *"이전하지 않았다"* 를 출력하는데, 전송 중 실패는
    그 문장이 사실인지 아닌지 예외만으로 알 수 없다. 이름과 종료 코드를 갈라 두면 운영자가
    무엇을 확인해야 하는지 문장이 스스로 말한다.
    """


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


#: 대상 연결이 쓰기 권한을 얻는 경로. `assert_target_can_write_everything` 이 **측정해서** 고른다.
TargetAccess = str
BYPASS: TargetAccess = "bypass"
OWNER: TargetAccess = "owner"


def assert_target_can_write_everything(conn: Connection, tables: Sequence[str]) -> TargetAccess:
    """대상 연결이 표 전부에 쓸 수 있는가. 두 경로 중 하나를 **측정해서** 고른다.

    ## 🔴 원본 검사와 같은 함수를 쓰지 않는다 (감사 2026-09-03 · 치명적)

    종전에는 원본과 대상 양쪽에 `assert_can_bypass_rls` 하나를 걸었다. 그런데 Cloud SQL 은
    진짜 superuser 를 주지 않고, `BYPASSRLS` 는 superuser 만 부여할 수 있으므로 대상 역할이
    그것을 갖지 못할 수 있다. 운영 문서는 그때의 대안으로 *"소유자가 `NO FORCE` 로 잠시
    풀고 되돌린다"* 를 적어 두었는데, `NO FORCE` 는 `rolbypassrls` 를 바꾸지 않으므로
    **그 대안을 택해도 같은 단언이 대상을 거부했다.**

    ⚠️ 그 자리에서 운영자가 할 수 있는 일은 단언을 끄는 것뿐이고, 함수가 하나라 끄면
    **원본 쪽 검사가 함께 사라진다.** 원본 쪽 검사가 조용한 손실을 막는 유일한 장치다.
    대상 권한 문제를 풀려는 조치가 원본 손실 방어를 제거하는 모양이었다.

    ## 두 경로

    | 경로 | 조건 | 뜻 |
    |---|---|---|
    | `bypass` | `rolsuper` 또는 `rolbypassrls` | 정책이 아예 적용되지 않는다 |
    | `owner` | 표 **전부**의 소유자 | `FORCE` 를 풀면 소유자는 정책을 지나친다 |

    🔒 `owner` 경로는 `relaxed_force_rls` 안에서만 유효하다. 풀지 않은 채 소유자로 쓰면
    정책이 행을 거르고, 그 결과는 오류가 아니라 빈 결과다. 이 함수는 경로를 고르기만 하고
    푸는 것은 호출부의 `with` 가 한다 — 둘을 한 함수에 넣으면 되돌리는 책임이 흐려진다.
    """
    row = conn.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    if row is None:
        raise MigrationRefused("대상: current_user 를 pg_roles 에서 찾지 못했다")
    if bool(row[0]) or bool(row[1]):
        return BYPASS

    rows = conn.execute(
        "SELECT c.relname, pg_get_userbyid(c.relowner) = current_user "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname = ANY(%s)",
        (list(tables),),
    ).fetchall()
    owned = {str(name) for name, is_owner in rows if bool(is_owner)}
    not_owned = sorted(set(tables) - owned)
    if not_owned:
        raise MigrationRefused(
            f"대상: 이 역할은 RLS 를 우회하지 못하고, 표 {len(not_owned)}개의 소유자도 아니다"
            f"(예: {not_owned[:5]}).\n"
            "  우회 경로(superuser·BYPASSRLS)도 소유자 경로도 열리지 않는다. 표를 만든 역할과\n"
            "  같은 역할로 실행하거나, 대상 인스턴스에서 BYPASSRLS 를 가진 역할을 쓰라."
        )

    # 🔴 소유자 경로에는 조건이 하나 더 있다. `transfer` 가 FK 트리거를 끄려고
    #    `SET session_replication_role = replica` 를 쓰는데, 그 매개변수는 superuser 또는
    #    `SET` 권한을 받은 역할만 바꿀 수 있다(PG15+ `GRANT SET ON PARAMETER`). 여기서 재지
    #    않으면 전송 **첫 줄**에서 *"permission denied to set parameter"* 로 죽는다 — 손실은
    #    없지만(아직 아무 표도 복사하지 않았다) 원인이 권한이라는 것이 메시지에서 보이지 않는다.
    can_set = conn.execute(
        "SELECT has_parameter_privilege(current_user, 'session_replication_role', 'SET')"
    ).fetchone()
    if can_set is None or not bool(can_set[0]):
        raise MigrationRefused(
            "대상: 표 전부의 소유자이지만 `session_replication_role` 을 바꿀 권한이 없다.\n"
            "  FK 트리거를 끄지 못하면 외래키 358개의 순서를 맞춰야 하는데 이 도구는 그렇게\n"
            "  하지 않는다. 다음 중 하나를 하라:\n"
            "    GRANT SET ON PARAMETER session_replication_role TO <이 역할>;   -- PG15+\n"
            "  Cloud SQL 이면 cloudsqlsuperuser 구성원인지 확인하라. 그 역할은 이 매개변수를\n"
            "  바꿀 수 있다(DMS·pglogical 이 같은 경로를 쓴다)."
        )
    return OWNER


def _forced_tables(conn: Connection, tables: Sequence[str]) -> frozenset[str]:
    rows = conn.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relforcerowsecurity AND c.relname = ANY(%s)",
        (list(tables),),
    ).fetchall()
    return frozenset(str(row[0]) for row in rows)


@contextmanager
def relaxed_force_rls(
    conn: Connection, tables: Sequence[str], *, access: TargetAccess
) -> Iterator[None]:
    """`owner` 경로일 때만 `FORCE ROW LEVEL SECURITY` 를 풀고, 나갈 때 되돌린다.

    ## 🔴 되돌림이 빠지면 무엇이 남는가

    `FORCE` 가 풀린 표가 하나라도 남으면, 그 표의 소유자 역할(`storeos-migration-dsn`)이
    테넌트 경계를 넘는 접근을 **영구히** 갖는다. 그리고 그것을 발견하는 센서가 없다.
    운영 문서의 대안 경로에는 이것을 풀고 되돌리는 도구도, 사후 확인도 없었다.

    ## 🔒 왜 트랜잭션 안에서만 쓰는가

    호출부는 대상 연결을 `autocommit=False` 로 연다. `ALTER TABLE … FORCE ROW LEVEL SECURITY`
    는 트랜잭션에 속하므로, 이 블록 안에서 무엇이 실패하든 **커밋되지 않으면 풀림도 함께
    되돌아간다.** 즉 부분 복원은 원리적으로 남을 수 없다. 그럼에도 성공 경로에서는
    되돌린 뒤 **다시 세어 확인한다** — 트랜잭션이 지켜 주는 것과 코드가 확인하는 것을
    둘 다 둔다.

    ⚠️ `bypass` 경로에서는 아무것도 하지 않는다. 우회하는 역할에는 `FORCE` 가 의미가 없고,
    괜히 풀었다 되돌리면 그 사이에 실패했을 때 진단이 어려워진다.
    """
    if access == BYPASS:
        yield
        return
    if access != OWNER:
        raise ValueError(f"알 수 없는 접근 경로 {access!r}")

    forced = _forced_tables(conn, tables)
    _log.info("FORCE ROW LEVEL SECURITY 를 잠시 푼다: 표 %d개", len(forced))
    for table in sorted(forced):
        conn.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')

    def restore() -> None:
        for table in sorted(forced):
            conn.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')

    try:
        yield
    except BaseException:
        # 🔴 원인 예외를 지킨다. 복원 실패는 경고로 남기고, 트랜잭션 롤백이 나머지를 맡는다.
        try:
            restore()
        except Exception as restore_error:  # noqa: BLE001 - 원인 예외를 지키는 것이 우선이다
            _log.warning(
                "FORCE RLS 를 되돌리지 못했다: %s: %s. 커밋하지 않으면 롤백이 되돌린다",
                type(restore_error).__name__,
                restore_error,
            )
        raise
    else:
        restore()
        after = _forced_tables(conn, tables)
        if after != forced:
            raise MigrationRefused(
                "FORCE ROW LEVEL SECURITY 복원이 불완전하다: "
                f"풀기 전 {len(forced)}개, 되돌린 뒤 {len(after)}개. "
                f"빠진 표: {sorted(forced - after)[:10]}\n"
                "  커밋하지 말라. 롤백하면 풀기 전 상태로 돌아간다."
            )
        _log.info("FORCE ROW LEVEL SECURITY 를 되돌렸다: 표 %d개 확인", len(after))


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


#: 한 열의 대조 단위. 이름만으로는 BINARY COPY 를 지킬 수 없다.
ColumnShape = tuple[str, str, int, bool]


def _columns(conn: Connection, table: str) -> tuple[ColumnShape, ...]:
    """열의 이름·자료형·수식자·NOT NULL 을 순서대로 읽는다.

    🔴 **`information_schema.columns` 를 쓰지 않는다.** 그 뷰는 현재 역할이 **어떤 권한이라도
    가진 열만** 보여 준다. 그런데 `BYPASSRLS` 는 역할 속성이지 권한이 아니라서 SELECT 를
    주지 않는다. 즉 `assert_can_bypass_rls` 를 통과한 역할이 어떤 표의 열을 0개로 볼 수
    있고, 양쪽이 함께 비면 `src_cols != dst_cols` 가 거짓이 되어 그 표는 **아무 열도
    대조하지 않은 채** 통과한다. 빈 기준이 '전부 통과'로 읽히는 자리다.

    ⚠️ 같은 모듈의 `real_tables` 는 권한으로 걸러지지 않는 `pg_tables` 를 쓴다. 두 조회가
    서로 다른 가시성을 보고 있었다는 점이 이 결함의 뿌리다. 여기서도 카탈로그를 직접 읽어
    가시성을 맞춘다.

    🔒 **자료형까지 읽는 이유**는 BINARY COPY 다. 바이너리 COPY 는 스칼라 열에 자료형 표지를
    싣지 않고 받는 쪽이 자기 열의 자료형으로 해석한다. 따라서 폭이 같은 자료형끼리의 교체는
    오류를 내지 않고 **값만 바뀐다**: `timestamp` ↔ `timestamptz`(둘 다 8바이트),
    `int8` ↔ `float8`, `int4` ↔ `date`(둘 다 4바이트). 이름과 순서만 보는 것은 필요조건이지
    충분조건이 아니었다.
    """
    rows = conn.execute(
        "SELECT a.attname, a.atttypid::regtype::text, a.atttypmod, a.attnotnull "
        "FROM pg_attribute a "
        "JOIN pg_class c ON c.oid = a.attrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = %s "
        "AND a.attnum > 0 AND NOT a.attisdropped "
        "ORDER BY a.attnum",
        (table,),
    ).fetchall()
    return tuple((row[0], row[1], row[2], bool(row[3])) for row in rows)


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
        # 🔴 `pg_tables` 가 나열한 표인데 열이 0개로 보이면 조회가 무언가에 걸린 것이다.
        #    그것을 '같다' 로 읽으면 대조가 공허하게 통과한다.
        if not src_cols or not dst_cols:
            raise MigrationRefused(
                f"{table} 의 열을 읽지 못했다 (원본 {len(src_cols)}개 · 대상 {len(dst_cols)}개).\n"
                "  표는 존재하는데 열이 0개로 보인다. 권한이나 검색 경로를 확인하라.\n"
                "  이것을 '같다' 로 읽으면 그 표는 아무것도 대조하지 않은 채 통과한다."
            )
        if src_cols != dst_cols:
            differing = [
                f"    {s[0] if s else '(없음)'}: {s[1:] if s else '-'} ≠ {d[1:] if d else '-'}"
                for s, d in zip_longest(src_cols, dst_cols)
                if s != d
            ]
            raise MigrationRefused(
                f"{table} 의 열이 다르다:\n" + "\n".join(differing[:10]) + "\n"
                "  이름·순서·자료형 중 하나라도 어긋나면 BINARY COPY 가 값을 조용히 바꾼다.\n"
                "  폭이 같은 자료형끼리는 오류조차 나지 않는다(timestamp↔timestamptz 등)."
            )
    return shared


def assert_source_is_not_empty(tables: Sequence[str], counts: dict[str, int]) -> None:
    """🔴 **원본에 옮길 것이 있는지 묻는 단언.** 이것이 없어서 침묵이 성공으로 읽혔다.

    ## 무엇이 일어났나

    `real_tables(source)` 가 빈 튜플을 돌려주면 이 모듈의 방어가 **차례로 공허하게** 통과한다.
    `missing = []` 이라 거부가 없고, `shared = ()` 이라 `before = {}` 가 되며,
    `assert_target_is_empty({})` 는 막을 것이 없어 통과하고, `transfer(..., ())` 는 반복을
    0회 하며, `verify({}, {})` 는 어긋난 것이 없어 통과한다. 그리고 *"표마다 행 수를 견줬고
    전부 일치한다"* 를 출력하며 0으로 끝난다.

    ⚠️ **그 결과가 이 모듈이 막으려던 것과 정확히 같다** — 0행을 옮기고 성공을 보고한다.
    이 모듈의 방어는 전부 *"역할이 RLS 를 우회하는가"* 를 향해 있었고, 그 단언들은 빈
    데이터베이스에서도 통과한다.

    ## 이 상태를 만드는 입력

    첫째, 원본 DSN 의 데이터베이스 이름이 틀린 경우다. 둘째, Supabase 브랜치나 복원본을
    가리킨 경우다. 셋째로 가장 위험한 것은 **대상 DSN 을 원본 칸에도 붙여넣었고 대상이 아직
    비어 있는 경우**다.
    """
    if not tables:
        raise MigrationRefused(
            "원본에서 옮길 표를 하나도 찾지 못했다.\n"
            "  DSN 이 다른 데이터베이스를 가리키고 있을 가능성이 높다. 특히 원본과 대상에\n"
            "  같은 DSN 을 넣지 않았는지 확인하라. 이대로 진행하면 0행을 옮기고 성공을\n"
            "  보고하며, 그 뒤 레거시 정리가 원본을 지운다."
        )
    total = sum(counts.values())
    if total == 0:
        raise MigrationRefused(
            f"원본에 표는 {len(tables)}개 있으나 행이 하나도 없다.\n"
            "  빈 원본을 옮기면 '전부 일치'로 성공하지만 옮겨진 것은 없다.\n"
            "  정말로 빈 데이터베이스를 이전하려는 것이 맞는지 사람이 확인해야 한다."
        )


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
        # 🔴 **복원문이 원인 예외를 덮지 않게 한다.** 가장 흔한 실패는 전송 도중 연결이
        #    끊기는 것인데, 그러면 이 줄이 이미 끊긴 연결에 실행되어 `finally` 안에서 새
        #    `OperationalError` 가 난다. 그 새 예외가 전파되고 진짜 원인은 `__context__` 로
        #    밀려나며, 호출부는 *"연결이 이미 닫혔다"* 만 출력한다.
        #
        # ⚠️ 삼키는 것이 안전한 이유: 복원에 실패했다는 것은 그 연결이 더 이상 쓸 수 없다는
        #    뜻이고, 죽은 연결에는 뒤이은 쓰기가 없다. 살아 있는데 실패하는 경우를 위해
        #    경고는 남긴다.
        try:
            conn.execute("SET session_replication_role = DEFAULT")
        except Exception as restore_error:  # noqa: BLE001 - 원인 예외를 지키는 것이 우선이다
            _log.warning(
                "FK 트리거를 되돌리지 못했다: %s: %s. 이 연결을 더 쓰지 말라",
                type(restore_error).__name__,
                restore_error,
            )


def transfer(source: Connection, target: Connection, tables: Sequence[str]) -> None:
    """표마다 COPY 로 흘려보낸다. 디스크를 거치지 않는다.

    ⚠️ **표 이름을 붙여 다시 던진다.** 종전에는 173개 중 어디에서 죽었는지 남는 기록이
    없었다. 진행 상황도 출력하지 않아 운영자가 어디까지 갔는지 알 방법이 없었다.
    """
    with _triggers_disabled(target):
        for index, table in enumerate(tables, start=1):
            try:
                with (
                    source.cursor().copy(f'COPY "{table}" TO STDOUT (FORMAT BINARY)') as reader,
                    target.cursor().copy(f'COPY "{table}" FROM STDIN (FORMAT BINARY)') as writer,
                ):
                    for chunk in reader:
                        writer.write(chunk)
            except Exception as exc:
                raise MigrationTransferFailed(
                    f"{index}/{len(tables)} 번째 표 {table!r} 에서 멈췄다: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            _log.info("옮겼다 %d/%d %s", index, len(tables), table)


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
