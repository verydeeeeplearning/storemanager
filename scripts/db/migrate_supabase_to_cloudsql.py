"""Supabase 의 데이터를 Cloud SQL 로 옮긴다 (PLAN_62 Phase 7).

## 쓰는 법

먼저 대상 DB 에 마이그레이션을 적용해 둔다. 이 스크립트는 **데이터만** 옮긴다.

    uv run python scripts/db/migrate_supabase_to_cloudsql.py \\
        --source postgresql://USER:PW@SOURCE/postgres \\
        --target postgresql://USER:PW@TARGET/postgres \\
        --dry-run

🔒 `--dry-run` 을 먼저 돌린다. 사전 점검만 하고 아무것도 쓰지 않으므로, 실제 전환 창을
열기 전에 권한과 스키마 일치를 확인할 수 있다. 전환 당일에 처음 알게 되는 것을 줄인다.

## 🔴 두 DSN 모두 RLS 를 우회하는 역할이어야 한다

이 스키마는 표 173개가 **전부** `FORCE ROW LEVEL SECURITY` 다. 우회하지 못하는 역할로
읽으면 정책이 행을 걸러 내고, 그때 읽기는 오류가 아니라 **빈 결과**로 끝난다. 즉 이전이
성공을 보고하면서 데이터가 사라진다. 그래서 이 스크립트는 옮기기 전에 그것부터 확인하고,
아니면 아무것도 하지 않고 죽는다.

## ⚠️ 출력에 연결 문자열을 찍지 않는다

DSN 에는 암호가 들어 있다. 로그로 남으면 그 로그의 수명과 권한을 따로 관리해야 한다.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from src.infrastructure.persistence.data_migration import (  # noqa: E402
    MigrationRefused,
    MigrationTransferFailed,
    assert_can_bypass_rls,
    assert_schemas_match,
    assert_source_is_not_empty,
    assert_target_can_write_everything,
    assert_target_is_empty,
    relaxed_force_rls,
    sync_sequences,
    table_counts,
    transfer,
    verify,
)


def run(*, source_dsn: str, target_dsn: str, dry_run: bool) -> int:
    # 🔴 **대상만 autocommit 을 끈다.** 종전에는 양쪽 다 켜져 있어서 표마다 COPY 가 따로
    #    커밋됐고, 173개 중 90번째에서 실패하면 89개는 적재·1개는 부분 적재·83개는 빈
    #    상태가 남았다. 그 상태는 성공도 실패도 아니라 진단이 가장 어렵고, 되돌리는 도구가
    #    레포에 없다(외래키 358개가 얽혀 TRUNCATE CASCADE 가 필요하다).
    #
    # 🔒 그리고 이것이 `verify` 의 거짓말도 함께 고친다. 종전에는 `verify` 가 커밋 뒤에
    #    돌면서 실패하면 *"이전하지 않았다"* 를 출력했다 — 행은 이미 들어가 있는데.
    #    이제 `verify` 가 던지면 트랜잭션이 통째로 되돌아가므로 그 문장이 사실이 된다.
    #
    # ⚠️ 원본은 autocommit 을 유지한다. 읽기만 하므로 트랜잭션을 열어 둘 이유가 없고,
    #    열어 두면 원본에 오래가는 스냅숏이 잡힌다.
    with (
        psycopg.connect(source_dsn, autocommit=True) as source,
        psycopg.connect(target_dsn, autocommit=False) as target,
    ):
        # 🔴 순서가 계약이다. 원본 권한을 먼저 본다. 뒤로 미루면 그 사이의 읽기가 이미
        #    RLS 로 걸러진 뒤이고, 걸러진 결과는 정상 결과와 구별되지 않는다.
        assert_can_bypass_rls(source, label="원본")

        # 🔴 **대상은 같은 함수로 검사하지 않는다** (감사 2026-09-03). Cloud SQL 은 BYPASSRLS 를
        #    주지 못할 수 있고, 그때의 대안(소유자가 FORCE 를 풀고 쓴다)을 같은 단언이 거부했다.
        #    그 자리에서 단언을 끄면 원본 쪽 방어가 함께 사라진다. 그래서 대상은 두 경로(우회 또는
        #    소유자)를 **측정해서** 고른다. 소유자 검사에는 표 목록이 필요하므로
        #    스키마 대조 뒤에 온다.
        #    스키마 대조는 카탈로그(pg_attribute)만 읽으므로 RLS 의 영향을 받지 않는다.
        tables = assert_schemas_match(source, target)
        access = assert_target_can_write_everything(target, tables)

        before = table_counts(source, tables)
        # 🔴 **원본에 옳길 것이 있는지 여기서 묻는다.** 이 단언이 없을 때, 원본 DSN 이
        #    빈 데이터베이스를 가리키면 아래 방어가 전부 공허하게 통과하고 "전부 일치한다"
        #    를 출력하며 0으로 끝났다. 그 결과는 이 스크립트가 막으려던 것과 같다.
        assert_source_is_not_empty(tables, before)

        # 🔒 소유자 경로에서는 이 블록 안에서만 FORCE 가 풀린다. 대상을 **세는 것**도 안에 둔다 —
        #    풀기 전에 세면 소유자도 정책에 걸려 0 이 나오고, 그 0 은 "비어 있다"로 읽힌다.
        #    대상 연결이 autocommit=False 라 풀림도 트랜잭션 안에 있고, 커밋하지 않으면
        #    함께 되돌아간다.
        with relaxed_force_rls(target, tables, access=access):
            target_before = table_counts(target, tables)
            assert_target_is_empty(target_before)

            total = sum(before.values())
            non_empty = sum(1 for n in before.values() if n > 0)
            print(
                f"표 {len(tables)}개 · 행 {total}개 · 내용이 있는 표 {non_empty}개"
                f" · 대상 경로 {access}"
            )

            if dry_run:
                print("--dry-run 이므로 여기서 멈춘다. 아무것도 쓰지 않았다.")
                return 0

            transfer(source, target, tables)
            moved_sequences = sync_sequences(source, target)
            deltas = verify(before, table_counts(target, tables))
        # 🔒 **여기서 처음 커밋한다.** 위 셋 중 하나라도 던지면 아무것도 남지 않고, FORCE 복원도
        #    `with` 가 나가면서 확인을 마친 뒤다.
        target.commit()

    carried = sum(d.target for d in deltas)
    print(f"옮겼다: 행 {carried}개 · 시퀀스 {len(moved_sequences)}개")
    print("표마다 행 수를 견줬고 전부 일치한다.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Supabase → Cloud SQL 데이터 이전")
    parser.add_argument("--source", required=True, help="원본 DSN (RLS 우회 역할)")
    parser.add_argument(
        "--target", required=True, help="대상 DSN (RLS 우회 역할, 또는 표 전부의 소유자)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="사전 점검만 한다. 권한·스키마·대상 상태를 확인하고 아무것도 쓰지 않는다",
    )
    args = parser.parse_args(argv)

    try:
        return run(source_dsn=args.source, target_dsn=args.target, dry_run=args.dry_run)
    except MigrationRefused as exc:
        # 🔒 거부는 실패가 아니라 **판단**이다. 그래서 traceback 대신 사유를 낸다.
        print(f"이전하지 않았다:\n{exc}", file=sys.stderr)
        return 2
    except MigrationTransferFailed as exc:
        # 🔴 종료 코드를 가른다. 거부(2)와 전송 실패(3)는 운영자가 할 일이 다르다.
        #    대상 트랜잭션은 되돌아갔지만, 원인이 데이터인지 권한인지 연결인지 확인해야 한다.
        print(
            f"전송 중 멈췄다:\n{exc}\n\n"
            "  대상 트랜잭션은 되돌아갔으므로 대상은 비어 있다. 다시 실행해도 안전하다.\n"
            "  같은 표에서 다시 멈추면 그 표의 자료형이나 권한을 먼저 본다.",
            file=sys.stderr,
        )
        return 3
    except psycopg.Error as exc:
        # ⚠️ 원인 예외를 함께 낸다. `finally` 의 복원문이 진짜 원인을 덮는 일이 있었다.
        cause = exc.__context__
        detail = f" (원인: {type(cause).__name__}: {cause})" if cause is not None else ""
        print(
            f"데이터베이스 오류로 멈췄다: {type(exc).__name__}: {exc}{detail}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
