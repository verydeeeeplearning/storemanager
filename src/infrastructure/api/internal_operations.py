"""Local operating facts and their stock, order and workflow projections."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.errors import InsufficientPrivilege, RestrictViolation, UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from src.application.use_cases.phase2_growth import run_demand_forecast
from src.application.use_cases.phase2_operations import (
    build_franchise_roadmap,
    recommend_order,
    recommend_order_with_policy,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.demand_forecast_evidence import ForecastPeriod, evaluate_forecast
from src.domain.entities.inventory_demand import (
    InventoryDemandSpec,
    InventorySubstitution,
    supplier_source_quantity,
)
from src.domain.entities.inventory_ledger import (
    CONVERSION_VERSION,
    SnapshotBasis,
    StockMovement,
    StockSnapshot,
    convert_stock_units,
    reconcile_stock,
    stock_quantity,
)
from src.domain.entities.inventory_supply_timing import InboundLot, inventory_supply_timing
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.order_reconciliation import (
    ordered_lines,
    quantity_status,
    received_totals,
    remaining_inbound,
)
from src.domain.entities.phase2_growth import (
    DemandForecast,
    DemandSample,
    StoreKpi,
)
from src.domain.entities.phase2_operations import (
    FranchiseRoadmap,
    InventoryPolicy,
    InventoryPosition,
    InventorySnapshotLine,
    LocationChecklistRule,
    OrderRecommendation,
    RoadmapStage,
)
from src.domain.entities.stock_reservations import ReservationCommand
from src.domain.entities.store_comparison import (
    METRIC_UNITS,
    REQUIRED_METRICS,
    ComparisonPeriod,
    StoreComparison,
    build_store_comparison,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.case_ownership import resolve_case_ownership
from src.domain.services.korea_time import KST
from src.domain.services.manager_case_decisions import manual_attestation_ref
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.services.support_inquiry import (
    InquiryEventKind,
    InquiryState,
    inquiry_target_for,
    require_idempotency_key,
    require_inquiry_transition,
)
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.ecount_files import EXPORT_FORMAT_KEY as ECOUNT_EXPORT_FORMAT_KEY
from src.domain.value_objects.ecount_files import render_order_csv, resolve_order_columns
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    is_tenant_wide,
    require_store_exists,
)
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence import inventory_demands as inventory_demand_journal
from src.infrastructure.persistence import stock_reservations as stock_journal
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_delivery_promises import record_delivery_promise
from src.infrastructure.persistence.inventory_order_reconciliations import reconcile_manual_order
from src.infrastructure.persistence.inventory_pending_reallocations import transfer_pending_balance
from src.infrastructure.persistence.inventory_read_state import inventory_read_state
from src.infrastructure.persistence.inventory_supplier_events import record_supplier_event
from src.infrastructure.persistence.inventory_supply_apportionments import (
    apportion_received_stock,
    list_received_surplus,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.internal_operations")

ConnFactory = Callable[[], Connection]
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_ROADMAP_WRITE_ROLES = frozenset({"owner", "hq_admin"})
_INQUIRY_CREATE_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})


# 기간이 없는 행(이 기능 이전의 행, 직접 입력한 행)은 측정 시각의 서울 날짜 하루로 본다.
_METRIC_PERIOD_START = "COALESCE(period_start, (measured_at AT TIME ZONE 'Asia/Seoul')::date)"
_METRIC_PERIOD_END = "COALESCE(period_end, (measured_at AT TIME ZONE 'Asia/Seoul')::date)"


class InternalOperationsConflict(Exception):
    """A durable source measurement or idempotency key already exists."""


class StoreMetricsBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    fulfillment_rate: float = Field(alias="fulfillmentRate", ge=0, le=1)
    sales_krw: int = Field(alias="salesKrw", ge=0)
    claims: int = Field(ge=0)
    measured_at: datetime = Field(alias="measuredAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    # 이 지표가 대표하는 기간(서울 날짜). 비우면 측정 시각의 서울 날짜 하루로 기록한다.
    period_start: date | None = Field(default=None, alias="periodStart")
    period_end: date | None = Field(default=None, alias="periodEnd")

    @model_validator(mode="after")
    def _aware_measurement(self) -> StoreMetricsBody:
        if self.measured_at.tzinfo is None or self.measured_at.utcoffset() is None:
            raise ValueError("measuredAt must be timezone-aware")
        if (self.period_start is None) != (self.period_end is None):
            raise ValueError("periodStart and periodEnd must be given together")
        if (
            self.period_start is not None
            and self.period_end is not None
            and self.period_end < self.period_start
        ):
            raise ValueError("periodEnd must not be earlier than periodStart")
        return self


class DemandSampleBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    slot: str = Field(min_length=1, max_length=100)
    units: int = Field(ge=0)
    quality_score: float = Field(alias="qualityScore", ge=0, le=1)
    observed_on: date | None = Field(default=None, alias="observedOn")


class DemandForecastBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    pos_samples: list[DemandSampleBody] = Field(default_factory=list, alias="posSamples")
    user_input_samples: list[DemandSampleBody] = Field(
        default_factory=list, alias="userInputSamples"
    )
    quality_threshold: float = Field(default=0.8, alias="qualityThreshold", ge=0, le=1)
    units_per_staff: int = Field(default=10, alias="unitsPerStaff", gt=0)
    order_days: int = Field(default=7, alias="orderDays", gt=0, le=366)
    season_multiplier: float = Field(default=1.0, alias="seasonMultiplier", gt=0)
    horizon: str | None = Field(default=None, min_length=1, max_length=100)
    training_cutoff: date | None = Field(default=None, alias="trainingCutoff")
    target_start: date | None = Field(default=None, alias="targetStart")


class ForecastActualDayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date
    units: int = Field(ge=0, le=1_000_000_000)


class ForecastActualsBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    actuals: list[ForecastActualDayBody] = Field(min_length=1, max_length=366)


class OrderRecommendationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    sku: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=300)
    on_hand_units: int = Field(alias="onHandUnits", ge=0)
    daily_usage_units: float = Field(alias="dailyUsageUnits", ge=0)
    unit_cost_krw: int = Field(alias="unitCostKrw", ge=0)
    lead_time_days: int = Field(alias="leadTimeDays", ge=0)
    target_cover_days: int = Field(alias="targetCoverDays", ge=0)
    as_of: date = Field(alias="asOf")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InventoryPolicyBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    expected_version: int = Field(alias="expectedVersion", ge=0)
    unit: str = Field(min_length=1, max_length=30)
    target_cover_days: int = Field(alias="targetCoverDays", ge=0)
    safety_stock_units: int = Field(alias="safetyStockUnits", ge=0)
    lead_time_days: int = Field(alias="leadTimeDays", ge=0)
    pack_size: int = Field(alias="packSize", gt=0)
    min_order_qty: int = Field(alias="minOrderQty", ge=0)
    supplier_id: str = Field(alias="supplierId", min_length=1, max_length=200)
    freshness_max_hours: int = Field(default=24, alias="freshnessMaxHours", gt=0)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InventorySnapshotLineBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    sku: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(ge=0, le=1_000_000_000_000, max_digits=24, decimal_places=9)
    unit: str = Field(min_length=1, max_length=30)
    daily_usage_units: float = Field(alias="dailyUsageUnits", ge=0)
    unit_cost_krw: int = Field(alias="unitCostKrw", ge=0)
    confidence: float = Field(ge=0, le=1)


class InventorySnapshotBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    observed_at: datetime = Field(alias="observedAt")
    source_mode: Literal["USER_INPUT", "CSV"] = Field(alias="sourceMode")
    source_watermark: str = Field(alias="sourceWatermark", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    lines: list[InventorySnapshotLineBody] = Field(min_length=1, max_length=500)
    snapshot_basis: SnapshotBasis = Field(default="unknown", alias="snapshotBasis")
    expected_ledger_revision: int | None = Field(default=None, alias="expectedLedgerRevision", ge=0)
    included_movement_ids: tuple[UUID, ...] = Field(
        default=(), alias="includedMovementIds", max_length=1000
    )

    @model_validator(mode="after")
    def _validate_snapshot(self) -> InventorySnapshotBody:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observedAt must be timezone-aware")
        skus = [line.sku for line in self.lines]
        if len(skus) != len(set(skus)):
            raise ValueError("snapshot sku must be unique")
        return self


class InventoryMovementBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    store_id: UUID = Field(alias="storeId")
    sku: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(
        ge=-1_000_000_000_000, le=1_000_000_000_000, max_digits=24, decimal_places=9
    )
    unit: str = Field(min_length=1, max_length=30)
    kind: Literal["receipt", "sale", "waste", "adjustment"]
    occurred_at: datetime = Field(alias="occurredAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def physical_movement(self) -> InventoryMovementBody:
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("physical movement needs timezone aware occurredAt")
        if (
            self.quantity == 0
            or (self.kind == "receipt" and self.quantity < 0)
            or (self.kind in {"sale", "waste"} and self.quantity > 0)
        ):
            raise ValueError("movement quantity sign must match its physical kind")
        return self


class StockReservationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    store_id: UUID = Field(alias="storeId")
    sku: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(gt=0, le=1_000_000_000_000, max_digits=24, decimal_places=9)
    unit: str = Field(min_length=1, max_length=30)
    expires_at: datetime = Field(alias="expiresAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def normalize(self) -> StockReservationBody:
        if self.expires_at.tzinfo is None or self.expires_at.utcoffset() is None:
            raise ValueError("stock hold expiry must be timezone aware")
        for name in ("sku", "unit", "source_ref", "idempotency_key"):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError("stock hold fields cannot be blank")
            setattr(self, name, value)
        return self


class StockReservationEventBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    kind: Literal["consume", "release"]
    quantity: Decimal = Field(gt=0, le=1_000_000_000_000, max_digits=25, decimal_places=12)
    unit: str = Field(min_length=1, max_length=30)
    occurred_at: datetime = Field(alias="occurredAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def normalize(self) -> StockReservationEventBody:
        try:
            stock_quantity(self.quantity, derived=self.kind == "release")
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("stock hold event must be timezone aware")
        for name in ("unit", "source_ref", "idempotency_key"):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError("stock hold event fields cannot be blank")
            setattr(self, name, value)
        return self


class InventoryReceivedStockBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    source_receipt_id: UUID = Field(alias="sourceReceiptId")
    quantity: Decimal = Field(gt=0, le=1_000_000_000_000, max_digits=22, decimal_places=9)
    unit: str = Field(min_length=1, max_length=30)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def normalize(self) -> InventoryReceivedStockBody:
        for name in ("unit", "idempotency_key"):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError("stock assignment labels cannot be blank")
            setattr(self, name, value)
        return self


class InventoryDeliveryPromiseBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    expected_arrival: AwareDatetime | None = Field(alias="expectedArrival")
    occurred_at: AwareDatetime = Field(alias="occurredAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def normalize(self) -> InventoryDeliveryPromiseBody:
        for name in ("source_ref", "idempotency_key"):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError("delivery evidence labels cannot be blank")
            setattr(self, name, value)
        return self


class InventorySupplierEventBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    kind: Literal["accepted", "cancelled", "declined", "not_placed"]
    occurred_at: AwareDatetime = Field(alias="occurredAt")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    quantity: Decimal | None = Field(
        default=None, gt=0, le=1_000_000, max_digits=28, decimal_places=21
    )
    unit: str | None = Field(default=None, min_length=1, max_length=30)

    @model_validator(mode="after")
    def normalize(self) -> InventorySupplierEventBody:
        for name in ("source_ref", "idempotency_key", "unit"):
            value = getattr(self, name)
            if value is not None:
                value = value.strip()
                if not value:
                    raise ValueError("supplier event fields cannot be blank")
                setattr(self, name, value)
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("supplier quantity and unit must be provided together")
        return self


class InventoryPendingReallocationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", str_strip_whitespace=True)
    target_demand_id: UUID = Field(alias="targetDemandId")
    expected_pending_quantity: Decimal = Field(
        alias="expectedPendingQuantity", gt=0, le=1_000_000, max_digits=28, decimal_places=21
    )
    transfer_quantity: Decimal | None = Field(
        default=None, alias="transferQuantity", gt=0, le=1_000_000, max_digits=28, decimal_places=21
    )
    unit: str = Field(min_length=1, max_length=30)
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InventoryOrderAllocationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    proposal_id: UUID = Field(alias="proposalId")
    proposal_version: int = Field(alias="proposalVersion", ge=1, le=2_147_483_647)
    sku: str = Field(min_length=1, max_length=200)
    available_at: AwareDatetime = Field(alias="availableAt")

    @model_validator(mode="after")
    def normalize(self) -> InventoryOrderAllocationBody:
        self.sku = self.sku.strip()
        if not self.sku:
            raise ValueError("inventory order line sku cannot be blank")
        return self


class InventorySubstitutionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    sku: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=30)
    equivalent_units: Decimal = Field(
        alias="equivalentUnits", gt=0, le=1_000_000, max_digits=16, decimal_places=9
    )


class InventoryDemandBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    store_id: UUID = Field(alias="storeId")
    sku: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=30)
    quantity: Decimal = Field(gt=0, le=1_000_000, max_digits=16, decimal_places=9)
    allowed_surplus: Decimal = Field(
        default=Decimal(0),
        alias="allowedSurplus",
        ge=0,
        le=1_000_000,
        max_digits=16,
        decimal_places=9,
    )
    needed_from: datetime = Field(alias="neededFrom")
    needed_until: datetime = Field(alias="neededUntil")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=200)
    substitutions: list[InventorySubstitutionBody] = Field(default_factory=list, max_length=20)

    def specification(self) -> InventoryDemandSpec:
        return InventoryDemandSpec(
            self.sku,
            self.unit,
            tuple(
                InventorySubstitution(item.sku.strip(), item.unit.strip(), item.equivalent_units)
                for item in self.substitutions
            ),
        )

    @model_validator(mode="after")
    def normalize(self) -> InventoryDemandBody:
        for name in ("sku", "unit", "source_ref"):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError("inventory demand labels cannot be blank")
            setattr(self, name, value)
        for value in (self.needed_from, self.needed_until):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("inventory demand periods must be timezone aware")
        if self.needed_until < self.needed_from:
            raise ValueError("inventory demand ends before it starts")
        try:
            self.specification()
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        return self


class OrderProposalLineBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    sku: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=30)
    quantity: int = Field(ge=0)
    unit_cost_krw: int = Field(alias="unitCostKrw", ge=0)


class OrderProposalVersionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", gt=0)
    item_lines: list[OrderProposalLineBody] = Field(alias="itemLines", min_length=1)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def _unique_skus(self) -> OrderProposalVersionBody:
        skus = [line.sku for line in self.item_lines]
        if len(skus) != len(set(skus)):
            raise ValueError("proposal version sku must be unique")
        return self


class EcountColumnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=40)
    header: str = Field(min_length=1, max_length=40)


class OrderProposalExportBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    proposal_version: int = Field(alias="proposalVersion", gt=0)
    format: Literal["csv", "text", "ecount_csv"]
    #: P71-F034: 이카운트용 파일의 열 이름과 순서. 없으면 추정 기본값을 쓴다.
    ecount_columns: list[EcountColumnBody] | None = Field(
        default=None, alias="ecountColumns", max_length=8
    )
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def _columns_only_for_ecount(self) -> OrderProposalExportBody:
        if self.ecount_columns is not None and self.format != "ecount_csv":
            raise ValueError("ecountColumns is only valid for the ecount_csv format")
        return self


class ManualOrderAttestationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    proposal_version: int = Field(alias="proposalVersion", gt=0)
    ordered_at: datetime = Field(alias="orderedAt")
    reference: str = Field(min_length=1, max_length=500)
    edited_lines: list[OrderProposalLineBody] = Field(default_factory=list, alias="editedLines")
    expected_arrival: datetime | None = Field(default=None, alias="expectedArrival")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def _aware_times(self) -> ManualOrderAttestationBody:
        for value in (self.ordered_at, self.expected_arrival):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError("manual order times must be timezone-aware")
        return self


class ArrivalLineBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    sku: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=30)
    quantity: Decimal = Field(ge=0, le=1_000_000_000_000, decimal_places=9)


class OrderArrivalEventBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    proposal_version: int = Field(alias="proposalVersion", gt=0)
    arrived_at: datetime = Field(alias="arrivedAt")
    event_type: Literal["received", "partial", "discrepancy"] = Field(alias="eventType")
    received_lines: list[ArrivalLineBody] = Field(alias="receivedLines", min_length=1)
    evidence_ref: str = Field(alias="evidenceRef", min_length=1, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)

    @model_validator(mode="after")
    def _aware_arrival(self) -> OrderArrivalEventBody:
        if self.arrived_at.tzinfo is None or self.arrived_at.utcoffset() is None:
            raise ValueError("arrivedAt must be timezone-aware")
        return self


class RoadmapStageBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    exit_criteria: list[str] = Field(alias="exitCriteria", min_length=1)


class ChecklistRuleBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    metric: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=300)
    minimum: float


class FranchiseRoadmapBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    source_brief_ref: str = Field(alias="sourceBriefRef", min_length=1, max_length=500)
    metrics: dict[str, float]
    stages: list[RoadmapStageBody] = Field(min_length=1)
    checklist_rules: list[ChecklistRuleBody] = Field(default_factory=list, alias="checklistRules")


class InquiryBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    subject: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, alias="idempotencyKey", max_length=200)


class InquiryAssignBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    assignee_actor_id: str | None = Field(default=None, alias="assigneeActorId", max_length=200)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InquiryReplyBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    message: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InquiryReopenBody(BaseModel):
    """다시 열기는 이유를 메시지로 남긴다. 담당자는 서버가 정한다."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    message: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class InquiryTransitionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


@dataclass(frozen=True)
class _StoreAccess:
    store_ids: tuple[str, ...]
    tenant_wide: bool


@dataclass(frozen=True)
class _InboundBalance:
    recorded: Decimal = Decimal(0)
    confirmed: Decimal = Decimal(0)
    disputed: bool = False
    lots: tuple[InboundLot, ...] = ()

    @property
    def potential(self) -> Decimal:
        return self.recorded - self.confirmed


def _stock_number(value: int | Decimal) -> int | str:
    quantity = stock_quantity(Decimal(str(value)), derived=True)
    if quantity == quantity.to_integral_value() and quantity.copy_abs() <= 9_007_199_254_740_991:
        return int(quantity)
    text = format(quantity, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _stock_text(value: Decimal) -> str:
    return str(_stock_number(value))


def _order_proposal_case_projection(
    identity: ProductIdentity,
    *,
    store_id: str,
    proposal_id: str,
    version: dict[str, Any],
    observed_at: datetime,
    transition_ref: str | None = None,
) -> FeatureCaseProjection:
    ownership = resolve_case_ownership(identity.role, actor_id=identity.actor_id)
    return FeatureCaseProjection(
        tenant_id=identity.tenant_id,
        store_id=store_id,
        feature_id="F07",
        primary_capability_id="exe02",
        source_type="order_proposal",
        source_ref=f"order-proposal:{proposal_id}",
        goal_ref="goal:prepare-inventory-order",
        title="재고 발주안 검토",
        kind=ManagerCaseKind.TASK,
        severity=(CaseSeverity.ATTENTION if version.get("warnings") else CaseSeverity.INFO),
        user_attention=UserAttention.DECISION,
        owner_kind=ownership.kind,
        owner_ref=ownership.ref,
        observed_at=observed_at,
        stale_after=observed_at + timedelta(days=7),
        source_watermark=(
            f"order-proposal-v{version['version']}:{version['payload_hash']}"
            + (f":{transition_ref}" if transition_ref is not None else "")
        ),
        confidence=1.0,
        confidence_basis="deterministic_inventory_policy_projection",
        data_source_mode=DataSourceMode(str(version["data_source_mode"])),
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(
            f"order-proposal:{proposal_id}",
            f"order-proposal-version:{proposal_id}:v{version['version']}",
        ),
        evidence_refs=(
            str(version["inventory_watermark"]),
            str(version["demand_watermark"]),
        ),
        next_check_at=observed_at + timedelta(days=1),
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="발주안 검토",
        contributing_capability_refs=(f"int02:demand:{version['demand_watermark']}",),
    )


class PostgresInternalOperationsService:
    """Membership-locked PostgreSQL vertical slice for internal Phase 2 operations."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    def _now(self) -> datetime:
        return self._clock()

    @staticmethod
    def _require_role(identity: ProductIdentity, roles: frozenset[str]) -> None:
        if identity.role not in roles:
            raise PermissionDenied(f"role={identity.role!r} is not permitted")

    @staticmethod
    def _store_access(
        cur: Any, identity: ProductIdentity, requested_store_id: str | None = None
    ) -> _StoreAccess:
        allowed = active_membership_store_ids(cur, identity)
        tenant_wide = is_tenant_wide(identity)
        if not tenant_wide and not allowed:
            raise PermissionDenied("active store membership is required")
        if requested_store_id is not None:
            if not tenant_wide and requested_store_id not in allowed:
                raise PermissionDenied("store is outside the active membership scope")
            require_store_exists(cur, identity, requested_store_id)
            return _StoreAccess((requested_store_id,), tenant_wide)
        if tenant_wide:
            cur.execute(
                "SELECT id::text AS id FROM stores WHERE tenant_id=%s ORDER BY id",
                (identity.tenant_id,),
            )
            allowed = tuple(row["id"] for row in cur.fetchall())
        return _StoreAccess(allowed, tenant_wide)

    @staticmethod
    def _policy_from_row(row: dict[str, Any]) -> InventoryPolicy:
        return InventoryPolicy(
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            item_id=row["sku"],
            unit=row["unit"],
            target_cover_days=row["target_cover_days"],
            safety_stock_units=row["safety_stock_units"],
            lead_time_days=row["lead_time_days"],
            pack_size=row["pack_size"],
            min_order_qty=row["min_order_qty"],
            supplier_id=row["supplier_id"],
            version=row["version"],
            freshness_max_hours=row["freshness_max_hours"],
        )

    @classmethod
    def _latest_policy(
        cls, cur: Any, *, tenant_id: str, store_id: str, sku: str, lock: bool = False
    ) -> InventoryPolicy | None:
        if lock:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"{tenant_id}:inventory-policy:{store_id}:{sku}",),
            )
        cur.execute(
            "SELECT * FROM inventory_policies WHERE tenant_id=%s AND store_id=%s "
            "AND sku=%s ORDER BY version DESC LIMIT 1",
            (tenant_id, store_id, sku),
        )
        row = cur.fetchone()
        return cls._policy_from_row(dict(row)) if row is not None else None

    def create_inventory_policy(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        sku: str,
        expected_version: int,
        unit: str,
        target_cover_days: int,
        safety_stock_units: int,
        lead_time_days: int,
        pack_size: int,
        min_order_qty: int,
        supplier_id: str,
        freshness_max_hours: int,
        idempotency_key: str,
    ) -> InventoryPolicy:
        self._require_role(identity, _WRITE_ROLES)
        if not sku.strip() or len(sku) > 200:
            raise InvalidValue("inventory policy sku must be 1..200 characters")
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    require_store_feature(cur, identity, store_id, feature="F07")
                    current = self._latest_policy(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=store_id,
                        sku=sku,
                        lock=True,
                    )
                    current_version = current.version if current is not None else 0
                    if current_version != expected_version:
                        raise InternalOperationsConflict("inventory policy version conflict")
                    policy = InventoryPolicy(
                        tenant_id=identity.tenant_id,
                        store_id=store_id,
                        item_id=sku,
                        unit=unit,
                        target_cover_days=target_cover_days,
                        safety_stock_units=safety_stock_units,
                        lead_time_days=lead_time_days,
                        pack_size=pack_size,
                        min_order_qty=min_order_qty,
                        supplier_id=supplier_id,
                        version=current_version + 1,
                        freshness_max_hours=freshness_max_hours,
                    )
                    cur.execute(
                        "INSERT INTO inventory_policies("
                        "id,tenant_id,store_id,sku,version,unit,target_cover_days,"
                        "safety_stock_units,lead_time_days,pack_size,min_order_qty,"
                        "supplier_id,freshness_max_hours,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            sku,
                            policy.version,
                            unit,
                            target_cover_days,
                            safety_stock_units,
                            lead_time_days,
                            pack_size,
                            min_order_qty,
                            supplier_id,
                            freshness_max_hours,
                            idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    return policy
        except UniqueViolation as exc:
            raise InternalOperationsConflict("inventory policy already exists") from exc

    def create_inventory_snapshot(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        observed_at: datetime,
        source_mode: str,
        source_watermark: str,
        lines: tuple[InventorySnapshotLine, ...],
        idempotency_key: str,
        snapshot_basis: SnapshotBasis = "unknown",
        expected_ledger_revision: int | None = None,
        included_movement_ids: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        skus = [line.item_id for line in lines]
        if len(skus) != len(set(skus)):
            raise InvalidValue("inventory snapshot sku must be unique")
        if source_mode not in {"USER_INPUT", "CSV"}:
            raise InvalidValue("inventory source mode must be USER_INPUT or CSV")
        if any(line.tenant_id != identity.tenant_id for line in lines):
            raise CrossTenantAccess("inventory snapshot tenant mismatch")
        for line in lines:
            stock_quantity(Decimal(str(line.quantity)))
        payload = [
            {
                "sku": line.item_id,
                "quantity": _stock_number(line.quantity),
                "unit": line.unit,
                "daily_usage_units": line.daily_usage_units,
                "unit_cost_krw": line.unit_cost_krw,
                "confidence": line.confidence,
            }
            for line in lines
        ]
        snapshot_id = str(uuid4())
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        if (
            observed_at.tzinfo is None
            or observed_at.utcoffset() is None
            or observed_at > self._now()
        ):
            raise InvalidValue("inventory count must be an already observed, timezone aware fact")
        if snapshot_basis != "explicit" and included_movement_ids:
            raise InvalidValue("explicit movement references require explicit inclusion basis")
        content_hash = hashlib.sha256(
            json.dumps(
                {
                    "store_id": store_id,
                    "observed_at": observed_at.astimezone(UTC).isoformat(),
                    "source_mode": source_mode,
                    "source_watermark": source_watermark,
                    "lines": payload,
                    "basis": snapshot_basis,
                    "expected_revision": expected_ledger_revision,
                    "included": sorted(included_movement_ids),
                    "actor": identity.actor_id,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    require_store_feature(cur, identity, store_id, feature="F07")
                    head = self._stock_head(cur, identity.tenant_id, store_id)
                    cur.execute(
                        "SELECT s.*,c.request_hash,c.known_revision FROM inventory_snapshots s "
                        "LEFT JOIN inventory_snapshot_coverage c ON c.snapshot_id=s.id "
                        "AND c.tenant_id=s.tenant_id AND c.store_id=s.store_id "
                        "WHERE s.tenant_id=%s AND s.idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    previous = cur.fetchone()
                    if previous is not None:
                        if previous["request_hash"] != content_hash:
                            raise InternalOperationsConflict("inventory count key changed")
                        return {
                            "snapshot_id": str(previous["id"]),
                            "observed_at": previous["observed_at"],
                            "source_mode": previous["source_mode"],
                            "source_watermark": previous["source_watermark"],
                            "line_count": len(previous["lines"]),
                            "ledger_revision": previous["known_revision"],
                        }
                    if expected_ledger_revision is not None and expected_ledger_revision != head:
                        raise InternalOperationsConflict(
                            "inventory movements changed while counting"
                        )
                    if snapshot_basis != "unknown" and head and expected_ledger_revision is None:
                        raise InvalidValue("count inclusion needs the observed movement revision")
                    cur.execute(
                        "INSERT INTO inventory_snapshots("
                        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,"
                        "lines,idempotency_key,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            snapshot_id,
                            identity.tenant_id,
                            store_id,
                            observed_at,
                            source_mode,
                            source_watermark,
                            Jsonb(payload),
                            idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    cur.execute(
                        "INSERT INTO inventory_snapshot_coverage(snapshot_id,tenant_id,store_id,"
                        "known_revision,"
                        "basis,included_refs,request_hash) VALUES (%s,%s,%s,%s,%s,%s::uuid[],%s)",
                        (
                            snapshot_id,
                            identity.tenant_id,
                            store_id,
                            head,
                            snapshot_basis,
                            list(included_movement_ids),
                            content_hash,
                        ),
                    )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("inventory snapshot already exists") from exc
        return {
            "snapshot_id": snapshot_id,
            "observed_at": observed_at,
            "source_mode": source_mode,
            "source_watermark": source_watermark,
            "line_count": len(lines),
            "ledger_revision": head,
        }

    @staticmethod
    def _stock_head(cur: Any, tenant_id: str, store_id: str) -> int:
        cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (tenant_id, store_id))
        cur.execute(
            "SELECT revision FROM inventory_stock_heads WHERE tenant_id=%s AND store_id=%s",
            (tenant_id, store_id),
        )
        row = cur.fetchone()
        return int(row["revision"]) if row else 0

    @staticmethod
    def _movement_item(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "sku": row["sku"],
            "unit": row["unit"],
            "quantity": _stock_text(row["quantity"]),
            "kind": row["kind"],
            "occurred_at": row["occurred_at"],
            "recorded_revision": row["recorded_revision"],
            "source_ref": row["source_ref"],
            "evidence_basis": row["evidence_basis"],
            "conversion_version": row["conversion_version"],
        }

    def record_inventory_movement(
        self, identity: ProductIdentity, *, body: InventoryMovementBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        if body.occurred_at > self._now():
            raise InvalidValue("physical inventory movement cannot be in the future")
        if not all(
            value.strip() for value in (body.sku, body.unit, body.source_ref, body.idempotency_key)
        ):
            raise InvalidValue("stock movement requires nonempty identifiers and unit")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, str(body.store_id))
                require_store_feature(cur, identity, str(body.store_id), feature="F07")
                return self._record_stock_movement(cur, identity, body)

    def _record_stock_movement(
        self,
        cur: Any,
        identity: ProductIdentity,
        body: InventoryMovementBody,
        *,
        basis: Literal["manual", "order_arrival", "reservation_consumption"] = "manual",
    ) -> dict[str, Any]:
        stock_quantity(body.quantity)
        self._stock_head(cur, identity.tenant_id, str(body.store_id))
        payload = {
            "store_id": str(body.store_id),
            "sku": body.sku,
            "unit": body.unit,
            "quantity": _stock_text(body.quantity),
            "kind": body.kind,
            "occurred_at": body.occurred_at.astimezone(UTC).isoformat(),
            "source_ref": body.source_ref,
            "evidence_basis": basis,
            "actor": identity.actor_id,
        }
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        cur.execute(
            "SELECT * FROM inventory_movements WHERE tenant_id=%s AND idempotency_key=%s",
            (identity.tenant_id, body.idempotency_key),
        )
        previous = cur.fetchone()
        if previous is not None:
            if previous["content_hash"] != digest:
                raise InternalOperationsConflict("inventory movement key changed")
            return self._movement_item(dict(previous))
        try:
            cur.execute(
                "INSERT INTO inventory_movements(id,tenant_id,store_id,sku,quantity,unit,kind,"
                "evidence_basis,"
                "occurred_at,source_ref,content_hash,idempotency_key,created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    str(uuid4()),
                    identity.tenant_id,
                    str(body.store_id),
                    body.sku,
                    body.quantity.normalize(),
                    body.unit,
                    body.kind,
                    basis,
                    body.occurred_at,
                    body.source_ref,
                    digest,
                    body.idempotency_key,
                    identity.actor_id,
                ),
            )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("physical inventory source already recorded") from exc
        result = cur.fetchone()
        assert result is not None
        return self._movement_item(dict(result))

    def create_inventory_demand(
        self, identity: ProductIdentity, *, body: InventoryDemandBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        store_id = str(body.store_id)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return inventory_demand_journal.open_demand(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    spec=body.specification(),
                    source_ref=body.source_ref,
                    quantity=body.quantity,
                    allowed_surplus=body.allowed_surplus,
                    needed_from=body.needed_from,
                    needed_until=body.needed_until,
                )

    def list_inventory_demands(
        self, identity: ProductIdentity, *, store_id: str, limit: int = 100, sku: str | None = None
    ) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return inventory_demand_journal.list_demands(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    limit=limit,
                    sku=sku,
                )

    def attach_inventory_order_line(
        self, identity: ProductIdentity, *, demand_id: str, body: InventoryOrderAllocationBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                demand = cur.execute(
                    "SELECT store_id::text FROM inventory_demand_specs "
                    "WHERE tenant_id=%s AND demand_id=%s",
                    (identity.tenant_id, demand_id),
                ).fetchone()
                if demand is None:
                    raise PermissionDenied("inventory demand is outside the current membership")
                store_id = demand["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                proposal_id = str(body.proposal_id)
                if self._proposal_store(cur, identity, proposal_id) != store_id:
                    raise PermissionDenied("demand and order belong to different stores")
                version = self._proposal_version(
                    cur,
                    tenant_id=identity.tenant_id,
                    proposal_id=proposal_id,
                    version=body.proposal_version,
                    lock=True,
                )
                return inventory_demand_journal.attach_order_line(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    demand_id=demand_id,
                    version=version,
                    sku=body.sku,
                    available_at=body.available_at,
                )

    def reallocate_inventory_pending(
        self,
        identity: ProductIdentity,
        *,
        allocation_id: str,
        body: InventoryPendingReallocationBody,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                bound = cur.execute(
                    "SELECT store_id::text FROM inventory_order_allocations "
                    "WHERE tenant_id=%s AND allocation_id=%s UNION ALL "
                    "SELECT store_id::text FROM inventory_pending_reallocations "
                    "WHERE tenant_id=%s AND allocation_id=%s",
                    (identity.tenant_id, allocation_id, identity.tenant_id, allocation_id),
                ).fetchone()
                if bound is None:
                    raise PermissionDenied("pending source is outside the current membership")
                store_id = bound["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return transfer_pending_balance(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    source_allocation_id=allocation_id,
                    target_demand_id=str(body.target_demand_id),
                    expected_pending_quantity=body.expected_pending_quantity,
                    transfer_quantity=body.transfer_quantity,
                    unit=body.unit,
                    source_ref=body.source_ref,
                    idempotency_key=body.idempotency_key,
                )

    def list_inventory_received_surplus(
        self, identity: ProductIdentity, *, store_id: str, sku: str | None = None
    ) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return list_received_surplus(
                    cur, LedgerWriter(identity.tenant_id, store_id, identity.actor_id), sku=sku
                )

    def apportion_inventory_received_stock(
        self, identity: ProductIdentity, *, demand_id: str, body: InventoryReceivedStockBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    "SELECT store_id::text FROM inventory_demand_specs "
                    "WHERE tenant_id=%s AND demand_id=%s",
                    (identity.tenant_id, demand_id),
                ).fetchone()
                if row is None:
                    raise PermissionDenied("inventory demand is outside the current membership")
                store_id = row["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return apportion_received_stock(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    demand_id=demand_id,
                    source_receipt_id=str(body.source_receipt_id),
                    quantity=body.quantity,
                    unit=body.unit,
                    idempotency_key=body.idempotency_key,
                )

    def record_inventory_supplier_event(
        self, identity: ProductIdentity, *, allocation_id: str, body: InventorySupplierEventBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                bound = cur.execute(
                    "SELECT store_id::text FROM inventory_order_allocations "
                    "WHERE tenant_id=%s AND allocation_id=%s",
                    (identity.tenant_id, allocation_id),
                ).fetchone()
                if bound is None:
                    raise PermissionDenied("allocation is outside the current membership")
                store_id = bound["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return record_supplier_event(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    allocation_id=allocation_id,
                    kind=body.kind,
                    quantity=body.quantity,
                    unit=body.unit,
                    occurred_at=body.occurred_at,
                    source_ref=body.source_ref,
                    idempotency_key=body.idempotency_key,
                )

    def record_inventory_delivery_promise(
        self, identity: ProductIdentity, *, allocation_id: str, body: InventoryDeliveryPromiseBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                bound = cur.execute(
                    "SELECT store_id::text FROM inventory_order_allocations "
                    "WHERE tenant_id=%s AND allocation_id=%s",
                    (identity.tenant_id, allocation_id),
                ).fetchone()
                if bound is None:
                    raise PermissionDenied("delivery source is outside the current membership")
                store_id = bound["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                return record_delivery_promise(
                    cur,
                    LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                    allocation_id=allocation_id,
                    expected_arrival=body.expected_arrival,
                    occurred_at=body.occurred_at,
                    source_ref=body.source_ref,
                    idempotency_key=body.idempotency_key,
                )

    def create_stock_reservation(
        self, identity: ProductIdentity, *, body: StockReservationBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        store_id = str(body.store_id)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                self._stock_head(cur, identity.tenant_id, store_id)

                def validate() -> None:
                    data = self.inventory_status_from_cursor(
                        cur, identity, store_id=store_id, sku=body.sku, limit=1
                    )
                    if not data["items"] or data["items"][0]["available_quantity"] is None:
                        raise stock_journal.StockReservationConflict("stock count is unavailable")
                    item = data["items"][0]
                    requested = convert_stock_units(body.quantity, body.unit, item["unit"])
                    if requested > Decimal(item["available_quantity"]):
                        raise stock_journal.StockReservationConflict(
                            "stock hold exceeds availability"
                        )

                reserved = stock_journal.create_reservation(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    actor_id=identity.actor_id,
                    sku=body.sku,
                    quantity=body.quantity,
                    unit=body.unit,
                    expires_at=body.expires_at,
                    source_ref=body.source_ref,
                    idempotency_key=body.idempotency_key,
                    now=self._now(),
                    validate=validate,
                )
                return stock_journal.reservation_item(reserved, now=self._now())

    def list_stock_reservations(
        self, identity: ProductIdentity, *, store_id: str, sku: str | None = None
    ) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                self._stock_head(cur, identity.tenant_id, store_id)
                rows = cur.execute(
                    "SELECT id::text,source_ref FROM inventory_reservations "
                    "WHERE tenant_id=%s AND store_id=%s AND (%s::text IS NULL OR sku=%s) "
                    "ORDER BY created_at DESC,id DESC LIMIT 501",
                    (identity.tenant_id, store_id, sku, sku),
                ).fetchall()
                items = []
                now = self._now()
                for row in rows[:500]:
                    held = stock_journal.load_reservation(
                        cur, identity.tenant_id, store_id, row["id"]
                    )
                    assert held is not None
                    items.append(
                        {
                            **stock_journal.reservation_item(held, now=now),
                            "source_ref": row["source_ref"],
                        }
                    )
                return {"items": items, "truncated": len(rows) > 500, "external_effect": False}

    def record_stock_reservation_event(
        self, identity: ProductIdentity, *, reservation_id: str, body: StockReservationEventBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    "SELECT store_id::text FROM inventory_reservations "
                    "WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, reservation_id),
                ).fetchone()
                if row is None:
                    raise PermissionDenied("stock reservation is outside the current membership")
                store_id = row["store_id"]
                self._store_access(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F07")
                self._stock_head(cur, identity.tenant_id, store_id)
                item, replayed = stock_journal.record_event(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    actor_id=identity.actor_id,
                    command=ReservationCommand(
                        reservation_id,
                        identity.tenant_id,
                        store_id,
                        body.kind,
                        body.quantity,
                        body.unit,
                        body.occurred_at,
                    ),
                    source_ref=body.source_ref,
                    idempotency_key=body.idempotency_key,
                    now=self._now(),
                )
                if not replayed and body.kind == "consume":
                    self._record_stock_movement(
                        cur,
                        identity,
                        InventoryMovementBody(
                            storeId=UUID(store_id),
                            sku=item["sku"],
                            quantity=-body.quantity,
                            unit=body.unit,
                            kind="sale",
                            occurredAt=body.occurred_at,
                            sourceRef=f"state:inventory_reservation_events:{item['id']}",
                            idempotencyKey=f"stock-consume:{item['id']}",
                        ),
                        basis="reservation_consumption",
                    )
                return item

    def inventory_status(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        sku: str | None = None,
        limit: int = 500,
        after_sku: str | None = None,
        expected_state_ref: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.inventory_status_from_cursor(
                    cur,
                    identity,
                    store_id=store_id,
                    sku=sku,
                    limit=limit,
                    after_sku=after_sku,
                    expected_state_ref=expected_state_ref,
                )

    def inventory_status_from_cursor(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        sku: str | None = None,
        limit: int = 500,
        after_sku: str | None = None,
        expected_state_ref: str | None = None,
    ) -> dict[str, Any]:
        """Use the same locked reconciliation for API, manager and transaction callers."""
        self._require_role(identity, _READ_ROLES)
        if type(limit) is not int or not 1 <= limit <= 500:
            raise InvalidValue("inventory read limit must be 1..500")
        if after_sku is not None and (
            not isinstance(after_sku, str)
            or not after_sku.strip()
            or len(after_sku) > 200
            or expected_state_ref is None
            or sku is not None
        ):
            raise InvalidValue("inventory continuation requires its state reference and last sku")
        if expected_state_ref is not None and (
            not isinstance(expected_state_ref, str)
            or len(expected_state_ref) != 64
            or any(char not in "0123456789abcdef" for char in expected_state_ref)
        ):
            raise InvalidValue("inventory continuation state reference must be a SHA-256")
        if sku is not None:
            if not isinstance(sku, str) or not sku.strip() or len(sku) > 200:
                raise InvalidValue("inventory read sku must be 1..200 characters")
            sku = sku.strip()
        self._store_access(cur, identity, store_id)
        require_store_feature(cur, identity, store_id, feature="F07")
        head = self._stock_head(cur, identity.tenant_id, store_id)
        now = self._now()
        cur.execute(
            "WITH latest AS (SELECT DISTINCT ON (e.line->>'sku') "
            "s.id,s.tenant_id,s.store_id,s.observed_at,s.created_at,s.source_mode,s.source_watermark,"
            "c.known_revision,c.basis,c.included_refs,e.line AS counted_line "
            "FROM inventory_snapshots s "
            "CROSS JOIN LATERAL jsonb_array_elements(s.lines) AS e(line) "
            "LEFT JOIN inventory_snapshot_coverage c ON c.tenant_id=s.tenant_id "
            "AND c.store_id=s.store_id AND c.snapshot_id=s.id "
            "WHERE s.tenant_id=%s AND s.store_id=%s "
            "AND (%s::text IS NULL OR e.line->>'sku'=%s) "
            "ORDER BY e.line->>'sku',s.observed_at DESC,s.created_at DESC,s.id DESC) "
            "SELECT * FROM latest "
            "ORDER BY counted_line->>'sku' COLLATE \"C\" LIMIT 10001",
            (identity.tenant_id, store_id, sku, sku),
        )
        counts = cur.fetchall()
        if len(counts) > 10000:
            raise InvalidValue("inventory catalog exceeds 10000 items; query a specific sku")
        total = len(counts)
        state_ref = inventory_read_state(
            cur,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            counts=counts,
            head=head,
            now=now,
        )
        if expected_state_ref is not None and expected_state_ref != state_ref:
            raise InternalOperationsConflict("inventory source changed; restart the catalog read")
        if after_sku is not None and not any(
            row["counted_line"]["sku"] == after_sku for row in counts
        ):
            raise InvalidValue("inventory continuation must follow an existing sku")
        remaining = [
            row for row in counts if after_sku is None or row["counted_line"]["sku"] > after_sku
        ]
        counts = remaining[:limit]
        next_after_sku = counts[-1]["counted_line"]["sku"] if len(remaining) > limit else None
        if not counts:
            return {
                "store_id": store_id,
                "snapshot": None,
                "items": [],
                "ledger_revision": head,
                "stock_state": "page_end" if total else "snapshot_missing",
                "requested_sku": sku,
                "recorded_sku_count": total,
                "state_ref": state_ref,
                "page_start_after": after_sku,
                "next_after_sku": None,
                "truncated": False,
                "catalog_complete": total == 0 and sku is None and after_sku is None,
                "source_count": 0,
                "snapshot_scope": "latest_per_recorded_sku",
                "projection_business_date": now.astimezone(KST).date().isoformat(),
                "time_zone": "Asia/Seoul",
                "delivery_evidence_level": "LOCAL_INTEGRATED",
                "data_source_mode": None,
                "effect_capability": "PROPOSAL_ONLY",
            }
        snapshot = max(
            counts, key=lambda row: (row["observed_at"], row["created_at"], str(row["id"]))
        )
        raw_lines = [row["counted_line"] for row in counts]
        counts_by_sku = {row["counted_line"]["sku"]: row for row in counts}
        count_args = [
            value
            for row in counts
            for value in (
                row["counted_line"]["sku"],
                row["basis"] or "unknown",
                row["known_revision"] or 0,
                row["observed_at"],
            )
        ]
        # Only SQL placeholders are constructed; all names and evidence remain bound values.
        count_values = ",".join("(%s,%s,%s,%s::timestamptz)" for _ in counts)
        cur.execute(
            "SELECT m.* FROM inventory_movements m JOIN (VALUES " + count_values + ") "
            "AS c(sku,basis,known_revision,observed_at) ON c.sku=m.sku "
            "WHERE m.tenant_id=%s AND m.store_id=%s AND NOT (c.basis='physical_count' "
            "AND m.recorded_revision<=c.known_revision AND m.occurred_at<=c.observed_at) "
            "ORDER BY m.recorded_revision LIMIT 10001",
            (*count_args, identity.tenant_id, store_id),
        )
        movement_rows = cur.fetchall()
        # shortcut: >10k events need a new count; use a SQL fold at that volume.
        window_exceeded = len(movement_rows) > 10000
        grouped: dict[str, list[StockMovement]] = defaultdict(list)
        if not window_exceeded:
            for row in movement_rows:
                grouped[row["sku"]].append(
                    StockMovement(
                        str(row["id"]),
                        str(row["tenant_id"]),
                        str(row["store_id"]),
                        row["sku"],
                        row["quantity"],
                        row["unit"],
                        row["occurred_at"],
                        row["recorded_revision"],
                    )
                )
        policies = {
            raw["sku"]: self._policy_from_row(dict(raw))
            for raw in cur.execute(
                "SELECT DISTINCT ON (sku) * FROM inventory_policies "
                "WHERE tenant_id=%s AND store_id=%s ORDER BY sku,version DESC",
                (identity.tenant_id, store_id),
            ).fetchall()
        }
        cur.execute(
            "WITH active AS (SELECT r.id,r.sku,r.unit,r.expires_at,"
            "r.quantity-coalesce(sum(e.allocated_quantity),0) AS remaining "
            "FROM inventory_reservations r LEFT JOIN inventory_reservation_events e "
            "ON e.tenant_id=r.tenant_id AND e.reservation_id=r.id "
            "WHERE r.tenant_id=%s AND r.store_id=%s AND r.sku=ANY(%s::text[]) "
            "AND r.created_at<=%s AND r.expires_at>%s GROUP BY r.id) "
            "SELECT sku,unit,sum(remaining) AS quantity,count(*) AS reservation_count,"
            "(array_agg(id::text ORDER BY id))[1:20] AS refs,"
            "encode(sha256(convert_to(jsonb_agg(jsonb_build_array("
            "id,remaining,extract(epoch from expires_at)) "
            "ORDER BY id)::text,'UTF8')),'hex') AS signature "
            "FROM active WHERE remaining>0 GROUP BY sku,unit ORDER BY sku,unit",
            (identity.tenant_id, store_id, [line["sku"] for line in raw_lines], now, now),
        )
        held_by_sku: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for held in cur.fetchall():
            held_by_sku[held["sku"]].append(dict(held))
        inbound = self._inbound_supply(
            cur,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            received_through={row["counted_line"]["sku"]: row["observed_at"] for row in counts},
        )
        items: list[dict[str, Any]] = []
        for raw in raw_lines:
            counted = counts_by_sku[raw["sku"]]
            known = counted["known_revision"] or 0
            basis = counted["basis"] or "unknown"
            included = frozenset(str(ref) for ref in counted["included_refs"] or ())
            observed_at = counted["observed_at"]
            base_quantity = Decimal(str(raw["quantity"]))
            count = StockSnapshot(
                str(snapshot["tenant_id"]),
                str(snapshot["store_id"]),
                raw["sku"],
                base_quantity,
                raw["unit"],
                observed_at,
                known,
                cast(Literal["physical_count", "explicit", "unknown"], basis),
                included,
            )
            state = "movement_window_exceeded" if window_exceeded else "complete"
            available = None
            on_hand: Decimal | None = None
            reserved: Decimal | None = Decimal(0)
            reservation_rows = held_by_sku.get(raw["sku"], [])
            try:
                with localcontext() as context:
                    context.prec = 48
                    reserved = sum(
                        (
                            convert_stock_units(row["quantity"], row["unit"], raw["unit"])
                            for row in reservation_rows
                        ),
                        Decimal(0),
                    )
            except InvalidValue:
                reserved = None
            uncertain: tuple[str, ...] = ()
            if not window_exceeded:
                try:
                    balance = reconcile_stock(
                        count,
                        tuple(grouped.get(raw["sku"], ())),
                        reserved=reserved if reserved is not None else Decimal(0),
                    )
                    state, available, uncertain = (
                        balance.state,
                        balance.available,
                        balance.uncertain_refs,
                    )
                    on_hand = balance.on_hand
                    if reserved is None and state == "complete":
                        state, available = "reservation_unit_unknown", None
                except InvalidValue:
                    state = "unit_conversion_unavailable"
            if observed_at > now:
                state, available, on_hand = "future_snapshot", None, None
            movement_net = None
            if on_hand is not None:
                with localcontext() as precision:
                    precision.prec = 48
                    movement_net = on_hand - base_quantity
            item: dict[str, Any] = {
                "sku": raw["sku"],
                "snapshot_ref": f"state:inventory_snapshots:{counted['id']}",
                "observed_at": observed_at.astimezone(KST).isoformat(),
                "source_mode": counted["source_mode"],
                "unit": raw["unit"],
                "quantity": _stock_number(available) if available is not None else None,
                "snapshot_quantity": _stock_text(base_quantity),
                "movement_net_quantity": _stock_text(movement_net)
                if movement_net is not None
                else None,
                "known_on_hand_quantity": _stock_text(on_hand) if on_hand is not None else None,
                "available_quantity": _stock_text(available) if available is not None else None,
                "reserved_quantity": _stock_text(reserved) if reserved is not None else None,
                "reservation_count": sum(row["reservation_count"] for row in reservation_rows),
                "reservation_refs": [
                    f"state:inventory_reservations:{ref}"
                    for row in reservation_rows
                    for ref in row["refs"]
                ][:20],
                "reservation_signature": hashlib.sha256(
                    json.dumps([row["signature"] for row in reservation_rows]).encode()
                ).hexdigest(),
                "stock_state": state,
                "uncertain_movement_count": len(uncertain),
                "uncertain_movement_refs": list(uncertain[:20]),
                "conversion_version": CONVERSION_VERSION,
                "status": "blocked",
                "recommended_quantity": None,
                "expected_cost_krw": None,
                "warnings": [],
            }
            policy = policies.get(raw["sku"])
            if policy is None:
                item["warnings"] = ["policy_missing"]
                if state != "complete":
                    item["warnings"].append(state)
            elif available is None:
                item["warnings"] = [state]
                item["policy_version"] = policy.version
            else:
                pending_supply: _InboundBalance | None = None
                calculation_warning = "unit_conversion_unavailable"
                try:
                    pending_supply = self._inbound_for(inbound, raw["sku"], policy.unit)
                    line = InventorySnapshotLine(
                        identity.tenant_id,
                        raw["sku"],
                        available,
                        raw["unit"],
                        raw["daily_usage_units"],
                        raw["unit_cost_krw"],
                        raw["confidence"],
                    )
                    projection = recommend_order_with_policy(
                        tenant_id=identity.tenant_id,
                        inventory=line,
                        policy=policy,
                        as_of=now.astimezone(KST).date(),
                        confirmed_inbound=pending_supply.confirmed,
                        potential_inbound=pending_supply.potential,
                        inbound_lots=pending_supply.lots,
                    )
                    calculation_warning = "forecast_horizon_unavailable"
                    timing = self._supply_timing(
                        pending_supply,
                        policy,
                        now.astimezone(KST).date(),
                        projection.formula_inputs,
                        observed_at=now,
                    )
                except InvalidValue:
                    item["warnings"] = [
                        "supply_unit_conversion_unavailable"
                        if pending_supply is None
                        else calculation_warning
                    ]
                else:
                    stale = now > observed_at + timedelta(hours=policy.freshness_max_hours)
                    item.update(
                        {
                            "policy_version": projection.policy_version,
                            "supplier_id": projection.supplier_id,
                            "depletion_on": projection.depletion_on.isoformat()
                            if projection.depletion_on
                            else None,
                            "reorder_on": projection.reorder_on.isoformat()
                            if projection.reorder_on
                            else None,
                            "recommended_quantity": projection.recommended_quantity,
                            "expected_cost_krw": projection.expected_cost_krw,
                            "formula_inputs": {
                                k: _stock_number(v) for k, v in projection.formula_inputs.items()
                            },
                            "rounding_reason": projection.rounding_reason,
                            "status": "blocked" if stale else "proposal_ready",
                            "supply_reconciliation_required": pending_supply.disputed,
                            "supply_timing": timing,
                            "warnings": (["inventory_stale"] if stale else [])
                            + (
                                ["supplier_confirmation_pending"]
                                if projection.formula_inputs["potential_inbound"] > 0
                                else []
                            )
                            + (["supplier_delivery_discrepancy"] if pending_supply.disputed else [])
                            + (
                                ["supplier_delivery_timing_unverified"]
                                if self._has_unverified_timing(timing)
                                else []
                            ),
                        }
                    )
            items.append(item)
        return {
            "store_id": store_id,
            "ledger_revision": head,
            "projection_business_date": now.astimezone(KST).date().isoformat(),
            "time_zone": "Asia/Seoul",
            "requested_sku": sku,
            "recorded_sku_count": total,
            "truncated": next_after_sku is not None,
            "catalog_complete": sku is None and after_sku is None and total == len(counts),
            "state_ref": state_ref,
            "page_start_after": after_sku,
            "next_after_sku": next_after_sku,
            "snapshot_scope": "latest_per_recorded_sku",
            "source_count": len({str(row["id"]) for row in counts}),
            "snapshot": {
                "id": str(snapshot["id"]),
                "observed_at": snapshot["observed_at"],
                "source_mode": snapshot["source_mode"],
                "source_watermark": snapshot["source_watermark"],
                "known_ledger_revision": snapshot["known_revision"] or 0,
                "inclusion_basis": snapshot["basis"] or "unknown",
            },
            "items": items,
            "delivery_evidence_level": "LOCAL_INTEGRATED",
            "data_source_mode": snapshot["source_mode"],
            "effect_capability": "PROPOSAL_ONLY",
        }

    def save_store_metrics(
        self,
        identity: ProductIdentity,
        *,
        kpi: StoreKpi,
        measured_at: datetime,
        source_ref: str,
        period: ComparisonPeriod | None = None,
    ) -> None:
        self._require_role(identity, _WRITE_ROLES)
        if kpi.tenant_id != identity.tenant_id:
            raise CrossTenantAccess("metric tenant mismatch")
        if period is None:
            measured_day = measured_at.astimezone(KST).date()
            period = ComparisonPeriod(measured_day, measured_day)
        measurements = (
            ("fulfillment_rate", kpi.fulfillment_rate),
            ("sales_krw", kpi.sales_krw),
            ("claims", kpi.claims),
        )
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, kpi.store_id)
                    for metric, value in measurements:
                        cur.execute(
                            "INSERT INTO store_metrics("
                            "id, tenant_id, store_id, metric, value, measured_at, source_ref, "
                            "period_start, period_end) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                str(uuid4()),
                                identity.tenant_id,
                                kpi.store_id,
                                metric,
                                value,
                                measured_at,
                                source_ref,
                                period.start,
                                period.end,
                            ),
                        )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("metric measurement already exists") from exc

    def monitor_snapshot(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
        period: ComparisonPeriod | None = None,
    ) -> StoreComparison:
        """한 기간으로 고정한 지점 비교를 만든다.

        기간을 주지 않으면 권한 범위 안에서 지표가 있는 가장 최근 기간 하나를 고른다.
        지표별로 따로 최신 값을 고르지 않으므로 서로 다른 기간이 섞이지 않는다.
        """
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                access = self._store_access(cur, identity, store_id)
                if not access.store_ids:
                    return build_store_comparison(identity.tenant_id, (), period, {})
                if period is None:
                    cur.execute(
                        f"SELECT {_METRIC_PERIOD_START} AS period_start, "
                        f"{_METRIC_PERIOD_END} AS period_end FROM store_metrics "
                        "WHERE tenant_id=%s AND store_id=ANY(%s::uuid[]) "
                        "ORDER BY 2 DESC, 1 DESC LIMIT 1",
                        (identity.tenant_id, list(access.store_ids)),
                    )
                    latest = cur.fetchone()
                    if latest is not None:
                        period = ComparisonPeriod(latest["period_start"], latest["period_end"])
                rows: list[dict[str, Any]] = []
                if period is not None:
                    cur.execute(
                        "SELECT DISTINCT ON (store_id, metric) store_id::text AS store_id, "
                        "metric, value FROM store_metrics "
                        "WHERE tenant_id=%s AND store_id=ANY(%s::uuid[]) "
                        f"AND {_METRIC_PERIOD_START}=%s AND {_METRIC_PERIOD_END}=%s "
                        "ORDER BY store_id, metric, measured_at DESC, id DESC",
                        (identity.tenant_id, list(access.store_ids), period.start, period.end),
                    )
                    rows = [dict(row) for row in cur.fetchall()]
        values: dict[str, dict[str, float]] = {}
        for row in rows:
            if row["metric"] in REQUIRED_METRICS:
                values.setdefault(row["store_id"], {})[row["metric"]] = float(row["value"])
        return build_store_comparison(identity.tenant_id, access.store_ids, period, values)

    def create_demand_forecast(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        pos_samples: tuple[DemandSample, ...],
        user_samples: tuple[DemandSample, ...],
        quality_threshold: float,
        units_per_staff: int,
        order_days: int,
        season_multiplier: float,
        horizon: str,
        training_cutoff: date | None = None,
        target_start: date | None = None,
    ) -> DemandForecast:
        self._require_role(identity, _WRITE_ROLES)
        issued_at = self._now()
        today = issued_at.astimezone(KST).date()
        cutoff = training_cutoff or today
        if cutoff > today:
            raise InvalidValue("training cutoff cannot be in the future")
        period = ForecastPeriod(
            cutoff, target_start or cutoff + timedelta(days=1), order_days, horizon
        )
        # A future observation cannot leak through an unused fallback input either.
        period.validate_dates(tuple(sample.observed_on for sample in pos_samples))
        period.validate_dates(tuple(sample.observed_on for sample in user_samples))
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                forecast = run_demand_forecast(
                    identity.tenant_id,
                    pos_samples,
                    user_samples,
                    quality_threshold=quality_threshold,
                    units_per_staff=units_per_staff,
                    order_days=order_days,
                    season_multiplier=season_multiplier,
                )
                samples = pos_samples if forecast.source == "pos" else user_samples
                forecast = replace(
                    forecast,
                    forecast_id=str(uuid4()),
                    issued_at=issued_at,
                    target_start=period.target_start,
                    target_end=period.target_end,
                    training_cutoff=cutoff,
                    date_coverage=period.validate_dates(
                        tuple(sample.observed_on for sample in samples)
                    ),
                )
                payload = _forecast_item(forecast)
                cur.execute(
                    "INSERT INTO forecasts("
                    "id, tenant_id, store_id, type, horizon, value, quality_score, "
                    "data_source, payload) VALUES (%s,%s,%s,'demand',%s,%s,%s,%s,%s)",
                    (
                        forecast.forecast_id,
                        identity.tenant_id,
                        store_id,
                        horizon,
                        forecast.expected_units,
                        forecast.data_quality,
                        forecast.source,
                        Jsonb(payload),
                    ),
                )
                return forecast

    def list_demand_forecasts(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT f.*,e.relative_error::float8 AS measured_error,"
                    "e.id::text AS evaluation_id, "
                    "e.revision AS evaluation_revision,e.actual_units,e.absolute_error_units "
                    "FROM forecasts f LEFT JOIN LATERAL (SELECT * FROM forecast_evaluations e "
                    "WHERE e.tenant_id=f.tenant_id AND e.store_id=f.store_id "
                    "AND e.forecast_id=f.id "
                    "ORDER BY e.revision DESC LIMIT 1) e ON true "
                    "WHERE f.tenant_id=%s AND f.store_id=%s "
                    "AND f.type='demand' ORDER BY f.created_at DESC, f.id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                rows = [dict(row) for row in cur.fetchall()]
                for row in rows:
                    if row["evaluation_id"] is not None:
                        row["payload"] = {
                            **row["payload"],
                            "forecast_error": row.pop("measured_error"),
                            "evaluation_ref": f"state:forecast_evaluations:{row['evaluation_id']}",
                            "evaluation_revision": row["evaluation_revision"],
                            "actual_units": row["actual_units"],
                            "absolute_error_units": row["absolute_error_units"],
                            "actuals_basis": "owner_entered_daily_totals",
                        }
                return rows

    def record_forecast_actuals(
        self, identity: ProductIdentity, *, forecast_id: str, body: ForecastActualsBody
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        actuals = sorted((item.day, item.units) for item in body.actuals)
        payload = {
            "source_ref": body.source_ref,
            "actuals": [{"day": day.isoformat(), "units": units} for day, units in actuals],
        }
        content_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"forecast-actuals:{identity.tenant_id}:{body.idempotency_key}",),
                )
                cur.execute(
                    "SELECT * FROM forecasts WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, forecast_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("forecast is outside current scope")
                self._store_access(cur, identity, str(row["store_id"]))
                cur.execute(
                    "SELECT *,relative_error::float8 AS relative_error "
                    "FROM forecast_evaluations WHERE tenant_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                previous = cur.fetchone()
                if previous is not None:
                    if (
                        str(previous["forecast_id"]) != forecast_id
                        or previous["content_hash"] != content_hash
                    ):
                        raise InternalOperationsConflict("forecast actuals key changed")
                    return dict(previous)
                stored = row["payload"] or {}
                if (
                    stored.get("payload_version", 0) < 3
                    or stored.get("date_coverage") != "all"
                    or not stored["active"]
                ):
                    raise InvalidValue("forecast lacks dated daily training evidence")
                period = ForecastPeriod(
                    date.fromisoformat(stored["training_cutoff"]),
                    date.fromisoformat(stored["target_start"]),
                    stored["horizon_days"],
                    row["horizon"],
                )
                error = evaluate_forecast(
                    period,
                    stored["order_units"],
                    tuple(actuals),
                    completed_on=self._now().astimezone(KST).date(),
                )
                cur.execute(
                    "SELECT coalesce(max(revision),0)+1 AS next FROM forecast_evaluations "
                    "WHERE tenant_id=%s AND forecast_id=%s",
                    (identity.tenant_id, forecast_id),
                )
                next_revision = cur.fetchone()
                assert next_revision is not None
                revision = next_revision["next"]
                cur.execute(
                    "INSERT INTO forecast_evaluations(id,tenant_id,store_id,forecast_id,revision,"
                    "predicted_units,actual_units,actuals,source_ref,content_hash,"
                    "idempotency_key,created_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "RETURNING *,relative_error::float8 AS relative_error",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        row["store_id"],
                        forecast_id,
                        revision,
                        stored["order_units"],
                        error.actual_units,
                        Jsonb(payload["actuals"]),
                        body.source_ref,
                        content_hash,
                        body.idempotency_key,
                        identity.actor_id,
                    ),
                )
                result = cur.fetchone()
                assert result is not None
                return dict(result)

    def create_order_recommendation(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        name: str,
        inventory: InventoryPosition,
        as_of: date,
        idempotency_key: str,
    ) -> tuple[str, OrderRecommendation, dict[str, Any]]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    require_store_feature(cur, identity, store_id, feature="F07")
                    policy = self._latest_policy(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=store_id,
                        sku=inventory.item_id,
                    )
                    timing: dict[str, str | bool] | None = None
                    if policy is None:
                        recommendation = recommend_order(
                            tenant_id=identity.tenant_id,
                            inventory=inventory,
                            as_of=as_of,
                        )
                        supplier_id = "manual"
                        unit = "ea"
                        policy_versions: dict[str, int] = {}
                        warnings = ["policy_missing", "unit_conversion_unavailable"]
                        formula_inputs: dict[str, int | str] = {}
                        rounding_reason = "legacy_unpacked_recommendation"
                    else:
                        inbound = self._inbound_supply(
                            cur,
                            tenant_id=identity.tenant_id,
                            store_id=store_id,
                            received_through=None,
                        )
                        pending_supply = self._inbound_for(inbound, inventory.item_id, policy.unit)
                        projection = recommend_order_with_policy(
                            tenant_id=identity.tenant_id,
                            inventory=InventorySnapshotLine(
                                tenant_id=identity.tenant_id,
                                item_id=inventory.item_id,
                                quantity=inventory.on_hand_units,
                                unit=policy.unit,
                                daily_usage_units=inventory.daily_usage_units,
                                unit_cost_krw=inventory.unit_cost_krw,
                                confidence=1,
                            ),
                            policy=policy,
                            as_of=as_of,
                            confirmed_inbound=pending_supply.confirmed,
                            potential_inbound=pending_supply.potential,
                            inbound_lots=pending_supply.lots,
                        )
                        timing = self._supply_timing(
                            pending_supply,
                            policy,
                            as_of,
                            projection.formula_inputs,
                            observed_at=self._now(),
                        )
                        recommendation = OrderRecommendation(
                            tenant_id=identity.tenant_id,
                            item_id=inventory.item_id,
                            depletion_on=projection.depletion_on,
                            reorder_on=projection.reorder_on,
                            quantity=projection.recommended_quantity,
                            unit_cost_krw=inventory.unit_cost_krw,
                        )
                        supplier_id = policy.supplier_id
                        unit = policy.unit
                        policy_versions = {inventory.item_id: policy.version}
                        warnings = (
                            ["supplier_confirmation_pending"]
                            if projection.formula_inputs["potential_inbound"] > 0
                            else []
                        ) + (["supplier_delivery_discrepancy"] if pending_supply.disputed else [])
                        if self._has_unverified_timing(timing):
                            warnings.append("supplier_delivery_timing_unverified")
                        formula_inputs = {
                            k: _stock_number(v) for k, v in projection.formula_inputs.items()
                        }
                        rounding_reason = projection.rounding_reason
                    proposal = _recommendation_item(recommendation)
                    proposal.update(
                        {
                            "daily_usage_units": inventory.daily_usage_units,
                            "lead_time_days": inventory.lead_time_days,
                            "target_cover_days": inventory.target_cover_days,
                            "proposal_only": True,
                            "external_effect": False,
                            "execution_performed": False,
                            "actual_order_contract": "A2",
                            "effect_capability": "PROPOSAL_ONLY",
                            "supplier_id": supplier_id,
                            "unit": unit,
                            "policy_versions": policy_versions,
                            "warnings": warnings,
                            "formula_inputs": formula_inputs,
                            "supply_timing": timing,
                            "rounding_reason": rounding_reason,
                        }
                    )
                    cur.execute(
                        "INSERT INTO inventory_items("
                        "id, tenant_id, store_id, sku, name, on_hand, unit_cost_krw) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (tenant_id, store_id, sku) DO UPDATE SET "
                        "name=EXCLUDED.name, on_hand=EXCLUDED.on_hand, "
                        "unit_cost_krw=EXCLUDED.unit_cost_krw, updated_at=now()",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            inventory.item_id,
                            name,
                            inventory.on_hand_units,
                            inventory.unit_cost_krw,
                        ),
                    )
                    proposal_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO orders("
                        "id, tenant_id, store_id, item, qty, recommended_at, status, "
                        "amount_krw, idempotency_key, proposal) "
                        "VALUES (%s,%s,%s,%s,%s,%s,'recommended',%s,%s,%s)",
                        (
                            proposal_id,
                            identity.tenant_id,
                            store_id,
                            inventory.item_id,
                            recommendation.quantity,
                            datetime.combine(as_of, time.min, tzinfo=UTC),
                            recommendation.total_amount_krw,
                            idempotency_key,
                            Jsonb(proposal),
                        ),
                    )
                    item_lines = [
                        {
                            "sku": inventory.item_id,
                            "unit": unit,
                            "quantity": recommendation.quantity,
                            "unit_cost_krw": recommendation.unit_cost_krw,
                            "total_krw": recommendation.total_amount_krw,
                            "formula_inputs": formula_inputs,
                            "supply_timing": timing,
                            "rounding_reason": rounding_reason,
                        }
                    ]
                    version_payload = {
                        "proposal_id": proposal_id,
                        "version": 1,
                        "supplier_id": supplier_id,
                        "item_lines": item_lines,
                        "expected_cost_krw": recommendation.total_amount_krw,
                        "policy_versions": policy_versions,
                        "inventory_watermark": f"input:{idempotency_key}",
                        "demand_watermark": (
                            f"user:{as_of.isoformat()}:{inventory.daily_usage_units}"
                        ),
                        "warnings": warnings,
                        "delivery_evidence_level": "LOCAL_INTEGRATED",
                        "data_source_mode": "USER_INPUT",
                        "effect_capability": "PROPOSAL_ONLY",
                        "actual_order_contract": "A2",
                    }
                    payload_hash = canonical_payload_hash(version_payload)
                    cur.execute(
                        "INSERT INTO order_proposal_versions("
                        "id,tenant_id,store_id,proposal_id,version,supplier_id,item_lines,"
                        "expected_cost_krw,policy_versions,inventory_watermark,demand_watermark,"
                        "warnings,data_source_mode,payload_hash,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s,%s,'USER_INPUT',%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            proposal_id,
                            supplier_id,
                            Jsonb(item_lines),
                            recommendation.total_amount_krw,
                            Jsonb(policy_versions),
                            version_payload["inventory_watermark"],
                            version_payload["demand_watermark"],
                            warnings,
                            payload_hash,
                            f"proposal-version:{idempotency_key}",
                            identity.actor_id,
                        ),
                    )
                    result = (
                        proposal_id,
                        recommendation,
                        {
                            **version_payload,
                            "payload_hash": payload_hash,
                        },
                    )
                    # 제안 원장과 매니저 Case는 같은 트랜잭션에서 확정한다(RM-06).
                    # 따로 확정하면 그 사이 실패에서 제안만 남고 Case가 없다.
                    self._case_projector.project_in_transaction(
                        cur,
                        _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=result[2],
                            observed_at=self._now(),
                        ),
                        scope,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                    )
        except UniqueViolation as exc:
            raise InternalOperationsConflict(
                "order recommendation idempotency key already exists"
            ) from exc
        return result

    def list_order_recommendations(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT o.*,v.version AS proposal_version,v.payload_hash,"
                    "v.delivery_evidence_level,v.data_source_mode,v.effect_capability,"
                    "v.actual_order_contract FROM orders o "
                    "LEFT JOIN LATERAL (SELECT * FROM order_proposal_versions pv "
                    "WHERE pv.tenant_id=o.tenant_id AND pv.store_id=o.store_id "
                    "AND pv.proposal_id=o.id ORDER BY pv.version DESC LIMIT 1) v ON true "
                    "WHERE o.tenant_id=%s AND o.store_id=%s AND o.status='recommended' "
                    "ORDER BY o.recommended_at DESC,o.id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [dict(row) for row in cur.fetchall()]

    def _proposal_store(
        self,
        cur: Any,
        identity: ProductIdentity,
        proposal_id: str,
        *,
        require_paid: bool = True,
    ) -> str:
        """발주안이 속한 매장을 정한다. 쓰기 경로는 유료 자격(F07)까지 확인한다.

        보관된 발주안의 조회(`require_paid=False`)는 해지 뒤에도 읽히게 둔다.
        """
        cur.execute(
            "SELECT store_id::text FROM orders WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, proposal_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("order proposal is outside tenant scope")
        store_id = row["store_id"]
        self._store_access(cur, identity, store_id)
        if require_paid:
            require_store_feature(cur, identity, store_id, feature="F07")
        return store_id

    @staticmethod
    def _proposal_version(
        cur: Any, *, tenant_id: str, proposal_id: str, version: int, lock: bool = False
    ) -> dict[str, Any]:
        if lock:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"{tenant_id}:order-proposal:{proposal_id}",),
            )
        cur.execute(
            "SELECT * FROM order_proposal_versions WHERE tenant_id=%s "
            "AND proposal_id=%s AND version=%s",
            (tenant_id, proposal_id, version),
        )
        row = cur.fetchone()
        if row is None:
            raise InvalidValue("unknown order proposal version")
        return dict(row)

    @staticmethod
    def _inbound_for(
        balances: dict[tuple[str, str], _InboundBalance], sku: str, unit: str
    ) -> _InboundBalance:
        with localcontext() as context:
            context.prec = 48
            recorded, confirmed = Decimal(0), Decimal(0)
            disputed = False
            lots: list[InboundLot] = []
            for (source_sku, source_unit), balance in balances.items():
                if source_sku != sku:
                    continue
                disputed |= balance.disputed
                if balance.recorded == 0:
                    continue
                recorded += convert_stock_units(balance.recorded, source_unit, unit)
                confirmed += convert_stock_units(balance.confirmed, source_unit, unit)
                lots.extend(
                    InboundLot(
                        convert_stock_units(lot.quantity, source_unit, unit),
                        convert_stock_units(lot.confirmed, source_unit, unit),
                        lot.expected_at,
                        assigned_from=lot.assigned_from,
                        assigned_quantity=convert_stock_units(
                            lot.assigned_quantity, source_unit, unit
                        ),
                        assigned_confirmed=convert_stock_units(
                            lot.assigned_confirmed, source_unit, unit
                        ),
                    )
                    for lot in balance.lots
                )
            return _InboundBalance(recorded, confirmed, disputed, tuple(lots))

    @staticmethod
    def _supply_timing(
        supply: _InboundBalance,
        policy: InventoryPolicy,
        as_of: date,
        formula: dict[str, int | Decimal],
        *,
        observed_at: datetime,
    ) -> dict[str, str | bool]:
        return inventory_supply_timing(
            supply.lots,
            as_of=as_of,
            observed_at=observed_at,
            horizon_days=policy.lead_time_days + policy.target_cover_days,
            target_quantity=Decimal(formula["target_period_demand"])
            + Decimal(formula["safety_stock"]),
            available_quantity=Decimal(formula["usable_on_hand"]),
        )

    @staticmethod
    def _has_unverified_timing(timing: dict[str, str | bool]) -> bool:
        return any(
            Decimal(str(timing[key])) > 0
            for key in (
                "scheduled_before_period_quantity",
                "scheduled_after_period_quantity",
                "arrival_unknown_quantity",
                "overdue_quantity",
            )
        )

    @staticmethod
    def _inbound_supply(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        received_through: datetime | dict[str, datetime] | None,
    ) -> dict[tuple[str, str], _InboundBalance]:
        """기록된 미입고와 실제 수락한 미입고를 (품목, 단위)별로 나누어 구한다.

        `received_through`가 있으면 그 시각까지 도착한 수량만 입고로 센다. 재고 스냅샷
        기준으로 계산할 때는 스냅샷 시각 이후에 도착한 수량이 스냅샷 수량에 들어 있지
        않으므로 이동 중 수량에 남겨야 한다. 입고 불일치는 남은 주문을 취소한 근거가
        아니므로 점유량을 유지하고 추가 확인이 필요하다고 표시한다.
        """
        cur.execute(
            "SELECT DISTINCT ON (a.proposal_id,a.proposal_version) "
            "a.proposal_id::text AS proposal_id,a.proposal_version,a.edited_lines,v.item_lines,"
            "a.expected_arrival "
            "FROM manual_order_attestations a JOIN order_proposal_versions v "
            "ON v.tenant_id=a.tenant_id AND v.store_id=a.store_id "
            "AND v.proposal_id=a.proposal_id AND v.version=a.proposal_version "
            "WHERE a.tenant_id=%s AND a.store_id=%s "
            "ORDER BY a.proposal_id,a.proposal_version,a.created_at,a.id",
            (tenant_id, store_id),
        )
        attestations = cur.fetchall()
        if not attestations:
            return {}
        cur.execute(
            "SELECT id::text AS id,proposal_id::text AS proposal_id,"
            "proposal_version,event_type,arrived_at,"
            "received_lines FROM order_arrival_events WHERE tenant_id=%s AND store_id=%s",
            (tenant_id, store_id),
        )
        events_by_version: defaultdict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        for event in cur.fetchall():
            events_by_version[(event["proposal_id"], event["proposal_version"])].append(event)
        cur.execute(
            "SELECT source_ref,sku FROM inventory_movements WHERE tenant_id=%s AND store_id=%s "
            "AND evidence_basis='order_arrival'",
            (tenant_id, store_id),
        )
        materialized = {(row["source_ref"], row["sku"]) for row in cur.fetchall()}
        sources = cur.execute(
            "SELECT b.proposal_id::text,b.proposal_version,b.sku,b.unit,b.ordered_quantity,"
            "b.canonical_quantity,app.inventory_source_remaining(b.tenant_id,b.store_id,"
            "b.allocation_id) AS remaining,app.inventory_source_confirmed_remaining("
            "b.tenant_id,b.store_id,b.allocation_id) AS confirmed,"
            "p.id AS promise_id,p.expected_arrival AS promise_expected_arrival,"
            "d.needed_from AS assigned_from,a.quantity-a.received-a.released AS assigned_pending,"
            "app.inventory_confirmed_pending(x.tenant_id,x.allocation_id) AS assigned_confirmed "
            "FROM inventory_order_allocations b "
            "LEFT JOIN inventory_pending_reallocations x ON x.tenant_id=b.tenant_id "
            "AND x.source_allocation_id=b.allocation_id "
            "LEFT JOIN manager_demand_allocations a ON a.tenant_id=x.tenant_id "
            "AND a.allocation_id=x.allocation_id "
            "LEFT JOIN manager_demands d ON d.tenant_id=x.tenant_id AND d.demand_id=x.demand_id "
            "LEFT JOIN LATERAL app.current_inventory_delivery_promise(b.tenant_id,b.store_id,"
            "b.allocation_id) p ON true "
            "WHERE b.tenant_id=%s AND b.store_id=%s",
            (tenant_id, store_id),
        ).fetchall()
        bound_remaining = {
            (row["proposal_id"], row["proposal_version"], row["sku"]): _InboundBalance(
                supplier_source_quantity(
                    row["remaining"], row["ordered_quantity"], row["canonical_quantity"]
                ),
                supplier_source_quantity(
                    row["confirmed"], row["ordered_quantity"], row["canonical_quantity"]
                ),
            )
            for row in sources
        }

        assignments: defaultdict[tuple[str, int, str], list[tuple[datetime, Decimal, Decimal]]] = (
            defaultdict(list)
        )
        for row in sources:
            if row["assigned_from"] is not None:
                quantity = min(row["assigned_pending"], row["remaining"])
                confirmed = row["assigned_confirmed"]
                assignments[(row["proposal_id"], row["proposal_version"], row["sku"])].append(
                    (
                        row["assigned_from"],
                        supplier_source_quantity(
                            quantity, row["ordered_quantity"], row["canonical_quantity"]
                        ),
                        supplier_source_quantity(
                            confirmed, row["ordered_quantity"], row["canonical_quantity"]
                        ),
                    )
                )

        delivery_updates = {
            (row["proposal_id"], row["proposal_version"], row["sku"]): row[
                "promise_expected_arrival"
            ]
            for row in sources
            if row["promise_id"] is not None
        }

        def received_before_count(event: dict[str, Any], line: dict[str, Any]) -> bool:
            cutoff = (
                received_through.get(line["sku"])
                if isinstance(received_through, dict)
                else received_through
            )
            return (
                received_through is None
                or (cutoff is not None and event["arrived_at"] <= cutoff)
                or (f"state:order_arrival_events:{event['id']}", line["sku"]) in materialized
            )

        inbound: dict[tuple[str, str], _InboundBalance] = {}
        for attestation in attestations:
            events = events_by_version.get(
                (attestation["proposal_id"], attestation["proposal_version"]), []
            )
            disputed = any(event["event_type"] == "discrepancy" for event in events)
            counted = [
                [line for line in event["received_lines"] if received_before_count(event, line)]
                for event in events
            ]
            remaining = remaining_inbound(
                ordered_lines(attestation["item_lines"], attestation["edited_lines"]),
                received_totals(counted),
            )
            for key, quantity in remaining.items():
                balance = bound_remaining.get(
                    (attestation["proposal_id"], attestation["proposal_version"], key[0]),
                    _InboundBalance(quantity),
                )
                prior = inbound.get(key, _InboundBalance())
                source_key = (attestation["proposal_id"], attestation["proposal_version"], key[0])
                expected = delivery_updates.get(source_key, attestation["expected_arrival"])
                shares = assignments.get(source_key, [])
                lots = tuple(
                    InboundLot(q, c, expected, start, q, c) for start, q, c in shares if q > 0
                )
                unassigned = balance.recorded - sum((q for _, q, _ in shares), Decimal(0))
                unassigned_confirmed = balance.confirmed - sum(
                    (c for _, _, c in shares), Decimal(0)
                )
                if unassigned > 0:
                    lots += (InboundLot(unassigned, unassigned_confirmed, expected),)
                inbound[key] = _InboundBalance(
                    prior.recorded + balance.recorded,
                    prior.confirmed + balance.confirmed,
                    prior.disputed or ((balance.disputed or disputed) and balance.recorded > 0),
                    prior.lots + lots,
                )
        return inbound

    def create_order_proposal_version(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        expected_version: int,
        item_lines: tuple[dict[str, Any], ...],
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        skus = [line["sku"] for line in item_lines]
        if len(skus) != len(set(skus)):
            raise InvalidValue("order proposal version sku must be unique")
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    store_id = self._proposal_store(cur, identity, proposal_id)
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"{identity.tenant_id}:order-proposal:{proposal_id}",),
                    )
                    cur.execute(
                        "SELECT * FROM order_proposal_versions WHERE tenant_id=%s "
                        "AND proposal_id=%s ORDER BY version DESC LIMIT 1",
                        (identity.tenant_id, proposal_id),
                    )
                    previous_row = cur.fetchone()
                    if previous_row is None or previous_row["version"] != expected_version:
                        raise InternalOperationsConflict("order proposal version conflict")
                    previous = dict(previous_row)
                    policy_versions: dict[str, int] = {}
                    supplier_ids: set[str] = set()
                    normalized_lines: list[dict[str, Any]] = []
                    for line in item_lines:
                        policy = self._latest_policy(
                            cur,
                            tenant_id=identity.tenant_id,
                            store_id=store_id,
                            sku=line["sku"],
                        )
                        if policy is None or policy.unit != line["unit"]:
                            raise InvalidValue(
                                "server-owned unit policy missing or unit conversion unavailable"
                            )
                        policy_versions[line["sku"]] = policy.version
                        supplier_ids.add(policy.supplier_id)
                        normalized_lines.append(
                            {
                                **line,
                                "total_krw": line["quantity"] * line["unit_cost_krw"],
                            }
                        )
                    if supplier_ids != {previous["supplier_id"]}:
                        raise InvalidValue("one proposal version must keep one supplier bundle")
                    next_version = expected_version + 1
                    expected_cost = sum(line["total_krw"] for line in normalized_lines)
                    version_payload = {
                        "proposal_id": proposal_id,
                        "version": next_version,
                        "supplier_id": previous["supplier_id"],
                        "item_lines": normalized_lines,
                        "expected_cost_krw": expected_cost,
                        "policy_versions": policy_versions,
                        "inventory_watermark": previous["inventory_watermark"],
                        "demand_watermark": previous["demand_watermark"],
                        "warnings": previous["warnings"],
                        "delivery_evidence_level": "LOCAL_INTEGRATED",
                        "data_source_mode": previous["data_source_mode"],
                        "effect_capability": "PROPOSAL_ONLY",
                        "actual_order_contract": "A2",
                    }
                    payload_hash = canonical_payload_hash(version_payload)
                    version_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO order_proposal_versions("
                        "id,tenant_id,store_id,proposal_id,version,supplier_id,item_lines,"
                        "expected_cost_krw,policy_versions,inventory_watermark,demand_watermark,"
                        "warnings,data_source_mode,payload_hash,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            version_id,
                            identity.tenant_id,
                            store_id,
                            proposal_id,
                            next_version,
                            previous["supplier_id"],
                            Jsonb(normalized_lines),
                            expected_cost,
                            Jsonb(policy_versions),
                            previous["inventory_watermark"],
                            previous["demand_watermark"],
                            previous["warnings"],
                            previous["data_source_mode"],
                            payload_hash,
                            idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    result = {
                        "id": version_id,
                        **version_payload,
                        "payload_hash": payload_hash,
                    }
                    occurred_at = self._now()
                    self._case_projector.transition_in_transaction(
                        cur,
                        _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=result,
                            observed_at=occurred_at,
                        ),
                        scope,
                        target=CaseLifecycle.ASSESSING,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                        occurred_at=occurred_at,
                    )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order proposal version already exists") from exc
        return result

    def export_order_proposal(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        proposal_version: int,
        format: str,
        idempotency_key: str,
        ecount_columns: tuple[dict[str, str], ...] | None = None,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        # 열 설정은 DB를 읽기 전에 검증한다. 잘못된 설정이 기록을 남기지 않게 한다.
        header_basis: str | None = None
        columns = None
        if format == "ecount_csv":
            columns, basis = resolve_order_columns(ecount_columns)
            header_basis = basis.value
        elif ecount_columns is not None:
            raise InvalidValue("ecount columns are only valid for the ecount_csv format")
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    store_id = self._proposal_store(cur, identity, proposal_id)
                    version = self._proposal_version(
                        cur,
                        tenant_id=identity.tenant_id,
                        proposal_id=proposal_id,
                        version=proposal_version,
                    )
                    if columns is not None:
                        content = render_order_csv(
                            version["item_lines"],
                            supplier_code=str(version["supplier_id"]),
                            order_date=self._now().astimezone(KST).date().isoformat(),
                            memo=f"Store OS 발주안 {proposal_id[:8]} v{proposal_version}",
                            columns=columns,
                        )
                    else:
                        content = _order_export_content(version["item_lines"], format)
                    artifact_hash = canonical_payload_hash({"format": format, "content": content})
                    export_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO order_proposal_exports("
                        "id,tenant_id,store_id,proposal_id,proposal_version,format,"
                        "artifact_content,artifact_hash,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            export_id,
                            identity.tenant_id,
                            store_id,
                            proposal_id,
                            proposal_version,
                            format,
                            content,
                            artifact_hash,
                            idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    result = {
                        "export_id": export_id,
                        "proposal_version": proposal_version,
                        "format": format,
                        "content": content,
                        "artifact_hash": artifact_hash,
                        "external_order_performed": False,
                        "effect_capability": "PROPOSAL_ONLY",
                    }
                    if header_basis is not None:
                        result["header_basis"] = header_basis
                        result["format_key"] = ECOUNT_EXPORT_FORMAT_KEY
                    export_ref = f"state:order_proposal_exports:{export_id}"
                    self._case_projector.transition_in_transaction(
                        cur,
                        _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=version,
                            observed_at=version["created_at"],
                            transition_ref=export_ref,
                        ),
                        scope,
                        target=CaseLifecycle.EXECUTING,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                        occurred_at=self._now(),
                        evidence_refs=(export_ref,),
                    )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order proposal export already exists") from exc
        return result

    @staticmethod
    def _attestation_result(
        *,
        attestation_id: str,
        proposal_version: int,
        ordered_at: datetime,
        reference: str,
        expected_arrival: datetime | None,
    ) -> dict[str, Any]:
        return {
            "attestation_id": attestation_id,
            "proposal_version": proposal_version,
            "ordered_at": ordered_at,
            "reference": reference,
            "expected_arrival": expected_arrival,
            "manual": True,
            "provider_receipt": False,
            "status_basis": "manual_attestation",
            "execution_status": "manual_tracking",
        }

    @staticmethod
    def _arrival_result(
        *,
        event_id: str,
        proposal_version: int,
        event_type: str,
        arrived_at: datetime,
        quantity_status: str | None,
    ) -> dict[str, Any]:
        return {
            "event_id": event_id,
            "proposal_version": proposal_version,
            "event_type": event_type,
            "arrived_at": arrived_at,
            "quantity_status": quantity_status,
            "source_mode": "MANUAL_ATTESTATION",
            "provider_receipt": False,
            "effect_capability": "PROPOSAL_ONLY",
        }

    def attest_manual_order(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        proposal_version: int,
        ordered_at: datetime,
        reference: str,
        edited_lines: tuple[dict[str, Any], ...],
        expected_arrival: datetime | None,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    store_id = self._proposal_store(cur, identity, proposal_id)
                    # 같은 준비본의 주문 기록과 입고 기록은 한 줄로 직렬화한다.
                    version = self._proposal_version(
                        cur,
                        tenant_id=identity.tenant_id,
                        proposal_id=proposal_id,
                        version=proposal_version,
                        lock=True,
                    )
                    self._case_projector.lock_in_transaction(
                        cur,
                        _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=version,
                            observed_at=version["created_at"],
                        ),
                        scope,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                    )
                    cur.execute(
                        "SELECT * FROM manual_order_attestations "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        # 응답을 받지 못한 재시도는 처음 결과를 그대로 돌려준다.
                        # 같은 키로 다른 명령이 오면 재생하지 않고 충돌로 거절한다.
                        if not (
                            str(existing["proposal_id"]) == proposal_id
                            and existing["proposal_version"] == proposal_version
                            and existing["ordered_at"] == ordered_at
                            and existing["reference"] == reference
                            and existing["edited_lines"] == list(edited_lines)
                            and existing["expected_arrival"] == expected_arrival
                            and existing["created_by"] == identity.actor_id
                        ):
                            raise InternalOperationsConflict(
                                "manual order idempotency key is bound to another command"
                            )
                        reconcile_manual_order(
                            cur,
                            LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                            proposal_id=proposal_id,
                            version=proposal_version,
                        )
                        # 처음 저장이 전이와 한 트랜잭션이었으므로 재생은 전이를 되풀이하지 않는다.
                        result = self._attestation_result(
                            attestation_id=str(existing["id"]),
                            proposal_version=existing["proposal_version"],
                            ordered_at=existing["ordered_at"],
                            reference=existing["reference"],
                            expected_arrival=existing["expected_arrival"],
                        )
                    else:
                        allowed_units = {
                            line["sku"]: line["unit"] for line in version["item_lines"]
                        }
                        if any(
                            allowed_units.get(line["sku"]) != line["unit"] for line in edited_lines
                        ):
                            raise InvalidValue(
                                "manual order line unit must match the immutable proposal version"
                            )
                        cur.execute(
                            "SELECT 1 FROM manual_order_attestations WHERE tenant_id=%s "
                            "AND store_id=%s AND proposal_id=%s AND proposal_version=%s LIMIT 1",
                            (identity.tenant_id, store_id, proposal_id, proposal_version),
                        )
                        if cur.fetchone() is not None:
                            raise InternalOperationsConflict(
                                "manual order already recorded for this proposal version"
                            )
                        attestation_id = str(uuid4())
                        cur.execute(
                            "INSERT INTO manual_order_attestations("
                            "id,tenant_id,store_id,proposal_id,proposal_version,ordered_at,"
                            "reference,edited_lines,expected_arrival,idempotency_key,created_by) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                attestation_id,
                                identity.tenant_id,
                                store_id,
                                proposal_id,
                                proposal_version,
                                ordered_at,
                                reference,
                                Jsonb(list(edited_lines)),
                                expected_arrival,
                                idempotency_key,
                                identity.actor_id,
                            ),
                        )
                        result = self._attestation_result(
                            attestation_id=attestation_id,
                            proposal_version=proposal_version,
                            ordered_at=ordered_at,
                            reference=reference,
                            expected_arrival=expected_arrival,
                        )
                        reconcile_manual_order(
                            cur,
                            LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                            proposal_id=proposal_id,
                            version=proposal_version,
                        )
                        attestation_state_ref = f"state:manual_order_attestations:{attestation_id}"
                        # 주문 기록과 Case 전이는 같은 트랜잭션에서 확정한다(RM-06).
                        self._case_projector.transition_in_transaction(
                            cur,
                            _order_proposal_case_projection(
                                identity,
                                store_id=store_id,
                                proposal_id=proposal_id,
                                version=version,
                                observed_at=version["created_at"],
                                transition_ref=attestation_state_ref,
                            ),
                            scope,
                            target=CaseLifecycle.EXECUTING,
                            actor_type="product_user",
                            actor_ref=identity.actor_id,
                            occurred_at=ordered_at,
                            # 증거 ref에는 의미(수기확인서)를 실어야 도메인이 MANUAL_ATTESTED로
                            # 읽는다 — 출처만 실으면 케이스가 "실행 안 됨"으로 표시된다(진단 #21).
                            evidence_refs=(manual_attestation_ref(attestation_state_ref),),
                        )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("manual order attestation already exists") from exc
        return result

    def record_order_arrival(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        proposal_version: int,
        arrived_at: datetime,
        event_type: str,
        received_lines: tuple[dict[str, Any], ...],
        evidence_ref: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        if arrived_at.tzinfo is None or arrived_at.utcoffset() is None or arrived_at > self._now():
            raise InvalidValue("arrival must be an occurred fact with an aware timestamp")
        received_lines = tuple(
            {"sku": line.sku, "unit": line.unit, "quantity": _stock_number(line.quantity)}
            for line in (ArrivalLineBody.model_validate(raw) for raw in received_lines)
        )
        if not received_lines or len({line["sku"] for line in received_lines}) != len(
            received_lines
        ):
            raise InvalidValue("arrival must have unique received sku lines")
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    store_id = self._proposal_store(cur, identity, proposal_id)
                    version = self._proposal_version(
                        cur,
                        tenant_id=identity.tenant_id,
                        proposal_id=proposal_id,
                        version=proposal_version,
                        lock=True,
                    )
                    self._case_projector.lock_in_transaction(
                        cur,
                        _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=version,
                            observed_at=version["created_at"],
                        ),
                        scope,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                    )
                    cur.execute(
                        "SELECT * FROM order_arrival_events "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        if not (
                            str(existing["proposal_id"]) == proposal_id
                            and existing["proposal_version"] == proposal_version
                            and existing["event_type"] == event_type
                            and existing["arrived_at"] == arrived_at
                            and existing["received_lines"] == list(received_lines)
                            and existing["evidence_ref"] == evidence_ref
                            and existing["created_by"] == identity.actor_id
                        ):
                            raise InternalOperationsConflict(
                                "arrival idempotency key is bound to another command"
                            )
                        # 처음 저장이 전이와 한 트랜잭션이었으므로 재생은 전이를 되풀이하지 않는다.
                        result = self._arrival_result(
                            event_id=str(existing["id"]),
                            proposal_version=existing["proposal_version"],
                            event_type=existing["event_type"],
                            arrived_at=existing["arrived_at"],
                            quantity_status=existing["quantity_status"],
                        )
                    else:
                        cur.execute(
                            "SELECT ordered_at,edited_lines FROM manual_order_attestations "
                            "WHERE tenant_id=%s AND store_id=%s AND proposal_id=%s "
                            "AND proposal_version=%s ORDER BY created_at,id LIMIT 1",
                            (identity.tenant_id, store_id, proposal_id, proposal_version),
                        )
                        attestation = cur.fetchone()
                        if attestation is None:
                            raise InternalOperationsConflict(
                                "order must be recorded before its arrival"
                            )
                        if arrived_at < attestation["ordered_at"]:
                            raise InvalidValue("arrival cannot be earlier than the order record")
                        allowed_units = {
                            line["sku"]: line["unit"] for line in version["item_lines"]
                        }
                        if any(
                            allowed_units.get(line["sku"]) != line["unit"]
                            for line in received_lines
                        ):
                            raise InvalidValue(
                                "arrival line unit must match the immutable proposal version"
                            )
                        cur.execute(
                            "SELECT received_lines FROM order_arrival_events WHERE tenant_id=%s "
                            "AND store_id=%s AND proposal_id=%s AND proposal_version=%s",
                            (identity.tenant_id, store_id, proposal_id, proposal_version),
                        )
                        arrived_before = [row["received_lines"] for row in cur.fetchall()]
                        status = quantity_status(
                            ordered_lines(version["item_lines"], attestation["edited_lines"]),
                            received_totals([*arrived_before, list(received_lines)]),
                        )
                        event_id = str(uuid4())
                        cur.execute(
                            "INSERT INTO order_arrival_events("
                            "id,tenant_id,store_id,proposal_id,proposal_version,event_type,"
                            "arrived_at,received_lines,evidence_ref,quantity_status,"
                            "idempotency_key,created_by) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                event_id,
                                identity.tenant_id,
                                store_id,
                                proposal_id,
                                proposal_version,
                                event_type,
                                arrived_at,
                                Jsonb(list(received_lines)),
                                evidence_ref,
                                status,
                                idempotency_key,
                                identity.actor_id,
                            ),
                        )
                        result = self._arrival_result(
                            event_id=event_id,
                            proposal_version=proposal_version,
                            event_type=event_type,
                            arrived_at=arrived_at,
                            quantity_status=status,
                        )
                        event_ref = f"state:order_arrival_events:{event_id}"
                        for line in received_lines:
                            if Decimal(str(line["quantity"])) == 0:
                                continue
                            self._record_stock_movement(
                                cur,
                                identity,
                                InventoryMovementBody(
                                    storeId=UUID(store_id),
                                    sku=line["sku"],
                                    unit=line["unit"],
                                    quantity=line["quantity"],
                                    kind="receipt",
                                    occurredAt=arrived_at,
                                    sourceRef=event_ref,
                                    idempotencyKey=f"arrival:{event_id}:{hashlib.sha256(line['sku'].encode()).hexdigest()}",
                                ),
                                basis="order_arrival",
                            )
                        inventory_demand_journal.receive_order_lines(
                            cur,
                            LedgerWriter(identity.tenant_id, store_id, identity.actor_id),
                            proposal_id=proposal_id,
                            version=proposal_version,
                            arrival_event_id=event_id,
                            arrived_at=arrived_at,
                            lines=received_lines,
                        )
                        projection = _order_proposal_case_projection(
                            identity,
                            store_id=store_id,
                            proposal_id=proposal_id,
                            version=version,
                            observed_at=version["created_at"],
                            transition_ref=event_ref,
                        )
                        # 입고 기록과 Case 전이는 같은 트랜잭션에서 확정한다(RM-06).
                        # 완료는 점주가 '전체 입고'로 적었고 서버가 계산한 누적 수량이
                        # 주문과 정확히 같을 때만이다.
                        if event_type == "received" and status == "complete":
                            self._case_projector.transition_in_transaction(
                                cur,
                                projection,
                                scope,
                                target=CaseLifecycle.RESOLVED,
                                actor_type="product_user",
                                actor_ref=identity.actor_id,
                                occurred_at=arrived_at,
                                evidence_refs=(event_ref, evidence_ref),
                                completion_attestation_ref=event_ref,
                            )
                        else:
                            self._case_projector.transition_in_transaction(
                                cur,
                                projection,
                                scope,
                                target=CaseLifecycle.NEEDS_TAKEOVER,
                                actor_type="product_user",
                                actor_ref=identity.actor_id,
                                occurred_at=arrived_at,
                                evidence_refs=(event_ref, evidence_ref),
                                reopen_signal="order_arrival_exception",
                            )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order arrival event already exists") from exc
        return result

    def get_order_proposal(self, identity: ProductIdentity, *, proposal_id: str) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._proposal_store(cur, identity, proposal_id, require_paid=False)
                collections: dict[str, list[dict[str, Any]]] = {}
                for key, table in (
                    ("versions", "order_proposal_versions"),
                    ("exports", "order_proposal_exports"),
                    ("manual_order_attestations", "manual_order_attestations"),
                    ("arrival_events", "order_arrival_events"),
                ):
                    cur.execute(
                        f"SELECT * FROM {table} WHERE tenant_id=%s AND proposal_id=%s "
                        "ORDER BY created_at,id",
                        (identity.tenant_id, proposal_id),
                    )
                    collections[key] = [dict(row) for row in cur.fetchall()]
        has_versions = bool(collections["versions"])
        has_attestation = bool(collections["manual_order_attestations"])
        return {
            "proposal_id": proposal_id,
            **collections,
            "delivery_evidence_level": "LOCAL_INTEGRATED",
            "data_source_mode": (
                "MANUAL_ATTESTATION"
                if has_attestation
                else (collections["versions"][-1]["data_source_mode"] if has_versions else None)
            ),
            "effect_capability": "PROPOSAL_ONLY",
            "execution_status": (
                "manual_tracking"
                if has_attestation
                else ("proposal_ready" if has_versions else "legacy_unversioned")
            ),
            "status_basis": (
                "manual_attestation"
                if has_attestation
                else ("proposal_only" if has_versions else "legacy_unversioned")
            ),
            "provider_receipt": False,
            "external_order_performed": False,
        }

    def create_franchise_roadmap(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        source_brief_ref: str,
        metrics: dict[str, float],
        stages: tuple[RoadmapStage, ...],
        checklist_rules: tuple[LocationChecklistRule, ...],
    ) -> FranchiseRoadmap:
        self._require_role(identity, _ROADMAP_WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                roadmap = build_franchise_roadmap(
                    tenant_id=identity.tenant_id,
                    location_brief={
                        "tenant_id": identity.tenant_id,
                        "brief_id": source_brief_ref,
                        "metrics": metrics,
                    },
                    stages=stages,
                    checklist_rules=checklist_rules,
                )
                stages_payload = [
                    {"name": stage.name, "exit_criteria": list(stage.exit_criteria)}
                    for stage in roadmap.stages
                ]
                checklist_payload = [
                    {
                        "metric": item.metric,
                        "label": item.label,
                        "passed": item.passed,
                        "observed": item.observed,
                    }
                    for item in roadmap.checklist
                ]
                cur.execute(
                    "INSERT INTO franchise_roadmaps("
                    "id, tenant_id, store_id, source_location_ref, stages, checklist, status) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'draft')",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        roadmap.source_brief_ref,
                        Jsonb(stages_payload),
                        Jsonb(checklist_payload),
                    ),
                )
                return roadmap

    def list_franchise_roadmaps(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM franchise_roadmaps WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [dict(row) for row in cur.fetchall()]

    def create_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        subject: str,
        message: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        subject = subject.strip()
        message = message.strip()
        if not subject or not message:
            raise InvalidValue("inquiry subject and message are required")
        if len(subject) > 120 or len(message) > 2000:
            raise InvalidValue("inquiry subject/message exceeds its bounded length")
        key = require_idempotency_key(idempotency_key, required=False) or None
        request_hash = _support_request_hash(
            {
                "store_id": store_id,
                "subject": subject,
                "message": message,
                "actor_id": identity.actor_id,
                "from_role": identity.role,
            }
        )
        # Legacy callers omitted a key.  Bind their exact actor/request shape
        # to a deterministic compatibility key so a retried POST does not
        # silently create a second support case.
        actor_fingerprint = hashlib.sha256(identity.actor_id.encode("utf-8")).hexdigest()[:16]
        storage_key = key or f"legacy:{actor_fingerprint}:{request_hash}"
        to_role = inquiry_target_for(identity.role)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                if storage_key is not None:
                    cur.execute(
                        "SELECT * FROM inquiry_threads WHERE tenant_id=%s "
                        "AND idempotency_key=%s FOR UPDATE",
                        (identity.tenant_id, storage_key),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        if existing["request_hash"] != request_hash:
                            raise InternalOperationsConflict(
                                "inquiry idempotency key is bound to another request"
                            )
                        return dict(existing)
                inquiry_id = str(uuid4())
                case_number = _support_case_number(inquiry_id)
                cur.execute(
                    "INSERT INTO inquiry_threads("
                    "id, tenant_id, store_id, actor_id, from_role, to_role, subject, messages, "
                    "status, case_number, idempotency_key, request_hash, version, updated_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'received',%s,%s,%s,1,%s) "
                    "ON CONFLICT DO NOTHING RETURNING *",
                    (
                        inquiry_id,
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        identity.role,
                        to_role,
                        subject,
                        Jsonb(
                            [
                                {
                                    "from_actor_id": identity.actor_id,
                                    "from_role": identity.role,
                                    "body": message,
                                }
                            ]
                        ),
                        case_number,
                        storage_key,
                        request_hash,
                        self._now(),
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT * FROM inquiry_threads WHERE tenant_id=%s "
                        "AND idempotency_key=%s FOR UPDATE",
                        (identity.tenant_id, storage_key),
                    )
                    row = cur.fetchone()
                    if row is None or row["request_hash"] != request_hash:
                        raise InternalOperationsConflict("inquiry idempotency conflict")
                    return dict(row)
                event_key = storage_key
                self._insert_inquiry_event(
                    cur,
                    row=row,
                    identity=identity,
                    kind=InquiryEventKind.RECEIVED,
                    idempotency_key=event_key,
                    payload={"command_hash": request_hash, "to_role": to_role},
                )
                self._insert_inquiry_message(
                    cur,
                    row=row,
                    identity=identity,
                    body=message,
                    idempotency_key=event_key,
                )
                return dict(row)

    def list_inquiries(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                recipient_roles = _inquiry_recipient_roles(identity.role)
                recipient_clause = (
                    "FALSE"
                    if not recipient_roles
                    else f"to_role IN ({','.join('%s' for _ in recipient_roles)})"
                )
                cur.execute(
                    "SELECT * FROM inquiry_threads WHERE tenant_id=%s AND store_id=%s "
                    f"AND (actor_id=%s OR assigned_actor_id=%s OR {recipient_clause}) "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        identity.actor_id,
                        *recipient_roles,
                    ),
                )
                return [dict(row) for row in cur.fetchall()]

    def get_inquiry(
        self, identity: ProductIdentity, *, store_id: str, case_id: str
    ) -> dict[str, Any]:
        """Return one support incident and its append-only history."""

        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id)
                self._require_inquiry_visibility(identity, row)
                return self._inquiry_detail(cur, row)

    def assign_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        expected_version: int,
        assignee_actor_id: str | None,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Assign a received inquiry to an active recipient-role member."""

        self._require_role(identity, _INQUIRY_CREATE_ROLES - {"staff"})
        key = require_idempotency_key(idempotency_key)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id, lock=True)
                self._require_inquiry_recipient(identity, row)
                selected_actor = (assignee_actor_id or identity.actor_id).strip()
                if not selected_actor:
                    raise InvalidValue("assignee_actor_id is required")
                if row["to_role"] == "platform":
                    raise PermissionDenied("platform support assignment is not configured")
                self._require_active_assignee(cur, identity, row, selected_actor)
                command_hash = _support_request_hash(
                    {
                        "action": "assign",
                        "case_id": str(row["id"]),
                        "expected_version": expected_version,
                        "assignee_actor_id": selected_actor,
                    }
                )
                replay = self._replayed_inquiry_event(cur, row, identity, key, command_hash)
                if replay is not None:
                    return self._inquiry_detail(cur, replay)
                require_inquiry_transition(row["status"], InquiryState.ASSIGNED)
                if int(row["version"]) != expected_version:
                    raise InternalOperationsConflict("inquiry version conflict")
                now = self._now()
                updated = self._update_inquiry_projection(
                    cur,
                    row=row,
                    expected_version=expected_version,
                    status=InquiryState.ASSIGNED,
                    now=now,
                    assigned_actor_id=selected_actor,
                    assigned_role=row["to_role"],
                    assigned_at=now,
                )
                self._insert_inquiry_event(
                    cur,
                    row=updated,
                    identity=identity,
                    kind=InquiryEventKind.ASSIGNED,
                    idempotency_key=key,
                    payload={
                        "command_hash": command_hash,
                        "assigned_actor_id": selected_actor,
                        "assigned_role": row["to_role"],
                    },
                )
                return self._inquiry_detail(cur, updated)

    def reply_to_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        expected_version: int,
        message: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Record one assigned support response exactly once."""

        self._require_role(identity, _INQUIRY_CREATE_ROLES - {"staff"})
        body = message.strip()
        if not body:
            raise InvalidValue("inquiry reply is required")
        if len(body) > 2000:
            raise InvalidValue("inquiry reply exceeds its bounded length")
        key = require_idempotency_key(idempotency_key)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id, lock=True)
                self._require_inquiry_recipient(identity, row)
                if row["assigned_actor_id"] != identity.actor_id:
                    raise PermissionDenied("only the assigned support actor may reply")
                command_hash = _support_request_hash(
                    {
                        "action": "reply",
                        "case_id": str(row["id"]),
                        "expected_version": expected_version,
                        "message": body,
                    }
                )
                replay = self._replayed_inquiry_event(cur, row, identity, key, command_hash)
                if replay is not None:
                    return self._inquiry_detail(cur, replay)
                require_inquiry_transition(row["status"], InquiryState.ANSWERED)
                if int(row["version"]) != expected_version:
                    raise InternalOperationsConflict("inquiry version conflict")
                now = self._now()
                updated = self._update_inquiry_projection(
                    cur,
                    row=row,
                    expected_version=expected_version,
                    status=InquiryState.ANSWERED,
                    now=now,
                    answered_at=now,
                )
                self._insert_inquiry_event(
                    cur,
                    row=updated,
                    identity=identity,
                    kind=InquiryEventKind.REPLIED,
                    idempotency_key=key,
                    payload={"command_hash": command_hash},
                )
                self._insert_inquiry_message(
                    cur,
                    row=updated,
                    identity=identity,
                    body=body,
                    idempotency_key=key,
                )
                return self._inquiry_detail(cur, updated)

    def confirm_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        expected_version: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Let the submitting customer confirm that the answer was received."""

        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        key = require_idempotency_key(idempotency_key)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id, lock=True)
                if row["actor_id"] != identity.actor_id:
                    raise PermissionDenied("only the inquiry sender may confirm the answer")
                command_hash = _support_request_hash(
                    {
                        "action": "confirm",
                        "case_id": str(row["id"]),
                        "expected_version": expected_version,
                    }
                )
                replay = self._replayed_inquiry_event(cur, row, identity, key, command_hash)
                if replay is not None:
                    return self._inquiry_detail(cur, replay)
                require_inquiry_transition(row["status"], InquiryState.CUSTOMER_CONFIRMED)
                if int(row["version"]) != expected_version:
                    raise InternalOperationsConflict("inquiry version conflict")
                now = self._now()
                updated = self._update_inquiry_projection(
                    cur,
                    row=row,
                    expected_version=expected_version,
                    status=InquiryState.CUSTOMER_CONFIRMED,
                    now=now,
                    customer_confirmed_at=now,
                )
                self._insert_inquiry_event(
                    cur,
                    row=updated,
                    identity=identity,
                    kind=InquiryEventKind.CUSTOMER_CONFIRMED,
                    idempotency_key=key,
                    payload={"command_hash": command_hash},
                )
                return self._inquiry_detail(cur, updated)

    def reopen_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        expected_version: int,
        message: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Let the submitting customer reopen a closed case with the reason in a message.

        The assignee is not carried over: the case returns to the recipient role and is
        assigned again. Only the sender may reopen, so the recipient cannot reopen a case
        on the sender's behalf to reset its history.
        """

        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        body = message.strip()
        if not body:
            raise InvalidValue("inquiry reopen reason is required")
        if len(body) > 2000:
            raise InvalidValue("inquiry reopen reason exceeds its bounded length")
        key = require_idempotency_key(idempotency_key)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id, lock=True)
                if row["actor_id"] != identity.actor_id:
                    raise PermissionDenied("only the inquiry sender may reopen the case")
                command_hash = _support_request_hash(
                    {
                        "action": "reopen",
                        "case_id": str(row["id"]),
                        "expected_version": expected_version,
                        "message": body,
                    }
                )
                replay = self._replayed_inquiry_event(cur, row, identity, key, command_hash)
                if replay is not None:
                    return self._inquiry_detail(cur, replay)
                require_inquiry_transition(row["status"], InquiryState.REOPENED)
                if int(row["version"]) != expected_version:
                    raise InternalOperationsConflict("inquiry version conflict")
                updated = self._update_inquiry_projection(
                    cur,
                    row=row,
                    expected_version=expected_version,
                    status=InquiryState.REOPENED,
                    now=self._now(),
                    clear_resolution=True,
                )
                self._insert_inquiry_event(
                    cur,
                    row=updated,
                    identity=identity,
                    kind=InquiryEventKind.REOPENED,
                    idempotency_key=key,
                    payload={"command_hash": command_hash},
                )
                self._insert_inquiry_message(
                    cur,
                    row=updated,
                    identity=identity,
                    body=body,
                    idempotency_key=key,
                )
                return self._inquiry_detail(cur, updated)

    def close_inquiry(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        expected_version: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Close an answered inquiry only after customer confirmation."""

        self._require_role(identity, _INQUIRY_CREATE_ROLES - {"staff"})
        key = require_idempotency_key(idempotency_key)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                row = self._load_inquiry(cur, identity, store_id, case_id, lock=True)
                self._require_inquiry_recipient(identity, row)
                if row["assigned_actor_id"] != identity.actor_id:
                    raise PermissionDenied("only the assigned support actor may close")
                command_hash = _support_request_hash(
                    {
                        "action": "close",
                        "case_id": str(row["id"]),
                        "expected_version": expected_version,
                    }
                )
                replay = self._replayed_inquiry_event(cur, row, identity, key, command_hash)
                if replay is not None:
                    return self._inquiry_detail(cur, replay)
                require_inquiry_transition(row["status"], InquiryState.CLOSED)
                if int(row["version"]) != expected_version:
                    raise InternalOperationsConflict("inquiry version conflict")
                now = self._now()
                updated = self._update_inquiry_projection(
                    cur,
                    row=row,
                    expected_version=expected_version,
                    status=InquiryState.CLOSED,
                    now=now,
                    closed_at=now,
                )
                self._insert_inquiry_event(
                    cur,
                    row=updated,
                    identity=identity,
                    kind=InquiryEventKind.CLOSED,
                    idempotency_key=key,
                    payload={"command_hash": command_hash},
                )
                return self._inquiry_detail(cur, updated)

    @staticmethod
    def _load_inquiry(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        case_id: str,
        *,
        lock: bool = False,
    ) -> dict[str, Any]:
        lock_sql = " FOR UPDATE" if lock else ""
        cur.execute(
            "SELECT * FROM inquiry_threads WHERE tenant_id=%s AND store_id=%s "
            "AND (id::text=%s OR case_number=%s)" + lock_sql,
            (identity.tenant_id, store_id, case_id, case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("inquiry is outside the current scope")
        return dict(row)

    @staticmethod
    def _require_inquiry_visibility(identity: ProductIdentity, row: dict[str, Any]) -> None:
        if (
            row["actor_id"] != identity.actor_id
            and row.get("assigned_actor_id") != identity.actor_id
            and row["to_role"] not in _inquiry_recipient_roles(identity.role)
        ):
            raise PermissionDenied("inquiry is not visible to this actor")

    @classmethod
    def _require_inquiry_recipient(cls, identity: ProductIdentity, row: dict[str, Any]) -> None:
        cls._require_inquiry_visibility(identity, row)
        if row["to_role"] not in _inquiry_recipient_roles(identity.role):
            raise PermissionDenied("inquiry recipient role is required")

    @staticmethod
    def _require_active_assignee(
        cur: Any, identity: ProductIdentity, row: dict[str, Any], actor_id: str
    ) -> None:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' "
            "AND (store_id=%s OR store_id IS NULL) LIMIT 1",
            (identity.tenant_id, actor_id, row["to_role"], row["store_id"]),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("assignee is not an active recipient-role member")

    @staticmethod
    def _replayed_inquiry_event(
        cur: Any,
        row: dict[str, Any],
        identity: ProductIdentity,
        idempotency_key: str,
        command_hash: str,
    ) -> dict[str, Any] | None:
        cur.execute(
            "SELECT payload, actor_id FROM inquiry_events WHERE tenant_id=%s "
            "AND inquiry_id=%s AND idempotency_key=%s",
            (row["tenant_id"], row["id"], idempotency_key),
        )
        event = cur.fetchone()
        if event is None:
            return None
        payload = event["payload"] or {}
        if event["actor_id"] != identity.actor_id or payload.get("command_hash") != command_hash:
            raise InternalOperationsConflict("inquiry idempotency key is bound to another command")
        return row

    @staticmethod
    def _update_inquiry_projection(
        cur: Any,
        *,
        row: dict[str, Any],
        expected_version: int,
        status: InquiryState,
        now: datetime,
        assigned_actor_id: str | None = None,
        assigned_role: str | None = None,
        assigned_at: datetime | None = None,
        answered_at: datetime | None = None,
        customer_confirmed_at: datetime | None = None,
        closed_at: datetime | None = None,
        clear_resolution: bool = False,
    ) -> dict[str, Any]:
        # 다시 열면 이전 해결 시각을 비운다. 이력은 사건 기록에 남아 있다.
        cur.execute(
            "UPDATE inquiry_threads SET status=%s, version=version+1, updated_at=%s, "
            "assigned_actor_id=COALESCE(%s, assigned_actor_id), "
            "assigned_role=COALESCE(%s, assigned_role), "
            "assigned_at=COALESCE(%s, assigned_at), "
            "answered_at=CASE WHEN %s THEN NULL ELSE COALESCE(%s, answered_at) END, "
            "customer_confirmed_at=CASE WHEN %s THEN NULL "
            "ELSE COALESCE(%s, customer_confirmed_at) END, "
            "closed_at=CASE WHEN %s THEN NULL ELSE COALESCE(%s, closed_at) END "
            "WHERE tenant_id=%s AND store_id=%s AND id=%s AND version=%s RETURNING *",
            (
                status.value,
                now,
                assigned_actor_id,
                assigned_role,
                assigned_at,
                clear_resolution,
                answered_at,
                clear_resolution,
                customer_confirmed_at,
                clear_resolution,
                closed_at,
                row["tenant_id"],
                row["store_id"],
                row["id"],
                expected_version,
            ),
        )
        updated = cur.fetchone()
        if updated is None:
            raise InternalOperationsConflict("inquiry version conflict")
        return dict(updated)

    @staticmethod
    def _insert_inquiry_event(
        cur: Any,
        *,
        row: dict[str, Any],
        identity: ProductIdentity,
        kind: InquiryEventKind,
        idempotency_key: str,
        payload: dict[str, Any],
    ) -> None:
        cur.execute(
            "INSERT INTO inquiry_events(id,tenant_id,store_id,inquiry_id,kind,actor_id,actor_role,"
            "idempotency_key,payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                row["tenant_id"],
                row["store_id"],
                row["id"],
                kind.value,
                identity.actor_id,
                identity.role,
                idempotency_key,
                Jsonb(payload),
            ),
        )

    @staticmethod
    def _insert_inquiry_message(
        cur: Any,
        *,
        row: dict[str, Any],
        identity: ProductIdentity,
        body: str,
        idempotency_key: str,
    ) -> None:
        cur.execute(
            "INSERT INTO inquiry_messages(id,tenant_id,store_id,inquiry_id,actor_id,actor_role,"
            "body,idempotency_key) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                row["tenant_id"],
                row["store_id"],
                row["id"],
                identity.actor_id,
                identity.role,
                body,
                idempotency_key,
            ),
        )

    @staticmethod
    def _inquiry_detail(cur: Any, row: dict[str, Any]) -> dict[str, Any]:
        key = (row["tenant_id"], row["store_id"], row["id"])
        cur.execute(
            "SELECT id,actor_id,actor_role,body,idempotency_key,created_at "
            "FROM inquiry_messages WHERE tenant_id=%s AND store_id=%s AND inquiry_id=%s "
            "ORDER BY created_at,id",
            key,
        )
        messages = [dict(item) for item in cur.fetchall()]
        if not messages and isinstance(row.get("messages"), list):
            # Legacy rows predate the normalized history table.  Preserve the
            # original body as a visibly legacy message rather than claiming
            # that the incident has no history.
            messages = [
                {
                    "id": f"legacy:{row['id']}:{index}",
                    "actor_id": item.get("from_actor_id", row["actor_id"]),
                    "actor_role": item.get("from_role", row["from_role"] or ""),
                    "body": item.get("body", ""),
                    "idempotency_key": f"legacy:{row['id']}:{index}",
                    "created_at": row.get("created_at"),
                }
                for index, item in enumerate(row["messages"])
                if isinstance(item, dict) and str(item.get("body", "")).strip()
            ]
        cur.execute(
            "SELECT id,kind,actor_id,actor_role,idempotency_key,payload,created_at "
            "FROM inquiry_events WHERE tenant_id=%s AND store_id=%s AND inquiry_id=%s "
            "ORDER BY created_at,id",
            key,
        )
        events = [dict(item) for item in cur.fetchall()]
        return {**row, "messages": messages, "events": events}


def _support_request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _support_case_number(inquiry_id: str) -> str:
    try:
        value = UUID(inquiry_id)
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvalidValue("inquiry id must be a UUID") from exc
    return f"SUP-{value.hex[:12].upper()}"


def _inquiry_recipient_roles(role: str) -> tuple[str, ...]:
    """Return support queue roles visible to this verified role.

    Owner and HQ are organization-wide oversight roles.  The latter includes
    the explicit ``platform`` placeholder used when no external support
    integration has been configured yet; it does not invent a human assignee.
    """

    if role == "owner":
        return ("store_manager", "hq_admin", "platform")
    if role == "hq_admin":
        return ("hq_admin", "platform")
    if role == "store_manager":
        return ("store_manager",)
    return ()


def _snapshot_item(snapshot: StoreComparison) -> dict[str, Any]:
    return {
        "tenant_id": snapshot.tenant_id,
        "total_sales_krw": snapshot.total_sales_krw,
        "autonomy_level": "L0",
        "period": (
            {"start": snapshot.period.start.isoformat(), "end": snapshot.period.end.isoformat()}
            if snapshot.period is not None
            else None
        ),
        "metric_units": dict(METRIC_UNITS),
        "comparable_store_count": snapshot.comparable_store_count,
        "excluded_store_count": snapshot.excluded_store_count,
        "cells": [
            {
                "store_id": cell.store_id,
                "comparable": cell.comparable,
                "data_state": cell.data_state,
                "health_score": cell.health_score,
                "fulfillment_rate": cell.fulfillment_rate,
                "sales_krw": cell.sales_krw,
                "claims": cell.claims,
                "missing_metrics": list(cell.missing_metrics),
            }
            for cell in snapshot.cells
        ],
    }


def _forecast_item(forecast: DemandForecast) -> dict[str, Any]:
    return {
        "active": forecast.active,
        "source": forecast.source,
        "peak_units": forecast.peak_units,
        "expected_units": forecast.expected_units,
        "staffing_headcount": forecast.staffing_headcount,
        "order_units": forecast.order_units,
        "seasonal_units": forecast.seasonal_units,
        # 판 2부터 `confidence`를 쓰지 않는다. 이전 기록의 `confidence`는 자료 품질이었다(RM-08).
        "payload_version": 3,
        "forecast_id": forecast.forecast_id,
        "horizon_days": forecast.horizon_days,
        "target_start": forecast.target_start.isoformat() if forecast.target_start else None,
        "target_end": forecast.target_end.isoformat() if forecast.target_end else None,
        "training_cutoff": forecast.training_cutoff.isoformat()
        if forecast.training_cutoff
        else None,
        "date_coverage": forecast.date_coverage,
        "model_version": forecast.model_version,
        "issued_at": forecast.issued_at.isoformat() if forecast.issued_at else None,
        "evaluation_mode": (
            "prospective"
            if forecast.target_start > forecast.issued_at.astimezone(KST).date()
            else "retrospective"
        )
        if forecast.target_start and forecast.issued_at
        else None,
        "data_quality": forecast.data_quality,
        "quality_basis": forecast.quality_basis,
        "sample_count": forecast.sample_count,
        "forecast_error": forecast.forecast_error,
        "degraded": forecast.degraded,
        "reason": forecast.reason,
        "autonomy_level": "L2",
        "external_effect": False,
    }


def _recommendation_item(recommendation: OrderRecommendation) -> dict[str, Any]:
    return {
        "item_id": recommendation.item_id,
        "depletion_on": (
            recommendation.depletion_on.isoformat() if recommendation.depletion_on else None
        ),
        "reorder_on": recommendation.reorder_on.isoformat() if recommendation.reorder_on else None,
        "quantity": recommendation.quantity,
        "unit_cost_krw": recommendation.unit_cost_krw,
        "total_amount_krw": recommendation.total_amount_krw,
    }


def _policy_item(policy: InventoryPolicy) -> dict[str, Any]:
    return {
        "store_id": policy.store_id,
        "sku": policy.item_id,
        "version": policy.version,
        "unit": policy.unit,
        "target_cover_days": policy.target_cover_days,
        "safety_stock_units": policy.safety_stock_units,
        "lead_time_days": policy.lead_time_days,
        "pack_size": policy.pack_size,
        "min_order_qty": policy.min_order_qty,
        "supplier_id": policy.supplier_id,
        "freshness_max_hours": policy.freshness_max_hours,
        "effect_capability": "PROPOSAL_ONLY",
    }


def _order_export_content(item_lines: list[dict[str, Any]], format: str) -> str:
    if format == "text":
        return "\n".join(f"{line['sku']} {line['quantity']} {line['unit']}" for line in item_lines)
    if format != "csv":
        raise InvalidValue("unsupported order proposal export format")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sku", "unit", "quantity", "unit_cost_krw", "total_krw"))
    for line in item_lines:
        writer.writerow(
            (
                line["sku"],
                line["unit"],
                line["quantity"],
                line["unit_cost_krw"],
                line["total_krw"],
            )
        )
    return output.getvalue()


def _roadmap_item(roadmap: FranchiseRoadmap) -> dict[str, Any]:
    return {
        "source_brief_ref": roadmap.source_brief_ref,
        "stages": [
            {"name": stage.name, "exit_criteria": list(stage.exit_criteria)}
            for stage in roadmap.stages
        ],
        "checklist": [
            {
                "metric": item.metric,
                "label": item.label,
                "passed": item.passed,
                "observed": item.observed,
            }
            for item in roadmap.checklist
        ],
        "status": "draft",
        "autonomy_level": "L2",
        "external_effect": False,
    }


def create_internal_operations_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresInternalOperationsService | None,
) -> APIRouter:
    router = APIRouter()

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "internal operations identity verification unavailable",
        )

    def _configured() -> PostgresInternalOperationsService:
        if service is None:
            raise HTTPException(status_code=503, detail="internal_operations_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied | CrossTenantAccess | InsufficientPrivilege):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(
            exc,
            InternalOperationsConflict
            | IllegalTransition
            | stock_journal.StockReservationConflict
            | RestrictViolation,
        ):
            raise HTTPException(status_code=409, detail="record_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_input") from exc
        raise exc

    @router.post("/v1/ops/store-metrics", status_code=201)
    def save_metrics(body: StoreMetricsBody, request: Request) -> dict[str, Any]:
        try:
            identity = _identity(request)
            _configured().save_store_metrics(
                identity,
                kpi=StoreKpi(
                    identity.tenant_id,
                    str(body.store_id),
                    body.fulfillment_rate,
                    body.sales_krw,
                    body.claims,
                ),
                measured_at=body.measured_at,
                source_ref=body.source_ref,
                period=(
                    ComparisonPeriod(body.period_start, body.period_end)
                    if body.period_start is not None and body.period_end is not None
                    else None
                ),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "external_effect": False}

    @router.get("/v1/ops/monitor")
    def monitor(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
        period_start: Annotated[date | None, Query(alias="periodStart")] = None,
        period_end: Annotated[date | None, Query(alias="periodEnd")] = None,
    ) -> dict[str, Any]:
        try:
            if (period_start is None) != (period_end is None):
                raise InvalidValue("periodStart and periodEnd must be given together")
            snapshot = _configured().monitor_snapshot(
                _identity(request),
                store_id=str(store_id) if store_id else None,
                period=(
                    ComparisonPeriod(period_start, period_end)
                    if period_start is not None and period_end is not None
                    else None
                ),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "snapshot": _snapshot_item(snapshot)}

    @router.post("/v1/ops/demand-forecasts", status_code=201)
    def forecast(body: DemandForecastBody, request: Request) -> dict[str, Any]:
        try:
            identity = _identity(request)
            result = _configured().create_demand_forecast(
                identity,
                store_id=str(body.store_id),
                pos_samples=tuple(
                    DemandSample(
                        identity.tenant_id,
                        sample.slot,
                        sample.units,
                        sample.quality_score,
                        "pos",
                        sample.observed_on,
                    )
                    for sample in body.pos_samples
                ),
                user_samples=tuple(
                    DemandSample(
                        identity.tenant_id,
                        sample.slot,
                        sample.units,
                        sample.quality_score,
                        "user_input",
                        sample.observed_on,
                    )
                    for sample in body.user_input_samples
                ),
                quality_threshold=body.quality_threshold,
                units_per_staff=body.units_per_staff,
                order_days=body.order_days,
                season_multiplier=body.season_multiplier,
                horizon=body.horizon or f"{body.order_days}d",
                training_cutoff=body.training_cutoff,
                target_start=body.target_start,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": _forecast_item(result)}

    @router.get("/v1/ops/demand-forecasts")
    def list_forecasts(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_demand_forecasts(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/v1/ops/demand-forecasts/{forecast_id}/actuals", status_code=201)
    def forecast_actuals(
        forecast_id: UUID, body: ForecastActualsBody, request: Request
    ) -> dict[str, Any]:
        try:
            result = _configured().record_forecast_actuals(
                _identity(request), forecast_id=str(forecast_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "recorded", "item": result}

    @router.put("/v1/inventory/policies/{sku}")
    def inventory_policy(sku: str, body: InventoryPolicyBody, request: Request) -> dict[str, Any]:
        try:
            policy = _configured().create_inventory_policy(
                _identity(request),
                store_id=str(body.store_id),
                sku=sku,
                expected_version=body.expected_version,
                unit=body.unit,
                target_cover_days=body.target_cover_days,
                safety_stock_units=body.safety_stock_units,
                lead_time_days=body.lead_time_days,
                pack_size=body.pack_size,
                min_order_qty=body.min_order_qty,
                supplier_id=body.supplier_id,
                freshness_max_hours=body.freshness_max_hours,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": _policy_item(policy)}

    @router.post("/v1/inventory/snapshots", status_code=201)
    def inventory_snapshot(body: InventorySnapshotBody, request: Request) -> dict[str, Any]:
        try:
            identity = _identity(request)
            item = _configured().create_inventory_snapshot(
                identity,
                store_id=str(body.store_id),
                observed_at=body.observed_at,
                source_mode=body.source_mode,
                source_watermark=body.source_watermark,
                lines=tuple(
                    InventorySnapshotLine(
                        tenant_id=identity.tenant_id,
                        item_id=line.sku,
                        quantity=line.quantity,
                        unit=line.unit,
                        daily_usage_units=line.daily_usage_units,
                        unit_cost_krw=line.unit_cost_krw,
                        confidence=line.confidence,
                    )
                    for line in body.lines
                ),
                idempotency_key=body.idempotency_key,
                snapshot_basis=body.snapshot_basis,
                expected_ledger_revision=body.expected_ledger_revision,
                included_movement_ids=tuple(str(ref) for ref in body.included_movement_ids),
            )
        except Exception as exc:
            _translate(exc)
        return {
            "status": "created",
            "item": item,
            "effect_capability": "PROPOSAL_ONLY",
        }

    @router.post("/v1/inventory/movements", status_code=201)
    def inventory_movement(body: InventoryMovementBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().record_inventory_movement(_identity(request), body=body)
        except Exception as exc:
            _translate(exc)
        return {"status": "recorded", "item": item, "external_effect": False}

    @router.post("/v1/inventory/demands", status_code=201)
    def create_inventory_demand(body: InventoryDemandBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_inventory_demand(_identity(request), body=body)
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item, "external_effect": False}

    @router.get("/v1/inventory/demands")
    def list_inventory_demands(
        request: Request,
        store_id: Annotated[UUID, Query()],
        limit: Annotated[int, Query(ge=1, le=100)] = 100,
        sku: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ) -> dict[str, Any]:
        try:
            result = _configured().list_inventory_demands(
                _identity(request), store_id=str(store_id), limit=limit, sku=sku
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **result}

    @router.post("/v1/inventory/demands/{demand_id}/order-lines", status_code=201)
    def attach_inventory_order_line(
        demand_id: UUID, body: InventoryOrderAllocationBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().attach_inventory_order_line(
                _identity(request), demand_id=str(demand_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item, "external_effect": False}

    @router.get("/v1/inventory/received-surplus")
    def inventory_received_surplus(
        request: Request,
        store_id: Annotated[UUID, Query()],
        sku: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ) -> dict[str, Any]:
        try:
            result = _configured().list_inventory_received_surplus(
                _identity(request), store_id=str(store_id), sku=sku
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **result}

    @router.post("/v1/inventory/demands/{demand_id}/received-stock", status_code=201)
    def apportion_inventory_received_stock(
        demand_id: UUID, body: InventoryReceivedStockBody, request: Request
    ) -> dict[str, Any]:
        try:
            result = _configured().apportion_inventory_received_stock(
                _identity(request), demand_id=str(demand_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", **result, "item": result["item"], "external_effect": False}

    @router.post("/v1/inventory/allocations/{allocation_id}/reallocations", status_code=201)
    def reallocate_inventory_pending(
        allocation_id: UUID, body: InventoryPendingReallocationBody, request: Request
    ) -> dict[str, Any]:
        try:
            result = _configured().reallocate_inventory_pending(
                _identity(request), allocation_id=str(allocation_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", **result, "item": result["item"], "external_effect": False}

    @router.post("/v1/inventory/allocations/{allocation_id}/supplier-events", status_code=201)
    def record_inventory_supplier_event(
        allocation_id: UUID, body: InventorySupplierEventBody, request: Request
    ) -> dict[str, Any]:
        try:
            result = _configured().record_inventory_supplier_event(
                _identity(request), allocation_id=str(allocation_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", **result, "item": result["item"], "external_effect": False}

    @router.post("/v1/inventory/allocations/{allocation_id}/delivery-promises", status_code=201)
    def record_inventory_delivery_promise(
        allocation_id: UUID, body: InventoryDeliveryPromiseBody, request: Request
    ) -> dict[str, Any]:
        try:
            result = _configured().record_inventory_delivery_promise(
                _identity(request), allocation_id=str(allocation_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", **result, "item": result["item"], "external_effect": False}

    @router.post("/v1/inventory/reservations", status_code=201)
    def create_stock_reservation(body: StockReservationBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_stock_reservation(_identity(request), body=body)
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item, "external_effect": False}

    @router.get("/v1/inventory/reservations")
    def list_stock_reservations(
        request: Request,
        store_id: Annotated[UUID, Query()],
        sku: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ) -> dict[str, Any]:
        try:
            result = _configured().list_stock_reservations(
                _identity(request), store_id=str(store_id), sku=sku
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **result}

    @router.post("/v1/inventory/reservations/{reservation_id}/events", status_code=201)
    def stock_reservation_event(
        reservation_id: UUID, body: StockReservationEventBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().record_stock_reservation_event(
                _identity(request), reservation_id=str(reservation_id), body=body
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "recorded", "item": item, "external_effect": False}

    @router.get("/v1/inventory/status")
    def inventory_status(
        request: Request,
        store_id: Annotated[UUID, Query()],
        sku: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 500,
        after_sku: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        expected_state_ref: Annotated[str | None, Query(pattern="^[a-f0-9]{64}$")] = None,
    ) -> dict[str, Any]:
        try:
            item = _configured().inventory_status(
                _identity(request),
                store_id=str(store_id),
                sku=sku,
                limit=limit,
                after_sku=after_sku,
                expected_state_ref=expected_state_ref,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **item}

    @router.post("/v1/ops/order-recommendations", status_code=201)
    def order_recommendation(body: OrderRecommendationBody, request: Request) -> dict[str, Any]:
        try:
            identity = _identity(request)
            proposal_id, recommendation, version = _configured().create_order_recommendation(
                identity,
                store_id=str(body.store_id),
                name=body.name,
                inventory=InventoryPosition(
                    identity.tenant_id,
                    body.sku,
                    body.on_hand_units,
                    body.daily_usage_units,
                    body.unit_cost_krw,
                    body.lead_time_days,
                    body.target_cover_days,
                ),
                as_of=body.as_of,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        item = _recommendation_item(recommendation)
        item.update(
            {
                "status": "recommended",
                "proposal_only": True,
                "external_effect": False,
                "execution_performed": False,
                "proposal_id": proposal_id,
                "proposal_version": version["version"],
                "payload_hash": version["payload_hash"],
                "delivery_evidence_level": "LOCAL_INTEGRATED",
                "data_source_mode": "USER_INPUT",
                "effect_capability": "PROPOSAL_ONLY",
                "actual_order_contract": "A2",
            }
        )
        return {"status": "created", "item": item}

    @router.get("/v1/ops/order-recommendations")
    def list_orders(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_order_recommendations(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/v1/order-proposals/{proposal_id}")
    def order_proposal_detail(proposal_id: UUID, request: Request) -> dict[str, Any]:
        try:
            item = _configured().get_order_proposal(
                _identity(request), proposal_id=str(proposal_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/v1/order-proposals/{proposal_id}/versions", status_code=201)
    def order_proposal_version(
        proposal_id: UUID, body: OrderProposalVersionBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().create_order_proposal_version(
                _identity(request),
                proposal_id=str(proposal_id),
                expected_version=body.expected_version,
                item_lines=tuple(
                    {
                        "sku": line.sku,
                        "unit": line.unit,
                        "quantity": line.quantity,
                        "unit_cost_krw": line.unit_cost_krw,
                    }
                    for line in body.item_lines
                ),
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/v1/order-proposals/{proposal_id}/export", status_code=201)
    def order_proposal_export(
        proposal_id: UUID, body: OrderProposalExportBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().export_order_proposal(
                _identity(request),
                proposal_id=str(proposal_id),
                proposal_version=body.proposal_version,
                format=body.format,
                idempotency_key=body.idempotency_key,
                ecount_columns=(
                    None
                    if body.ecount_columns is None
                    else tuple(column.model_dump() for column in body.ecount_columns)
                ),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post(
        "/v1/order-proposals/{proposal_id}/manual-order-attestations",
        status_code=201,
    )
    def manual_order_attestation(
        proposal_id: UUID, body: ManualOrderAttestationBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().attest_manual_order(
                _identity(request),
                proposal_id=str(proposal_id),
                proposal_version=body.proposal_version,
                ordered_at=body.ordered_at,
                reference=body.reference,
                edited_lines=tuple(
                    {
                        "sku": line.sku,
                        "unit": line.unit,
                        "quantity": line.quantity,
                        "unit_cost_krw": line.unit_cost_krw,
                    }
                    for line in body.edited_lines
                ),
                expected_arrival=body.expected_arrival,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/v1/order-proposals/{proposal_id}/arrival-events", status_code=201)
    def order_arrival_event(
        proposal_id: UUID, body: OrderArrivalEventBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().record_order_arrival(
                _identity(request),
                proposal_id=str(proposal_id),
                proposal_version=body.proposal_version,
                arrived_at=body.arrived_at,
                event_type=body.event_type,
                received_lines=tuple(
                    {
                        "sku": line.sku,
                        "unit": line.unit,
                        "quantity": line.quantity,
                    }
                    for line in body.received_lines
                ),
                evidence_ref=body.evidence_ref,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/v1/ops/franchise-roadmaps", status_code=201)
    def roadmap(body: FranchiseRoadmapBody, request: Request) -> dict[str, Any]:
        try:
            result = _configured().create_franchise_roadmap(
                _identity(request),
                store_id=str(body.store_id),
                source_brief_ref=body.source_brief_ref,
                metrics=body.metrics,
                stages=tuple(
                    RoadmapStage(stage.name, tuple(stage.exit_criteria)) for stage in body.stages
                ),
                checklist_rules=tuple(
                    LocationChecklistRule(rule.metric, rule.label, rule.minimum)
                    for rule in body.checklist_rules
                ),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": _roadmap_item(result)}

    @router.get("/v1/ops/franchise-roadmaps")
    def list_roadmaps(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_franchise_roadmaps(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/v1/inquiries", status_code=201)
    def create_inquiry(body: InquiryBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_inquiry(
                _identity(request),
                store_id=str(body.store_id),
                subject=body.subject,
                message=body.message,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/v1/inquiries")
    def list_inquiries(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_inquiries(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/v1/inquiries/{case_id}")
    def get_inquiry(
        case_id: str,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().get_inquiry(
                _identity(request), store_id=str(store_id), case_id=case_id
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/v1/inquiries/{case_id}/assign")
    def assign_inquiry(
        case_id: str,
        body: InquiryAssignBody,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().assign_inquiry(
                _identity(request),
                store_id=str(store_id),
                case_id=case_id,
                expected_version=body.expected_version,
                assignee_actor_id=body.assignee_actor_id,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    @router.post("/v1/inquiries/{case_id}/reply")
    def reply_to_inquiry(
        case_id: str,
        body: InquiryReplyBody,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().reply_to_inquiry(
                _identity(request),
                store_id=str(store_id),
                case_id=case_id,
                expected_version=body.expected_version,
                message=body.message,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    @router.post("/v1/inquiries/{case_id}/confirm")
    def confirm_inquiry(
        case_id: str,
        body: InquiryTransitionBody,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().confirm_inquiry(
                _identity(request),
                store_id=str(store_id),
                case_id=case_id,
                expected_version=body.expected_version,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    @router.post("/v1/inquiries/{case_id}/reopen")
    def reopen_inquiry(
        case_id: str,
        body: InquiryReopenBody,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().reopen_inquiry(
                _identity(request),
                store_id=str(store_id),
                case_id=case_id,
                expected_version=body.expected_version,
                message=body.message,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    @router.post("/v1/inquiries/{case_id}/close")
    def close_inquiry(
        case_id: str,
        body: InquiryTransitionBody,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, Any]:
        try:
            item = _configured().close_inquiry(
                _identity(request),
                store_id=str(store_id),
                case_id=case_id,
                expected_version=body.expected_version,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    return router
