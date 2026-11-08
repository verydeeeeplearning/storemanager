"""P71-F024 정산 예정·입금 원장 입력과 일 마감 대사 API.

경로는 모두 `/v1/finance/` 아래에 있어 `F05_MARGIN_GUARD` 플래그가 자동으로 잠근다
(`feature_flags.required_plan40_flag`). 권한과 트랜잭션은 저장소 구현이 판정한다.

- 입력(POST /v1/finance/settlement-entries)은 `entry_kind`로 정산 예정과 입금을 구분한다.
  새로 만들면 201, 같은 참조에 같은 내용을 다시 보내면 200이고 새 행은 없다.
  같은 참조에 다른 내용을 보내면 409다.
- 조회(GET /v1/finance/settlement-reconciliation)는 계산만 하고 아무것도 쓰지 않는다.
  응답의 `forbidden_claims`에 있는 주장은 화면과 에이전트가 말하면 안 된다.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg.errors import RestrictViolation
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.settlement_ledger import SettlementLedgerService
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RecordedEntry, SettlementActor
from src.domain.services.settlement_reconciliation import (
    SettlementLine,
    SettlementReport,
)
from src.domain.value_objects.settlement import SettlementEntryConflict, SettlementRejected
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.settlement_ledger")

Currency = Annotated[str, Field(min_length=3, max_length=3)]
Label = Annotated[str, Field(min_length=1, max_length=64)]
Reference = Annotated[str, Field(min_length=1, max_length=200)]
Amount = Annotated[StrictInt, Field(ge=0)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedSettlementBody(_Model):
    entry_kind: Literal["expected_settlement"]
    store_id: UUID
    #: 정산서를 낸 곳의 이름(카드사, 배달 앱 등). 같은 이름과 참조는 한 번만 기록된다.
    source_label: Label
    source_ref: Reference
    currency: Currency
    gross_minor: Amount
    cancel_minor: Amount
    fee_minor: Amount
    #: 정산 예정액. 총액 - 취소 - 수수료와 같아야 한다.
    expected_net_minor: Amount
    #: 정산 기간 [시작, 끝). 시간대가 있는 시각이어야 한다.
    period_start_at: AwareDatetime
    period_end_at: AwareDatetime
    #: 생략하면 새 정산서는 현재 매장 시각, 재전송은 원래 기록한 시각을 사용합니다.
    business_day_cutoff_hour: StrictInt | None = Field(default=None, ge=0, le=11)
    expected_deposit_on: date | None = None


class DepositBody(_Model):
    entry_kind: Literal["deposit"]
    store_id: UUID
    #: 입금을 확인한 곳의 이름(은행 등)과 그곳의 거래 참조.
    source_label: Label
    source_ref: Reference
    currency: Currency
    amount_minor: Annotated[StrictInt, Field(gt=0)]
    deposited_at: AwareDatetime
    #: 이 입금이 채우는 정산서의 (원천 이름, 참조). 둘은 함께 있거나 함께 없어야 한다.
    settles_label: Label | None = None
    settles_ref: Reference | None = None


SettlementEntryBody = Annotated[
    ExpectedSettlementBody | DepositBody, Field(discriminator="entry_kind")
]


class SettlementCorrectionBody(_Model):
    store_id: UUID
    entry_id: UUID
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    replacement: SettlementEntryBody | None


class SettlementEntryReceiptDTO(_Model):
    entry_id: str
    entry_kind: Literal["expected_settlement", "deposit"]
    store_id: str
    source_label: str
    source_ref: str
    created_at: datetime
    deduplicated: bool


class SettlementSettingsBody(_Model):
    store_id: UUID
    business_day_cutoff_hour: Annotated[StrictInt, Field(ge=0, le=11)]
    expected_cutoff_hour: Annotated[StrictInt, Field(ge=0, le=11)]


class SettlementSettingsDTO(_Model):
    store_id: str
    business_day_cutoff_hour: int


class LinkedDepositDTO(_Model):
    id: str
    source_label: str
    source_ref: str
    amount_minor: int
    currency: str
    deposited_at: datetime
    deposited_on: date
    counted: bool


class SettlementLineDTO(_Model):
    expectation_id: str
    source_label: str
    source_ref: str
    currency: str
    period_start_at: datetime
    period_end_at: datetime
    first_business_date: date
    last_business_date: date
    gross_minor: int
    cancel_minor: int
    fee_minor: int
    expected_net_minor: int
    expected_deposit_on: date | None
    business_day_cutoff_hour: int
    deposits: list[LinkedDepositDTO]
    deposited_minor: int
    difference_minor: int
    status: Literal[
        "awaiting_deposit",
        "partially_deposited",
        "matched",
        "overdeposited",
        "currency_mismatch",
        "nothing_due",
    ]
    warnings: list[
        Literal[
            "period_misaligned",
            "deposit_overdue",
            "deposit_before_period_end",
            "mixed_business_day_rules",
        ]
    ]
    confirmed_claims: list[Literal["deposit_confirmed"]]


class UnlinkedDepositDTO(_Model):
    id: str
    source_label: str
    source_ref: str
    amount_minor: int
    currency: str
    deposited_at: datetime
    deposited_on: date
    settles_label: str | None
    settles_ref: str | None
    reason: Literal["no_settlement_reference", "settlement_not_found"]


class CurrencyTotalsDTO(_Model):
    currency: str
    expected_net_minor: int
    deposited_minor: int
    difference_minor: int


class SettlementCorrectionDTO(_Model):
    entry_id: str
    replaces_entry_id: str
    entry_kind: Literal["expected_settlement", "deposit"]
    source_label: str
    source_ref: str
    currency: str
    amount_minor: int
    previous_amount_minor: int
    reason: str
    is_void: bool
    created_by: str
    created_at: datetime


class SettlementReconciliationDTO(_Model):
    store_id: str
    date_from: date
    date_to: date
    lines: list[SettlementLineDTO]
    unlinked_deposits: list[UnlinkedDepositDTO]
    totals: list[CurrencyTotalsDTO]
    corrections: list[SettlementCorrectionDTO] = Field(default_factory=list)
    warnings: list[Literal["mixed_business_day_rules"]]
    #: 이 응답을 근거로 말하면 안 되는 주장. 항상 `cash_reconciled`, `operating_profit`을
    #: 포함하고, 범위 안의 모든 정산이 입금과 일치할 때만 `settlement_complete`가 빠진다.
    forbidden_claims: list[Literal["cash_reconciled", "operating_profit", "settlement_complete"]]
    #: 값의 출처. 점주가 입력한 정산서와 입금 내역이며 계좌나 결제사 연동 값이 아니다.
    evidence_basis: Literal["owner_entered_statements"]
    effect: Literal["read_only"]


def _receipt_dto(receipt: RecordedEntry) -> SettlementEntryReceiptDTO:
    return SettlementEntryReceiptDTO(
        entry_id=receipt.entry_id,
        entry_kind=receipt.kind.value,
        store_id=receipt.store_id,
        source_label=receipt.source_label,
        source_ref=receipt.source_ref,
        created_at=receipt.created_at,
        deduplicated=receipt.deduplicated,
    )


def _line_dto(line: SettlementLine) -> SettlementLineDTO:
    return SettlementLineDTO(
        expectation_id=line.expectation_id,
        source_label=line.source_label,
        source_ref=line.source_ref,
        currency=line.currency,
        period_start_at=line.period_start_at,
        period_end_at=line.period_end_at,
        first_business_date=line.first_business_date,
        last_business_date=line.last_business_date,
        gross_minor=line.gross_minor,
        cancel_minor=line.cancel_minor,
        fee_minor=line.fee_minor,
        expected_net_minor=line.expected_net_minor,
        expected_deposit_on=line.expected_deposit_on,
        business_day_cutoff_hour=line.cutoff_hour,
        deposits=[
            LinkedDepositDTO(
                id=deposit.id,
                source_label=deposit.source_label,
                source_ref=deposit.source_ref,
                amount_minor=deposit.amount_minor,
                currency=deposit.currency,
                deposited_at=deposit.deposited_at,
                deposited_on=deposit.deposited_on,
                counted=deposit.counted,
            )
            for deposit in line.deposits
        ],
        deposited_minor=line.deposited_minor,
        difference_minor=line.difference_minor,
        status=line.status.value,  # type: ignore[arg-type]
        warnings=[warning.value for warning in line.warnings],  # type: ignore[misc]
        confirmed_claims=list(line.confirmed_claims),  # type: ignore[arg-type]
    )


def _report_dto(
    report: SettlementReport, *, store_id: str, date_from: date, date_to: date
) -> SettlementReconciliationDTO:
    return SettlementReconciliationDTO(
        store_id=store_id,
        date_from=date_from,
        date_to=date_to,
        lines=[_line_dto(line) for line in report.lines],
        unlinked_deposits=[
            UnlinkedDepositDTO(
                id=item.id,
                source_label=item.source_label,
                source_ref=item.source_ref,
                amount_minor=item.amount_minor,
                currency=item.currency,
                deposited_at=item.deposited_at,
                deposited_on=item.deposited_on,
                settles_label=item.settles_label,
                settles_ref=item.settles_ref,
                reason=item.reason,  # type: ignore[arg-type]
            )
            for item in report.unlinked_deposits
        ],
        totals=[
            CurrencyTotalsDTO(
                currency=total.currency,
                expected_net_minor=total.expected_net_minor,
                deposited_minor=total.deposited_minor,
                difference_minor=total.difference_minor,
            )
            for total in report.totals
        ],
        corrections=[SettlementCorrectionDTO(**asdict(item)) for item in report.corrections],
        warnings=[warning.value for warning in report.warnings],  # type: ignore[misc]
        forbidden_claims=list(report.forbidden_claims),  # type: ignore[arg-type]
        evidence_basis="owner_entered_statements",
        effect="read_only",
    )


def create_settlement_ledger_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: SettlementLedgerService | None,
) -> APIRouter:
    router = APIRouter()

    def actor(request: Request) -> SettlementActor:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        identity: ProductIdentity = resolve_http_product_identity(
            request, identity_resolver, _log, "settlement ledger identity verification unavailable"
        )
        return SettlementActor(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            role=identity.role,
            store_id=identity.store_id,
        )

    def configured() -> SettlementLedgerService:
        if service is None:
            raise HTTPException(status_code=503, detail="settlement_ledger_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, SettlementEntryConflict):
            raise HTTPException(status_code=409, detail="settlement_entry_conflict") from exc
        if isinstance(exc, RestrictViolation):
            raise HTTPException(status_code=409, detail="store_not_accepting_data") from exc
        if isinstance(exc, SettlementRejected):
            raise HTTPException(
                status_code=422,
                detail={"code": "settlement_rejected", "reason": exc.code.value},
            ) from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_settlement_entry") from exc
        raise exc

    @router.get("/v1/finance/settlement-settings", response_model=SettlementSettingsDTO)
    def settings(request: Request, store_id: Annotated[UUID, Query()]) -> SettlementSettingsDTO:
        try:
            hour = configured().read_business_day_cutoff(actor(request), store_id=str(store_id))
        except Exception as exc:
            translate(exc)
        return SettlementSettingsDTO(store_id=str(store_id), business_day_cutoff_hour=hour)

    @router.patch("/v1/finance/settlement-settings", response_model=SettlementSettingsDTO)
    def change_settings(request: Request, body: SettlementSettingsBody) -> SettlementSettingsDTO:
        try:
            hour = configured().set_business_day_cutoff(
                actor(request),
                store_id=str(body.store_id),
                cutoff_hour=body.business_day_cutoff_hour,
                expected_cutoff_hour=body.expected_cutoff_hour,
            )
        except Exception as exc:
            translate(exc)
        return SettlementSettingsDTO(store_id=str(body.store_id), business_day_cutoff_hour=hour)

    def record_body(
        identity: SettlementActor,
        body: ExpectedSettlementBody | DepositBody,
        *,
        replaces_entry_id: str | None = None,
        reason: str | None = None,
    ) -> RecordedEntry:
        if isinstance(body, ExpectedSettlementBody):
            return configured().record_expected_settlement(
                identity,
                store_id=str(body.store_id),
                source_label=body.source_label,
                source_ref=body.source_ref,
                currency=body.currency,
                gross_minor=body.gross_minor,
                cancel_minor=body.cancel_minor,
                fee_minor=body.fee_minor,
                expected_net_minor=body.expected_net_minor,
                period_start_at=body.period_start_at,
                period_end_at=body.period_end_at,
                cutoff_hour=body.business_day_cutoff_hour,
                expected_deposit_on=body.expected_deposit_on,
                replaces_entry_id=replaces_entry_id,
                reason=reason,
            )
        return configured().record_deposit(
            identity,
            store_id=str(body.store_id),
            source_label=body.source_label,
            source_ref=body.source_ref,
            currency=body.currency,
            amount_minor=body.amount_minor,
            deposited_at=body.deposited_at,
            settles_label=body.settles_label,
            settles_ref=body.settles_ref,
            replaces_entry_id=replaces_entry_id,
            reason=reason,
        )

    @router.post("/v1/finance/settlement-entries", response_model=SettlementEntryReceiptDTO)
    def record_entry(
        request: Request, body: SettlementEntryBody, response: Response
    ) -> SettlementEntryReceiptDTO:
        try:
            receipt = record_body(actor(request), body)
        except Exception as exc:
            translate(exc)
        response.status_code = 200 if receipt.deduplicated else 201
        return _receipt_dto(receipt)

    @router.post("/v1/finance/settlement-corrections", response_model=SettlementEntryReceiptDTO)
    def correct_entry(
        request: Request, body: SettlementCorrectionBody, response: Response
    ) -> SettlementEntryReceiptDTO:
        identity = actor(request)
        try:
            if body.replacement is None:
                receipt = configured().void_entry(
                    identity,
                    store_id=str(body.store_id),
                    entry_id=str(body.entry_id),
                    reason=body.reason,
                )
            else:
                if body.replacement.store_id != body.store_id:
                    raise InvalidValue("replacement store must match the correction scope")
                receipt = record_body(
                    identity,
                    body.replacement,
                    replaces_entry_id=str(body.entry_id),
                    reason=body.reason,
                )
        except Exception as exc:
            translate(exc)
        response.status_code = 200 if receipt.deduplicated else 201
        return _receipt_dto(receipt)

    @router.get("/v1/finance/settlement-reconciliation", response_model=SettlementReconciliationDTO)
    def reconciliation(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> SettlementReconciliationDTO:
        try:
            report = configured().reconciliation(
                actor(request), store_id=str(store_id), date_from=date_from, date_to=date_to
            )
        except Exception as exc:
            translate(exc)
        return _report_dto(report, store_id=str(store_id), date_from=date_from, date_to=date_to)

    return router
