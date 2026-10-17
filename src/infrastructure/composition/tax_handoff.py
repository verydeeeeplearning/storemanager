"""P71-F027 세무 담당자 전달 파일 조립.

자료 읽기 구현과 유스케이스를 이어 붙이는 곳은 여기뿐이다. DB가 설정되지 않으면 `None`을
돌려주고 API는 503으로 닫힌다(다른 재무 서비스와 같은 fail-closed 규칙).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from src.application.use_cases.tax_handoff import TaxHandoffService
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.composition import config
from src.infrastructure.persistence.tax_handoff_repository import PostgresTaxHandoffSource


def build_tax_handoff_service(
    conn_factory: Callable[[], Any], *, clock: Callable[[], datetime] | None = None
) -> TaxHandoffService:
    now = clock or (lambda: datetime.now(UTC))
    finance = PostgresFinanceService(conn_factory, clock=now)
    return TaxHandoffService(PostgresTaxHandoffSource(conn_factory, finance=finance), clock=now)


def build_default_tax_handoff_service() -> TaxHandoffService | None:
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    return build_tax_handoff_service(lambda: psycopg.connect(dsn))


__all__ = ["build_default_tax_handoff_service", "build_tax_handoff_service"]
