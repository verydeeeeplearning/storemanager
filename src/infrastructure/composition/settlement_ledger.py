"""P71-F024 정산 예정·입금 원장 조립.

저장소 구현과 유스케이스를 이어 붙이는 곳은 여기뿐이다. DB가 설정되지 않으면 `None`을 돌려주고
API는 503으로 닫힌다(다른 재무 서비스와 같은 fail-closed 규칙).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from src.application.use_cases.settlement_ledger import SettlementLedgerService
from src.infrastructure.composition import config
from src.infrastructure.persistence.settlement_ledger_repository import (
    PostgresSettlementLedgerStore,
)


def build_settlement_ledger_service(
    conn_factory: Callable[[], Any], *, clock: Callable[[], datetime] | None = None
) -> SettlementLedgerService:
    return SettlementLedgerService(
        PostgresSettlementLedgerStore(conn_factory), clock=clock or (lambda: datetime.now(UTC))
    )


def build_default_settlement_ledger_service() -> SettlementLedgerService | None:
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    return build_settlement_ledger_service(lambda: psycopg.connect(dsn))


__all__ = ["build_default_settlement_ledger_service", "build_settlement_ledger_service"]
