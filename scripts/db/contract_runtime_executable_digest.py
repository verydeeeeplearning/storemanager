"""Activate the post-drain executable-digest database contract."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db.migrate_storeos import apply_migrations  # noqa: E402
from src.infrastructure.app_env import is_prod  # noqa: E402

CONTRACTS_DIR = ROOT / "src/infrastructure/persistence/contracts"

#: 🔴 **디렉터리를 통째로 적용한다** (PLAN_54 C3 Phase 2). 예전에는 파일 하나(`0048`)를
#:   상수로 박아 뒀는데, 그러면 새 contract 파일을 만들어도 **프로덕션에서 영영 적용되지
#:   않는다** — 그리고 그 부재는 오류가 아니라 침묵이다(테스트 fixture 는 디렉터리를 통째로
#:   적용하므로 로컬은 초록인 채로 남는다). 이 레포가 여러 번 겪은 "읽는 곳은 있는데 쓰는
#:   곳이 없다" 의 배포판이다.
#: 🔒 정렬 순서로 적용한다 — cutover 는 앞 파일이 만든 상태를 전제한다.
CONTRACT_FILES: tuple[Path, ...] = tuple(sorted(CONTRACTS_DIR.glob("*.sql")))


def contract_dsn(env: Mapping[str, str] = os.environ) -> str:
    if not is_prod(env):
        raise RuntimeError("runtime executable digest contract is production-only")
    if env.get("STOREOS_PRODUCTION_RUNTIME_DIGEST_CONTRACT") != "1":
        raise RuntimeError("set STOREOS_PRODUCTION_RUNTIME_DIGEST_CONTRACT=1 after drain")
    dsn = env.get("STOREOS_MIGRATION_DSN")
    if not dsn:
        raise RuntimeError("STOREOS_MIGRATION_DSN is required for contract migration")
    return dsn


def run_contract(env: Mapping[str, str] = os.environ) -> tuple[list[str], list[str]]:
    if not CONTRACT_FILES:
        raise RuntimeError(f"no contract files found in {CONTRACTS_DIR}")
    return apply_migrations(contract_dsn(env), CONTRACT_FILES)


def main() -> None:
    applied, skipped = run_contract()
    print(f"runtime digest contract: applied={len(applied)} skipped={len(skipped)}")


if __name__ == "__main__":
    main()
