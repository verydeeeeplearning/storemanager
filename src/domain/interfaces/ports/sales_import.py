"""P71-F050/F051 매출 파일 가져오기 저장소 포트.

권한 판정(역할, 매장 범위, 유료 기능)은 저장소 구현이 같은 트랜잭션 안에서 한다. 이 포트를
쓰는 유스케이스는 권한을 다시 판단하지 않고 `PermissionDenied`를 그대로 전달한다.

`ports/__init__.py`에서 다시 내보내지 않는다. 필요한 곳에서 이 모듈을 직접 import한다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from src.domain.value_objects.sales_import import ImportPreview

#: 가져오기 행의 최종 상태.
ROW_APPLIED = "applied"
ROW_SKIPPED_EXISTING = "skipped_existing"
ROW_INVALID = "invalid"


@dataclass(frozen=True)
class SalesImportActor:
    tenant_id: str
    actor_id: str
    role: str
    store_id: str | None = None


@dataclass(frozen=True)
class ExistingSalesState:
    """파일 행이 이미 `sales`에 있는지, 같은 날짜·메뉴를 다른 원천이 이미 갖는지."""

    existing_keys: frozenset[str]
    other_source_pairs: frozenset[tuple[str, str]]


@dataclass(frozen=True)
class BatchToCommit:
    batch_id: str
    preview: ImportPreview
    original_bytes: bytes
    accepted_invalid_rows: bool
    committed_at: datetime


@dataclass(frozen=True)
class BatchSummary:
    batch_id: str
    store_id: str
    source_label: str
    format_key: str
    format_status: str
    basis: str
    file_sha256: str
    byte_size: int
    encoding: str
    identity_basis: str
    row_total: int
    row_applied: int
    row_skipped_existing: int
    row_invalid: int
    accepted_invalid_rows: bool
    created_by: str
    created_at: datetime
    deduplicated: bool = False


@dataclass(frozen=True)
class BatchRowView:
    row_no: int
    business_date: str | None
    menu_id: str | None
    units_sold: int | None
    amount_krw: int | None
    status: str
    error_codes: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class BatchDetail:
    summary: BatchSummary
    rows: tuple[BatchRowView, ...]


class SalesImportStore(Protocol):
    def lookup_existing(
        self,
        actor: SalesImportActor,
        *,
        store_id: str,
        keys: Sequence[str],
        pairs: Sequence[tuple[str, str]],
    ) -> ExistingSalesState: ...

    def find_batch(
        self, actor: SalesImportActor, *, store_id: str, file_sha256: str, label_key: str
    ) -> BatchSummary | None: ...

    def commit_batch(
        self, actor: SalesImportActor, *, store_id: str, batch: BatchToCommit
    ) -> BatchSummary:
        """한 트랜잭션에서 배치, 원본, 행, `sales`를 기록한다.

        같은 파일·원천이면 새로 쓰지 않고 기존 배치를 돌려준다.
        """
        ...

    def list_batches(
        self, actor: SalesImportActor, *, store_id: str, limit: int
    ) -> list[BatchSummary]: ...

    def get_batch(self, actor: SalesImportActor, *, batch_id: str) -> BatchDetail | None: ...

    def sales_rows_for_range(
        self, actor: SalesImportActor, *, store_id: str, date_from: date, date_to: date
    ) -> list[Mapping[str, Any]]: ...
