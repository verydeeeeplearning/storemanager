"""Phase 2 운영 도메인 값 — 발주·로드맵·세무 HITL·직원 워크스페이스."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from math import isfinite

from src.domain.entities.margin import ParkingReserve
from src.domain.errors import InvalidValue
from src.domain.value_objects.enums import Role, coerce_role


def _require_text(value: str, label: str) -> None:
    if not value.strip():
        raise InvalidValue(f"{label} 필수")


@dataclass(frozen=True)
class InventoryPosition:
    tenant_id: str
    item_id: str
    on_hand_units: int
    daily_usage_units: float
    unit_cost_krw: int
    lead_time_days: int
    target_cover_days: int

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.item_id, "item_id")
        if self.on_hand_units < 0 or self.unit_cost_krw < 0:
            raise InvalidValue("재고·단가는 음수 불가")
        if not isfinite(self.daily_usage_units) or self.daily_usage_units < 0:
            raise InvalidValue("일 사용량은 유한한 0 이상 값이어야 함")
        if self.lead_time_days < 0 or self.target_cover_days < 0:
            raise InvalidValue("리드타임·목표 재고일은 음수 불가")


@dataclass(frozen=True)
class InventoryPolicy:
    """Versioned server-owned unit and replenishment policy for one SKU."""

    tenant_id: str
    store_id: str
    item_id: str
    unit: str
    target_cover_days: int
    safety_stock_units: int
    lead_time_days: int
    pack_size: int
    min_order_qty: int
    supplier_id: str
    version: int
    freshness_max_hours: int = 24

    def __post_init__(self) -> None:
        for value, label in (
            (self.tenant_id, "tenant_id"),
            (self.store_id, "store_id"),
            (self.item_id, "item_id"),
            (self.unit, "unit"),
            (self.supplier_id, "supplier_id"),
        ):
            _require_text(value, label)
        if (
            min(
                self.target_cover_days,
                self.safety_stock_units,
                self.lead_time_days,
                self.min_order_qty,
            )
            < 0
        ):
            raise InvalidValue("재고 정책 수치는 음수 불가")
        if min(self.pack_size, self.version, self.freshness_max_hours) <= 0:
            raise InvalidValue("pack_size, policy version, freshness window는 양수여야 함")


@dataclass(frozen=True)
class InventorySnapshotLine:
    """Observed stock plus bounded user/CSV demand evidence; no unit conversion."""

    tenant_id: str
    item_id: str
    quantity: int
    unit: str
    daily_usage_units: float
    unit_cost_krw: int
    confidence: float

    def __post_init__(self) -> None:
        for value, label in (
            (self.tenant_id, "tenant_id"),
            (self.item_id, "item_id"),
            (self.unit, "unit"),
        ):
            _require_text(value, label)
        if self.quantity < 0 or self.unit_cost_krw < 0:
            raise InvalidValue("재고·단가는 음수 불가")
        if not isfinite(self.daily_usage_units) or self.daily_usage_units < 0:
            raise InvalidValue("일 사용량은 유한한 0 이상 값이어야 함")
        if not isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise InvalidValue("재고 confidence는 0~1의 유한한 값이어야 함")


@dataclass(frozen=True)
class InventoryOrderProjection:
    tenant_id: str
    store_id: str
    item_id: str
    unit: str
    supplier_id: str
    policy_version: int
    depletion_on: date | None
    reorder_on: date | None
    projected_need_units: int
    recommended_quantity: int
    expected_cost_krw: int
    formula_inputs: dict[str, int]
    rounding_reason: str


@dataclass(frozen=True)
class OrderRecommendation:
    tenant_id: str
    item_id: str
    depletion_on: date | None
    reorder_on: date | None
    quantity: int
    unit_cost_krw: int

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.item_id, "item_id")
        if self.quantity < 0 or self.unit_cost_krw < 0:
            raise InvalidValue("발주량·단가는 음수 불가")

    @property
    def total_amount_krw(self) -> int:
        return self.quantity * self.unit_cost_krw


@dataclass(frozen=True)
class OrderExecutionPolicy:
    tenant_id: str
    max_order_krw: int
    kill_switch: bool = False

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        if self.max_order_krw < 0:
            raise InvalidValue("발주 금액 cap은 음수 불가")


class OrderExecutionStatus(StrEnum):
    PROVIDER_ACCEPTED = "provider_accepted"
    CANCEL_CONFIRMED = "cancel_confirmed"


@dataclass(frozen=True)
class OrderExecution:
    tenant_id: str
    recommendation: OrderRecommendation
    receipt_ref: str
    status: OrderExecutionStatus = OrderExecutionStatus.PROVIDER_ACCEPTED

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.receipt_ref, "receipt_ref")


@dataclass(frozen=True)
class RoadmapStage:
    name: str
    exit_criteria: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_text(self.name, "stage.name")
        if not self.exit_criteria or any(not item.strip() for item in self.exit_criteria):
            raise InvalidValue("단계 전환 조건은 한 개 이상 필요")


@dataclass(frozen=True)
class LocationChecklistRule:
    metric: str
    label: str
    minimum: float

    def __post_init__(self) -> None:
        _require_text(self.metric, "checklist.metric")
        _require_text(self.label, "checklist.label")
        if not isfinite(self.minimum):
            raise InvalidValue("체크리스트 임계값은 유한해야 함")


@dataclass(frozen=True)
class LocationChecklistResult:
    metric: str
    label: str
    passed: bool
    observed: float | None


@dataclass(frozen=True)
class FranchiseRoadmap:
    tenant_id: str
    source_brief_ref: str
    stages: tuple[RoadmapStage, ...]
    checklist: tuple[LocationChecklistResult, ...]

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.source_brief_ref, "source_brief_ref")
        if not self.stages:
            raise InvalidValue("로드맵 단계는 한 개 이상 필요")


@dataclass(frozen=True)
class TaxEstimateInput:
    tenant_id: str
    gross_sales_krw: int
    deductible_expenses_krw: int
    estimated_rate: Decimal
    parking_reserve: ParkingReserve

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        if self.gross_sales_krw < 0 or self.deductible_expenses_krw < 0:
            raise InvalidValue("매출·경비는 음수 불가")
        if not self.estimated_rate.is_finite() or not Decimal(0) <= self.estimated_rate <= 1:
            raise InvalidValue("추정 세율은 0~1의 유한한 값이어야 함")


@dataclass(frozen=True)
class TaxEstimate:
    tenant_id: str
    taxable_base_krw: int
    estimated_tax_krw: int
    rule_ref: str
    disclaimer: str = "참고용 추정이며 최종 신고·법적 판단은 세무사 검수가 필요합니다."


class TaxReviewStatus(StrEnum):
    AWAITING_TAX_ACCOUNTANT = "awaiting_tax_accountant"


@dataclass(frozen=True)
class TaxReviewPackage:
    tenant_id: str
    tax_accountant_id: str
    estimate: TaxEstimate
    parking_reserve: ParkingReserve
    status: TaxReviewStatus = TaxReviewStatus.AWAITING_TAX_ACCOUNTANT
    filing_allowed: bool = field(default=False, init=False)
    submission_allowed: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.tax_accountant_id, "tax_accountant_id")


@dataclass(frozen=True)
class BrandScope:
    brand_id: str
    store_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_text(self.brand_id, "brand_id")
        if not self.store_ids or any(not store_id.strip() for store_id in self.store_ids):
            raise InvalidValue("brand scope에는 매장이 한 개 이상 필요")
        if len(set(self.store_ids)) != len(self.store_ids):
            raise InvalidValue("brand scope의 매장 중복 불가")

    def allows(self, brand_id: str, store_id: str) -> bool:
        return self.brand_id == brand_id and store_id in self.store_ids


class ObjectionStatus(StrEnum):
    NONE = "none"
    OPEN = "open"
    RESOLVED = "resolved"


def _coerce_objection(value: ObjectionStatus | str) -> ObjectionStatus:
    try:
        return ObjectionStatus(value)
    except ValueError as exc:
        raise InvalidValue(f"알 수 없는 objection status: {value!r}") from exc


@dataclass(frozen=True)
class BrandMembership:
    tenant_id: str
    user_id: str
    role: Role
    scopes: tuple[BrandScope, ...]
    consent_ref: str = ""
    monitoring_notice_ref: str = ""
    objection_status: ObjectionStatus = ObjectionStatus.NONE

    def __post_init__(self) -> None:
        _require_text(self.tenant_id, "tenant_id")
        _require_text(self.user_id, "user_id")
        object.__setattr__(self, "role", coerce_role(self.role))
        object.__setattr__(self, "objection_status", _coerce_objection(self.objection_status))
        if not self.scopes:
            raise InvalidValue("membership scope는 한 개 이상 필요")
        brands = [scope.brand_id for scope in self.scopes]
        if len(set(brands)) != len(brands):
            raise InvalidValue("membership brand scope 중복 불가")

    def allows(self, brand_id: str, store_id: str) -> bool:
        return any(scope.allows(brand_id, store_id) for scope in self.scopes)


@dataclass(frozen=True)
class WorkspaceItem:
    tenant_id: str
    brand_id: str
    store_id: str
    assignee_id: str
    item_id: str
    kind: str
    status: str

    def __post_init__(self) -> None:
        for label, value in (
            ("tenant_id", self.tenant_id),
            ("brand_id", self.brand_id),
            ("store_id", self.store_id),
            ("assignee_id", self.assignee_id),
            ("item_id", self.item_id),
            ("kind", self.kind),
            ("status", self.status),
        ):
            _require_text(value, label)


@dataclass(frozen=True)
class StaffWorkspaceVM:
    tenant_id: str
    user_id: str
    brand_id: str
    store_id: str
    items: tuple[WorkspaceItem, ...]
    objection_allowed: bool = True


@dataclass(frozen=True)
class StaffSummary:
    tenant_id: str
    brand_id: str
    store_id: str
    staff_id: str
    pending_tasks: int
    attendance_status: str
    consent_ref: str
    objection_status: ObjectionStatus = ObjectionStatus.NONE

    def __post_init__(self) -> None:
        for label, value in (
            ("tenant_id", self.tenant_id),
            ("brand_id", self.brand_id),
            ("store_id", self.store_id),
            ("staff_id", self.staff_id),
            ("attendance_status", self.attendance_status),
        ):
            _require_text(value, label)
        if self.pending_tasks < 0:
            raise InvalidValue("pending_tasks는 음수 불가")
        object.__setattr__(self, "objection_status", _coerce_objection(self.objection_status))


@dataclass(frozen=True)
class ManagerViewVM:
    tenant_id: str
    user_id: str
    brand_id: str
    store_ids: tuple[str, ...]
    staff: tuple[StaffSummary, ...]
