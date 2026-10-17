"""P71-F050/F051 매출 파일 가져오기와 판매 원천 대사 API.

경로는 모두 `/v1/finance/` 아래에 있어 `F05_MARGIN_GUARD` 플래그가 자동으로 잠근다
(`feature_flags.required_plan40_flag`). 권한과 트랜잭션은 저장소 구현이 판정한다.

- 미리보기(POST .../preview)는 아무것도 쓰지 않는다.
- 확정(POST .../sales-imports)은 미리보기의 `approval_digest`가 있어야 한다.
  새로 만들면 201, 같은 파일을 다시 확정하면 200이고 새 행은 없다.
"""

from __future__ import annotations

import base64
import binascii
import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg.errors import RestrictViolation
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.sales_import import (
    ImportDigestMismatch,
    ImportHasInvalidRows,
    ImportRejected,
    PreviewOutcome,
    SalesImportService,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.sales_import import (
    BatchDetail,
    BatchSummary,
    SalesImportActor,
)
from src.domain.services.sales_source_reconciliation import (
    SOURCE_SEMANTICS,
    DayReconciliation,
)
from src.domain.value_objects.sales_import import (
    IMPORT_FORMATS,
    MAX_FILE_BYTES,
    FormatStatus,
    SalesBasis,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.sales_imports")

# base64 는 3바이트를 4글자로 늘린다. 1MiB 파일이 들어갈 만큼만 받는다.
_MAX_BASE64_CHARS = (MAX_FILE_BYTES * 4) // 3 + 8


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SalesImportBody(_Model):
    store_id: UUID
    source_label: str = Field(min_length=1, max_length=64)
    #: 화면 표시용 이름이다. 서버는 저장하지 않는다(파일 이름에 개인 정보가 있을 수 있다).
    file_name: str | None = Field(default=None, max_length=255)
    content_base64: str = Field(min_length=1, max_length=_MAX_BASE64_CHARS)
    format_key: str | None = Field(default=None, min_length=1, max_length=100)
    column_mapping: dict[str, str] | None = None


class SalesImportConfirmBody(SalesImportBody):
    approval_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    accept_invalid_rows: bool = False


class FormatDTO(_Model):
    key: str
    label: str
    status: Literal["verified", "draft", "custom", "needs_sample"]
    basis: Literal["sale", "payout"]
    supported: bool
    evidence: str


class FormatListDTO(_Model):
    formats: list[FormatDTO]


class PreviewFormatDTO(_Model):
    key: str
    label: str
    status: Literal["verified", "draft", "custom", "needs_sample"]
    basis: Literal["sale", "payout"]


class PreviewRowDTO(_Model):
    row_no: int
    business_date: str | None
    menu_id: str | None
    units_sold: int | None
    amount_krw: int | None
    state: Literal["new", "already_imported", "invalid"]
    error_codes: list[str]


class PreviewCountsDTO(_Model):
    total: int
    valid: int
    invalid: int
    new: int
    already_imported: int


class BatchSummaryDTO(_Model):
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
    deduplicated: bool


class PreviewDTO(_Model):
    format: PreviewFormatDTO | None
    mapping: dict[str, str]
    headers: list[str]
    suggested_mapping: dict[str, str]
    encoding: str | None
    file_sha256: str
    byte_size: int
    identity_basis: str
    file_errors: list[str]
    counts: PreviewCountsDTO
    other_source_pair_count: int
    previous_batch: BatchSummaryDTO | None
    can_confirm: bool
    can_confirm_valid_rows_only: bool
    approval_digest: str
    rows: list[PreviewRowDTO]


class BatchListDTO(_Model):
    items: list[BatchSummaryDTO]


class BatchRowDTO(_Model):
    row_no: int
    business_date: str | None
    menu_id: str | None
    units_sold: int | None
    amount_krw: int | None
    status: Literal["applied", "skipped_existing", "invalid"]
    error_codes: list[str]


class BatchDetailDTO(_Model):
    batch: BatchSummaryDTO
    rows: list[BatchRowDTO]


class KindTotalsDTO(_Model):
    kind: str
    row_count: int
    units: int
    amount_krw: int | None


class MenuReconciliationDTO(_Model):
    menu_id: str
    status: Literal["single_source", "match", "difference", "missing_in_source"]
    by_kind: list[KindTotalsDTO]
    counted_kind: str | None
    counted_units: int
    missing_kinds: list[str]
    units_spread: int
    amount_status: Literal["match", "difference", "not_comparable"]


class DayReconciliationDTO(_Model):
    business_date: str
    status: Literal["no_data", "single_source", "match", "difference", "missing_source"]
    kinds_present: list[str]
    menus: list[MenuReconciliationDTO]
    counts: dict[str, int]
    blocked_row_count: int
    counted_units_total: int
    amount_status: Literal["match", "difference", "not_comparable"]


class SourceSemanticsDTO(_Model):
    kind: str
    basis: Literal["sale", "payout"]
    rank: int | None
    meaning: str


class ReconciliationDTO(_Model):
    days: list[DayReconciliationDTO]
    semantics: dict[str, SourceSemanticsDTO]


def _format_dtos() -> list[FormatDTO]:
    return [
        FormatDTO(
            key=item.key,
            label=item.label,
            status=item.status.value,  # type: ignore[arg-type]
            basis=item.basis.value,  # type: ignore[arg-type]
            supported=item.status is not FormatStatus.NEEDS_SAMPLE
            and item.basis is SalesBasis.SALE,
            evidence=item.evidence,
        )
        for item in IMPORT_FORMATS
    ]


def _summary_dto(summary: BatchSummary) -> BatchSummaryDTO:
    return BatchSummaryDTO.model_validate(asdict(summary))


def _preview_dto(outcome: PreviewOutcome) -> PreviewDTO:
    preview = outcome.preview
    counts = preview.counts
    fmt = next((item for item in IMPORT_FORMATS if item.key == preview.format_key), None)
    return PreviewDTO(
        format=(
            None
            if fmt is None
            else PreviewFormatDTO(
                key=fmt.key,
                label=fmt.label,
                status=fmt.status.value,  # type: ignore[arg-type]
                basis=fmt.basis.value,  # type: ignore[arg-type]
            )
        ),
        mapping=preview.mapping,
        headers=list(preview.headers),
        suggested_mapping=preview.suggested_mapping,
        encoding=preview.encoding,
        file_sha256=preview.file_sha256,
        byte_size=preview.byte_size,
        identity_basis=preview.identity_basis,
        file_errors=list(preview.file_errors),
        counts=PreviewCountsDTO(
            total=counts["total"],
            valid=counts["valid"],
            invalid=counts["invalid"],
            new=sum(outcome.row_state(row) == "new" for row in preview.rows),
            already_imported=outcome.already_imported_count,
        ),
        other_source_pair_count=outcome.other_source_pair_count,
        previous_batch=(
            None if outcome.previous_batch is None else _summary_dto(outcome.previous_batch)
        ),
        can_confirm=outcome.can_confirm,
        can_confirm_valid_rows_only=outcome.can_confirm_valid_rows_only,
        approval_digest=preview.approval_digest,
        rows=[
            PreviewRowDTO(
                row_no=row.row_no,
                business_date=row.business_date,
                menu_id=row.menu_id,
                units_sold=row.units_sold,
                amount_krw=row.amount_krw,
                state=outcome.row_state(row),  # type: ignore[arg-type]
                error_codes=list(row.error_codes),
            )
            for row in preview.rows
        ],
    )


def _detail_dto(detail: BatchDetail) -> BatchDetailDTO:
    return BatchDetailDTO(
        batch=_summary_dto(detail.summary),
        rows=[BatchRowDTO.model_validate(asdict(row)) for row in detail.rows],
    )


def _day_dto(day: DayReconciliation) -> DayReconciliationDTO:
    return DayReconciliationDTO.model_validate(asdict(day))


def _semantics_dtos() -> dict[str, SourceSemanticsDTO]:
    return {
        kind.value: SourceSemanticsDTO(
            kind=kind.value,
            basis=item.basis.value,  # type: ignore[arg-type]
            rank=item.rank,
            meaning=item.meaning,
        )
        for kind, item in SOURCE_SEMANTICS.items()
    }


def _decode(body: SalesImportBody) -> bytes:
    try:
        return base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="invalid_file_encoding") from None


def create_sales_import_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: SalesImportService | None,
) -> APIRouter:
    router = APIRouter()

    def actor(request: Request) -> SalesImportActor:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        identity: ProductIdentity = resolve_http_product_identity(
            request, identity_resolver, _log, "sales import identity verification unavailable"
        )
        return SalesImportActor(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            role=identity.role,
            store_id=identity.store_id,
        )

    def configured() -> SalesImportService:
        if service is None:
            raise HTTPException(status_code=503, detail="sales_import_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, ImportDigestMismatch):
            raise HTTPException(status_code=409, detail="preview_changed") from exc
        if isinstance(exc, RestrictViolation):
            raise HTTPException(status_code=409, detail="store_not_accepting_data") from exc
        if isinstance(exc, ImportRejected):
            raise HTTPException(
                status_code=422, detail={"code": "import_rejected", "codes": list(exc.codes)}
            ) from exc
        if isinstance(exc, ImportHasInvalidRows):
            raise HTTPException(status_code=422, detail="invalid_rows_present") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_sales_import") from exc
        raise exc

    @router.get("/v1/finance/sales-imports/formats", response_model=FormatListDTO)
    def formats(request: Request) -> FormatListDTO:
        actor(request)
        return FormatListDTO(formats=_format_dtos())

    @router.post("/v1/finance/sales-imports/preview", response_model=PreviewDTO)
    def preview(request: Request, body: SalesImportBody) -> PreviewDTO:
        raw = _decode(body)
        try:
            outcome = configured().preview(
                actor(request),
                store_id=str(body.store_id),
                raw=raw,
                source_label=body.source_label,
                format_key=body.format_key,
                column_mapping=body.column_mapping,
            )
        except Exception as exc:
            translate(exc)
        return _preview_dto(outcome)

    @router.post("/v1/finance/sales-imports", response_model=BatchSummaryDTO)
    def confirm(
        request: Request, body: SalesImportConfirmBody, response: Response
    ) -> BatchSummaryDTO:
        raw = _decode(body)
        try:
            summary = configured().confirm(
                actor(request),
                store_id=str(body.store_id),
                raw=raw,
                source_label=body.source_label,
                approval_digest=body.approval_digest,
                format_key=body.format_key,
                column_mapping=body.column_mapping,
                accept_invalid_rows=body.accept_invalid_rows,
            )
        except Exception as exc:
            translate(exc)
        response.status_code = 200 if summary.deduplicated else 201
        return _summary_dto(summary)

    @router.get("/v1/finance/sales-imports", response_model=BatchListDTO)
    def history(
        request: Request,
        store_id: Annotated[UUID, Query()],
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BatchListDTO:
        try:
            items = configured().history(actor(request), store_id=str(store_id), limit=limit)
        except Exception as exc:
            translate(exc)
        return BatchListDTO(items=[_summary_dto(item) for item in items])

    @router.get("/v1/finance/sales-imports/{batch_id}", response_model=BatchDetailDTO)
    def detail(request: Request, batch_id: UUID) -> BatchDetailDTO:
        try:
            found = configured().detail(actor(request), batch_id=str(batch_id))
        except Exception as exc:
            translate(exc)
        if found is None:
            raise HTTPException(status_code=404, detail="sales_import_not_found")
        return _detail_dto(found)

    @router.get("/v1/finance/sales-reconciliation", response_model=ReconciliationDTO)
    def reconciliation(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> ReconciliationDTO:
        try:
            days = configured().reconciliation(
                actor(request), store_id=str(store_id), date_from=date_from, date_to=date_to
            )
        except Exception as exc:
            translate(exc)
        return ReconciliationDTO(days=[_day_dto(day) for day in days], semantics=_semantics_dtos())

    return router


__all__: list[Any] = [
    "SalesImportBody",
    "SalesImportConfirmBody",
    "create_sales_import_router",
]
