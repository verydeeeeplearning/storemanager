"""지식 플레인(kp) 마이그레이션 러너 (감사 2026-09-03 · 치명적 §7).

## 🔴 왜 이 파일이 없었는가가 결함이었다

`src/infrastructure/persistence/kp_migrations/` 에 SQL 4개가 있는데 그것을 **프로덕션에서
적용하는 경로가 없었다.** `migrate_storeos.py` 는 주 DB 만 다루고, 로컬 개발은 Docker
initdb 로 우회했다. 즉 지식 플레인 스키마는 손으로 `psql` 을 치지 않으면 운영에 도달하지
못했고, 손으로 치면 어떤 판을 적용했는지 남지 않는다.

## 🔒 `migrate_storeos.py` 와 같은 규율, 다른 데이터베이스

| 같은 것 | 다른 것 |
|---|---|
| 파일명 순서 · sha256 체크섬 · 수정된 이력 거부 | 대상이 GCE 자체 호스팅 Postgres (AGE 때문) |
| 어드바이저리 락으로 동시 실행 차단 | 추적 표가 `kp_meta.schema_migrations` |
| 파일 하나 = 트랜잭션 하나 | AGE 세션 준비(`LOAD 'age'`)를 파일 실행 전에 한다 |

⚠️ **같은 코드를 공유하지 않고 베낀 이유.** `migrate_storeos.py` 는 `production_app_password`
·LAB-01 번들 검증 같은 주 DB 전용 단계가 `run_migrations` 안에 엮여 있다. 그것을 매개변수로
가르면 두 DB 의 규칙이 한 함수에 얽히고, 한쪽을 고칠 때 다른 쪽이 조용히 바뀐다. 40줄을
두 번 쓰는 쪽이 싸다.

## 실행 경로

- 로컬: `KP_MIGRATION_DSN=postgresql://postgres:…@127.0.0.1:5434/kp` 를 주고
  `uv run python scripts/db/migrate_kp.py`
- 운영: `scripts/ops/provision_db_credentials.py kp` 가 IAP 터널 안에서 `apply_migrations` 를
  직접 부른다. Cloud Run Job 으로 돌리려면 `kp-database-url` 을 `KP_MIGRATION_DSN` 으로 마운트한다.
"""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = ROOT / "src" / "infrastructure" / "persistence" / "kp_migrations"

#: `migrate_storeos.py` 의 락과 겹치지 않는 값. 두 DB 가 같은 인스턴스에 있지는 않지만,
#: 같은 값을 쓰면 언젠가 누가 두 러너를 한 DB 에 돌릴 때 서로를 막는다.
MIGRATION_LOCK_ID = 0x4B50_0001  # "KP" 0001

DSN_ENV = "KP_MIGRATION_DSN"


def migration_dsn(env: Mapping[str, str] = os.environ) -> str:
    dsn = env.get(DSN_ENV, "").strip()
    if not dsn:
        raise RuntimeError(
            f"{DSN_ENV} 가 비어 있다. 지식 플레인 DB 의 소유자 DSN 을 넣어라 "
            "(운영: Secret Manager `kp-database-url`)."
        )
    return dsn


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    files = sorted(path for path in directory.glob("*.sql") if path.is_file())
    if not files:
        # 🔴 빈 목록을 "적용할 것 없음" 으로 읽으면 디렉터리 경로가 틀렸을 때 성공으로 끝난다.
        raise RuntimeError(f"{directory} 에 마이그레이션 파일이 없다 — 경로를 확인하라")
    return files


def _prepare_session(conn: Any) -> None:
    """AGE 는 세션마다 `LOAD 'age'` 와 `ag_catalog` search_path 가 필요하다.

    ⚠️ initdb 가 데이터베이스 기본 search_path 를 잡아 두지만(`ALTER DATABASE kp SET`), 그것은
    **새 세션**에만 적용되고 `LOAD` 는 해 주지 않는다. 0001 이 `SET search_path` 를 직접
    하지만 `LOAD` 가 빠지면 `ag_catalog.create_graph` 가 *"function does not exist"* 로 죽는다.
    """
    conn.execute("LOAD 'age'")
    conn.execute("SET search_path = ag_catalog, public")


def apply_migrations(dsn: str, files: Sequence[Path] | None = None) -> tuple[list[str], list[str]]:
    """아직 적용하지 않은 SQL 파일을 순서대로 적용한다. 파일 하나가 트랜잭션 하나다."""
    import psycopg

    applied: list[str] = []
    skipped: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            _prepare_session(conn)
            conn.execute("CREATE SCHEMA IF NOT EXISTS kp_meta")
            conn.execute("REVOKE ALL ON SCHEMA kp_meta FROM PUBLIC")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kp_meta.schema_migrations (
                    filename text PRIMARY KEY,
                    checksum text NOT NULL,
                    applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            for path in files if files is not None else migration_files():
                source = path.read_bytes()
                checksum = hashlib.sha256(source).hexdigest()
                row = conn.execute(
                    "SELECT checksum FROM kp_meta.schema_migrations WHERE filename = %s",
                    (path.name,),
                ).fetchone()
                if row:
                    if row[0] != checksum:
                        # 🔴 적용된 파일이 바뀌었다. 조용히 넘어가면 운영과 레포의 스키마가
                        #    다른 채로 "전부 적용됨" 이 된다.
                        raise RuntimeError(f"적용된 마이그레이션의 내용이 바뀌었다: {path.name}")
                    skipped.append(path.name)
                    continue
                with conn.transaction():
                    conn.execute(source.decode("utf-8"))
                    conn.execute(
                        "INSERT INTO kp_meta.schema_migrations (filename, checksum) "
                        "VALUES (%s, %s)",
                        (path.name, checksum),
                    )
                applied.append(path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))
    return applied, skipped


def installed_extensions(dsn: str) -> frozenset[str]:
    """`vector` 와 `age` 가 실제로 있는지. Cloud SQL 을 가리키면 `age` 가 절대 없다."""
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute("SELECT extname FROM pg_extension").fetchall()
    return frozenset(str(row[0]) for row in rows)


def assert_knowledge_plane_target(dsn: str) -> None:
    """🔴 대상이 정말 지식 플레인인지 **먼저** 확인한다.

    이 러너가 필요해진 이유 중 하나가 `kp-database-url` 이 Cloud SQL 을 가리키고 있었던
    것이다(2026-09-03). Cloud SQL 은 AGE 를 지원하지 않으므로 그 DSN 에는 `age` 확장이 없고,
    0001 은 `ag_catalog.create_graph` 에서 죽는다 — 그런데 그 전에 `kp_meta` 와 일부 표가
    만들어져 **반쯤 적용된 상태**가 남는다. 확장부터 보면 아무것도 쓰기 전에 멈춘다.
    """
    present = installed_extensions(dsn)
    missing = sorted({"vector", "age"} - present)
    if missing:
        raise RuntimeError(
            f"대상에 확장이 없다: {missing}. 이 DSN 은 지식 플레인이 아니다.\n"
            "  Cloud SQL 은 Apache AGE 를 지원하지 않는다. `kp-database-url` 이 GCE 의\n"
            "  storeos-kp-db(10.20.0.2) 를 가리키는지 확인하라."
        )


def main() -> int:
    dsn = migration_dsn()
    assert_knowledge_plane_target(dsn)
    applied, skipped = apply_migrations(dsn)
    print(f"kp migrations: applied={len(applied)} skipped={len(skipped)}")
    for name in applied:
        print(f"  + {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
