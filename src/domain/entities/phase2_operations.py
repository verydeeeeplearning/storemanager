"""Phase 2 운영 도메인 값 — 발주 추천·재고 정책·프랜차이즈 로드맵.

발주 집행, 세무 HITL, 직원 워크스페이스 값 객체는 소비자가 없어 PLAN_70 Phase 2에서 지웠다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from math import isfinite

from src.domain.entities.inventory_ledger import stock_quantity
from src.domain.errors import InvalidValue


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
    quantity: int | Decimal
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
        # Metric conversion can add three decimal places; raw input is limited by its writer.
        if stock_quantity(Decimal(str(self.quantity)), derived=True) < 0 or self.unit_cost_krw < 0:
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
    projected_need_units: Decimal
    recommended_quantity: int
    expected_cost_krw: int
    formula_inputs: dict[str, int | Decimal]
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
