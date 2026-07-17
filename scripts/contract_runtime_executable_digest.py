"""Activate the post-drain executable-digest database contract."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.migrate_storeos import apply_migrations  # noqa: E402
from src.infrastructure.app_env import is_prod  # noqa: E402

CONTRACT_FILE = (
    ROOT
    / "src/infrastructure/persistence/contracts/0048_runtime_executable_digest_contract.sql"
)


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
    return apply_migrations(contract_dsn(env), (CONTRACT_FILE,))


def main() -> None:
    applied, skipped = run_contract()
    print(f"runtime digest contract: applied={len(applied)} skipped={len(skipped)}")


if __name__ == "__main__":
    main()
