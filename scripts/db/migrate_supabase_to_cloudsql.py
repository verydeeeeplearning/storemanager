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
    assert_can_bypass_rls,
    assert_schemas_match,
    assert_target_is_empty,
    sync_sequences,
    table_counts,
    transfer,
    verify,
)


def run(*, source_dsn: str, target_dsn: str, dry_run: bool) -> int:
    with (
        psycopg.connect(source_dsn, autocommit=True) as source,
        psycopg.connect(target_dsn, autocommit=True) as target,
    ):
        # 🔴 순서가 계약이다. 권한을 먼저 본다. 뒤로 미루면 그 사이의 읽기가 이미
        #    RLS 로 걸러진 뒤이고, 걸러진 결과는 정상 결과와 구별되지 않는다.
        assert_can_bypass_rls(source, label="원본")
        assert_can_bypass_rls(target, label="대상")

        tables = assert_schemas_match(source, target)
        before = table_counts(source, tables)
        target_before = table_counts(target, tables)
        assert_target_is_empty(target_before)

        total = sum(before.values())
        non_empty = sum(1 for n in before.values() if n > 0)
        print(f"표 {len(tables)}개 · 행 {total}개 · 내용이 있는 표 {non_empty}개")

        if dry_run:
            print("--dry-run 이므로 여기서 멈춘다. 아무것도 쓰지 않았다.")
            return 0

        transfer(source, target, tables)
        moved_sequences = sync_sequences(source, target)
        deltas = verify(before, table_counts(target, tables))

    carried = sum(d.target for d in deltas)
    print(f"옮겼다: 행 {carried}개 · 시퀀스 {len(moved_sequences)}개")
    print("표마다 행 수를 견줬고 전부 일치한다.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Supabase → Cloud SQL 데이터 이전")
    parser.add_argument("--source", required=True, help="원본 DSN (RLS 우회 역할)")
    parser.add_argument("--target", required=True, help="대상 DSN (RLS 우회 역할)")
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
    except psycopg.Error as exc:
        print(f"데이터베이스 오류로 멈췄다: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
