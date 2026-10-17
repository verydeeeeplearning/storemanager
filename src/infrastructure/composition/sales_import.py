"""P71-F050/F051 매출 파일 가져오기 조립.

저장소 구현과 유스케이스를 이어 붙이는 곳은 여기뿐이다. DB가 설정되지 않으면 `None`을 돌려주고
API는 503으로 닫힌다(다른 재무 서비스와 같은 fail-closed 규칙).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from src.application.use_cases.sales_import import SalesImportService
from src.infrastructure.composition import config
from src.infrastructure.persistence.sales_import_repository import PostgresSalesImportStore


def build_sales_import_service(
    conn_factory: Callable[[], Any], *, clock: Callable[[], datetime] | None = None
) -> SalesImportService:
    return SalesImportService(
        PostgresSalesImportStore(conn_factory), clock=clock or (lambda: datetime.now(UTC))
    )


def build_default_sales_import_service() -> SalesImportService | None:
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    return build_sales_import_service(lambda: psycopg.connect(dsn))


__all__ = ["build_default_sales_import_service", "build_sales_import_service"]
