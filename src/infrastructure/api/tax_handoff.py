"""P71-F027 세무 담당자 전달 파일 API.

경로는 모두 `/v1/finance/` 아래에 있어 `F05_MARGIN_GUARD` 플래그가 자동으로 잠근다
(`feature_flags.required_plan40_flag`). 권한과 트랜잭션은 자료 포트 구현이 판정한다.

- GET `/v1/finance/tax-handoff`: 합계, 점검 목록, 미리볼 행, 내용 해시를 JSON으로 준다.
- GET `/v1/finance/tax-handoff/file`: 같은 기간의 CSV 파일(UTF-8 BOM)을 내려준다.

둘 다 읽기만 하며 어디에도 보내지 않는다. 전달은 점주가 파일을 직접 세무 담당자에게 넘긴다.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date
from typing import Annotated, Any, NoReturn
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.tax_handoff import TaxHandoffFile, TaxHandoffService
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.tax_handoff import TaxHandoffActor
from src.domain.services.tax_handoff import CSV_HEADER, MAX_PERIOD_DAYS
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.tax_handoff")

#: 미리보기로 내려줄 최대 행 수. 전체는 파일로 받는다.
_PREVIEW_ROWS = 200


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaxHandoffTotalsDTO(_Model):
    day_count: int
    days_with_sales: int
    sales_krw: int
    observed_amount_krw: int | None
    direct_ingredient_cost_krw: int
    variable_cost_krw: int
    purchase_krw: int
    purchase_line_count: int


class TaxHandoffGapDTO(_Model):
    code: str
    detail: str


class TaxHandoffRowDTO(_Model):
    business_date: str
    section: str
    item: str
    quantity: int | None
    amount_krw: int | None
    compare_amount_krw: int | None
    basis: str
    evidence: str
    memo: str


class TaxHandoffDTO(_Model):
    store_id: str
    period_start: date
    period_end: date
    format_key: str
    file_name: str
    content_sha256: str
    byte_size: int
    columns: list[str]
    max_period_days: int
    row_count: int
    totals: TaxHandoffTotalsDTO
    gaps: list[TaxHandoffGapDTO]
    rows: list[TaxHandoffRowDTO]
    rows_truncated: bool
    #: 항상 거짓이다. 파일은 전문가 검토를 거치지 않은 참고 자료다.
    professional_review_done: bool
    external_effect_count: int


def _dto(result: TaxHandoffFile) -> TaxHandoffDTO:
    handoff = result.handoff
    rows = handoff.rows[:_PREVIEW_ROWS]
    return TaxHandoffDTO(
        store_id=handoff.store_id,
        period_start=handoff.period_start,
        period_end=handoff.period_end,
        format_key=handoff.format_key,
        file_name=result.file_name,
        content_sha256=result.content_sha256,
        byte_size=result.byte_size,
        columns=list(CSV_HEADER),
        max_period_days=MAX_PERIOD_DAYS,
        row_count=len(handoff.rows),
        totals=TaxHandoffTotalsDTO.model_validate(asdict(handoff.totals)),
        gaps=[TaxHandoffGapDTO(code=gap.code, detail=gap.detail) for gap in handoff.gaps],
        rows=[TaxHandoffRowDTO.model_validate(asdict(row)) for row in rows],
        rows_truncated=len(handoff.rows) > len(rows),
        professional_review_done=False,
        external_effect_count=0,
    )


def create_tax_handoff_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: TaxHandoffService | None,
) -> APIRouter:
    router = APIRouter()

    def actor(request: Request) -> TaxHandoffActor:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        identity: ProductIdentity = resolve_http_product_identity(
            request, identity_resolver, _log, "tax handoff identity verification unavailable"
        )
        return TaxHandoffActor(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            role=identity.role,
            store_id=identity.store_id,
        )

    def configured() -> TaxHandoffService:
        if service is None:
            raise HTTPException(status_code=503, detail="tax_handoff_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_tax_handoff_period") from exc
        raise exc

    def build(
        request: Request, store_id: UUID, period_start: date, period_end: date
    ) -> TaxHandoffFile:
        try:
            return configured().build(
                actor(request),
                store_id=str(store_id),
                period_start=period_start,
                period_end=period_end,
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/finance/tax-handoff", response_model=TaxHandoffDTO)
    def preview(
        request: Request,
        store_id: Annotated[UUID, Query()],
        period_start: Annotated[date, Query()],
        period_end: Annotated[date, Query()],
    ) -> TaxHandoffDTO:
        return _dto(build(request, store_id, period_start, period_end))

    @router.get("/v1/finance/tax-handoff/file")
    def download(
        request: Request,
        store_id: Annotated[UUID, Query()],
        period_start: Annotated[date, Query()],
        period_end: Annotated[date, Query()],
    ) -> Response:
        result = build(request, store_id, period_start, period_end)
        return Response(
            content=result.content_bytes,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{result.file_name}"; '
                    f"filename*=UTF-8''{quote(result.file_name)}"
                ),
                "X-Content-SHA256": result.content_sha256,
                "Cache-Control": "no-store",
            },
        )

    return router


__all__: list[Any] = ["create_tax_handoff_router"]
