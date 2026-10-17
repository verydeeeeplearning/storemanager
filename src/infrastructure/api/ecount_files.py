"""P71-F050 위의 이카운트 재고 파일 미리보기 API.

경로가 `/v1/inventory/` 아래라 F07 플래그가 자동으로 잠근다(`feature_flags.required_plan40_flag`).

- POST `/v1/inventory/ecount-file-preview`: 파일을 읽어 검증하고 재고 스냅샷 줄 후보를 돌려준다.
  DB를 읽지도 쓰지도 않는다. 확정은 기존 `POST /v1/inventory/snapshots`(`sourceMode` CSV)가 하며,
  이 응답의 `snapshot_request`에 관측 시각만 더해 보내면 된다. 멱등 키가 파일 해시에서
  나오므로 같은 파일을 다시 확정해도 스냅샷이 둘이 되지 않는다.
- 이카운트의 실제 양식은 확인할 수 없으므로 기본 열 이름은 추정이다(`headers_assumed`).
"""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Any, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue
from src.domain.value_objects.ecount_files import (
    DEFAULT_INVENTORY_HEADERS,
    InventoryFilePreview,
    build_inventory_preview,
)
from src.domain.value_objects.sales_import import MAX_FILE_BYTES
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.ecount_files")

#: 재고 스냅샷을 만드는 기존 쓰기 경로와 같은 역할 집합이다. 최종 판정은 확정 시점에 그쪽이 한다.
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_MAX_BASE64_CHARS = (MAX_FILE_BYTES * 4) // 3 + 8


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EcountInventoryPreviewBody(_Model):
    store_id: UUID
    #: 화면 표시용 이름이다. 서버는 저장하지 않는다(파일 이름에 개인 정보가 있을 수 있다).
    file_name: str | None = Field(default=None, max_length=255)
    content_base64: str = Field(min_length=1, max_length=_MAX_BASE64_CHARS)
    column_mapping: dict[str, str] | None = None


class EcountInventoryRowDTO(_Model):
    row_no: int
    item_code: str | None
    quantity: int | None
    unit: str | None
    unit_cost_krw: int | None
    daily_usage_units: float | None
    error_codes: list[str]


class EcountInventoryCountsDTO(_Model):
    total: int
    valid: int
    invalid: int


class EcountSnapshotLineDTO(_Model):
    sku: str
    quantity: int
    unit: str
    dailyUsageUnits: float
    unitCostKrw: int
    confidence: float


class EcountSnapshotRequestDTO(_Model):
    """`POST /v1/inventory/snapshots` 본문에서 파일이 정하는 부분.

    관측 시각(`observedAt`)은 뺐다.
    """

    sourceMode: str  # noqa: N815 - 기존 스냅샷 본문과 같은 이름이다.
    sourceWatermark: str  # noqa: N815
    idempotencyKey: str  # noqa: N815
    lines: list[EcountSnapshotLineDTO]


class EcountInventoryPreviewDTO(_Model):
    format_key: str
    mapping: dict[str, str]
    mapping_basis: str
    headers_assumed: bool
    headers: list[str]
    default_headers: dict[str, str]
    encoding: str | None
    file_sha256: str
    byte_size: int
    file_errors: list[str]
    warnings: list[str]
    counts: EcountInventoryCountsDTO
    invalid_rows_excluded: int
    can_apply: bool
    approval_digest: str
    rows: list[EcountInventoryRowDTO]
    snapshot_request: EcountSnapshotRequestDTO | None
    #: 항상 0이다. 이 응답은 어디에도 쓰지 않고 이카운트를 부르지 않는다.
    external_effect_count: int


class EcountInventoryPreviewEnvelopeDTO(_Model):
    """다른 재고 API와 같은 `{status, item}` 봉투다."""

    status: Literal["previewed"]
    item: EcountInventoryPreviewDTO


def _dto(preview: InventoryFilePreview) -> EcountInventoryPreviewDTO:
    counts = preview.counts
    can_apply = not preview.file_errors and counts["valid"] > 0
    return EcountInventoryPreviewDTO(
        format_key=preview.format_key,
        mapping=preview.mapping,
        mapping_basis=preview.mapping_basis,
        headers_assumed=preview.mapping_basis == "assumed_headers",
        headers=list(preview.headers),
        default_headers={
            field.value: header for field, header in DEFAULT_INVENTORY_HEADERS.items()
        },
        encoding=preview.encoding,
        file_sha256=preview.file_sha256,
        byte_size=preview.byte_size,
        file_errors=list(preview.file_errors),
        warnings=list(preview.warnings),
        counts=EcountInventoryCountsDTO(**counts),
        invalid_rows_excluded=counts["invalid"],
        can_apply=can_apply,
        approval_digest=preview.approval_digest,
        rows=[
            EcountInventoryRowDTO(
                row_no=row.row_no,
                item_code=row.item_code,
                quantity=row.quantity,
                unit=row.unit,
                unit_cost_krw=row.unit_cost_krw,
                daily_usage_units=row.daily_usage_units,
                error_codes=list(row.error_codes),
            )
            for row in preview.rows
        ],
        snapshot_request=(
            EcountSnapshotRequestDTO(
                sourceMode="CSV",
                sourceWatermark=preview.source_watermark,
                idempotencyKey=preview.idempotency_key,
                lines=[EcountSnapshotLineDTO(**line) for line in preview.snapshot_lines()],
            )
            if can_apply
            else None
        ),
        external_effect_count=0,
    )


def create_ecount_files_router(*, identity_resolver: IdentityResolver | None) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "ecount file identity verification unavailable"
        )

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_ecount_file_request") from exc
        raise exc

    @router.post(
        "/v1/inventory/ecount-file-preview", response_model=EcountInventoryPreviewEnvelopeDTO
    )
    def preview(
        request: Request, body: EcountInventoryPreviewBody
    ) -> EcountInventoryPreviewEnvelopeDTO:
        actor = identity(request)
        if actor.role not in _WRITE_ROLES:
            raise HTTPException(status_code=403, detail="forbidden")
        if actor.store_id is not None and actor.store_id != str(body.store_id):
            raise HTTPException(status_code=403, detail="forbidden")
        try:
            raw = base64.b64decode(body.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=422, detail="invalid_file_encoding") from None
        try:
            result = build_inventory_preview(
                raw, store_id=str(body.store_id), column_mapping=body.column_mapping
            )
        except Exception as exc:
            translate(exc)
        return EcountInventoryPreviewEnvelopeDTO(status="previewed", item=_dto(result))

    return router


__all__: list[Any] = ["create_ecount_files_router"]
