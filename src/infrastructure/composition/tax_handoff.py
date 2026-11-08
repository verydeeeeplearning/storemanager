"""P71-F027 세무 담당자 전달 파일 조립.

자료 읽기 구현과 유스케이스를 이어 붙이는 곳은 여기뿐이다. DB가 설정되지 않으면 `None`을
돌려주고 API는 503으로 닫힌다(다른 재무 서비스와 같은 fail-closed 규칙).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

from src.application.use_cases.tax_handoff import TaxHandoffService
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.interfaces.ports import StoragePort, TaxHandoffPacketRepository
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.composition import config
from src.infrastructure.persistence.tax_handoff_packets import PostgresTaxHandoffPackets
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


def build_tax_handoff_packet_service(
    conn_factory: Callable[[], Any],
    *,
    storage: StoragePort | None,
    clock: Callable[[], datetime] | None = None,
) -> TaxHandoffPacketService:
    now = clock or (lambda: datetime.now(UTC))
    source = PostgresTaxHandoffSource(
        conn_factory, finance=PostgresFinanceService(conn_factory, clock=now)
    )
    repository: TaxHandoffPacketRepository = PostgresTaxHandoffPackets(
        conn_factory, source=source, storage=storage, clock=now
    )
    return TaxHandoffPacketService(repository, clock=now)


def build_default_tax_handoff_packet_service() -> TaxHandoffPacketService | None:
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.composition.parts import build_storage_adapter

    return build_tax_handoff_packet_service(
        lambda: psycopg.connect(dsn), storage=cast(StoragePort | None, build_storage_adapter())
    )


__all__ = [
    "build_default_tax_handoff_service",
    "build_tax_handoff_service",
    "build_tax_handoff_packet_service",
    "build_default_tax_handoff_packet_service",
]
