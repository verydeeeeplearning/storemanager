"""Deterministic F10 campaign opportunity gate; it never sends a campaign."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, get_args

from src.domain.errors import InvalidValue
from src.domain.services.campaign_audience import MAXIMUM_OPT_OUT_RATE
from src.domain.value_objects.approval import canonical_payload_hash

CampaignOutcome = Literal[
    "recommend_campaign",
    "observe_only",
    "do_not_campaign",
    "insufficient_data",
]

#: 판정 결과 어휘 전체. 화면은 네 가지를 **각각** 번역해야 한다.
#:
#: 🔴 셈 중 셋을 한 문장으로 접으면 거짓말이 된다(실측 2026-08-23). 웹이
#:    `recommend_campaign` 이 아니면 전부 *"근거가 부족합니다"* 로 그렸는데,
#:    `do_not_campaign` 은 근거가 **충분하고** 막는 사유가 있는 상태고
#:    `observe_only` 는 여유 수량이 작을 뿐 데이터는 멀짭하다. 세 상태에서
#:    점주가 할 일이 서로 다른데 화면은 같은 말을 했다.
CAMPAIGN_OUTCOMES: tuple[str, ...] = get_args(CampaignOutcome)

#: 필수 입력 — (사유 코드 어근, 입력 필드명). 빠진 것마다 `f"{어근}_missing"` 이 나간다.
#:
#: 🔒 이름 둘이 **같지 않다**(`forecast_freshness` ← `forecast_is_stale`). 그래서 한 목록으로
#:    묶어 둔다 — 둘로 나누면 사유 코드가 입력 필드와 조용히 어긋난다.
_REQUIRED_FIELDS: tuple[tuple[str, str], ...] = (
    ("forecast_quality", "forecast_quality"),
    ("forecast_freshness", "forecast_is_stale"),
    ("expected_demand", "expected_demand_units"),
    ("capacity", "capacity_units"),
    ("inventory_availability", "inventory_available"),
    ("direct_cost_margin_floor", "direct_cost_margin_floor_met"),
    ("consented_audience", "consented_audience_count"),
    ("quiet_hours", "quiet_hours_blocked"),
    ("budget", "budget_available"),
    ("recent_complaint_rate", "recent_complaint_rate"),
    ("recent_opt_out_rate", "recent_opt_out_rate"),
)


@dataclass(frozen=True)
class CampaignOpportunityInputs:
    forecast_quality: float | None
    forecast_is_stale: bool | None
    expected_demand_units: int | None
    capacity_units: int | None
    inventory_available: bool | None
    direct_cost_margin_floor_met: bool | None
    consented_audience_count: int | None
    quiet_hours_blocked: bool | None
    budget_available: bool | None
    recent_complaint_rate: float | None
    recent_opt_out_rate: float | None

    def __post_init__(self) -> None:
        for field in ("forecast_quality", "recent_complaint_rate", "recent_opt_out_rate"):
            value = getattr(self, field)
            if value is not None and not 0 <= value <= 1:
                raise InvalidValue(f"{field} must be between zero and one")
        for field in (
            "expected_demand_units",
            "capacity_units",
            "consented_audience_count",
        ):
            value = getattr(self, field)
            if value is not None and (isinstance(value, bool) or value < 0):
                raise InvalidValue(f"{field} must be a non-negative integer")


@dataclass(frozen=True)
class CampaignOpportunityDecision:
    outcome: CampaignOutcome
    reasons: tuple[str, ...]
    demand_gap_units: int | None
    confidence: float
    causal_claim_allowed: Literal[False] = False
    external_effect_count: Literal[0] = 0


def compose_campaign_opportunity(
    inputs: CampaignOpportunityInputs,
    *,
    minimum_forecast_quality: float = 0.6,
    minimum_demand_gap_units: int = 10,
    maximum_complaint_rate: float = 0.05,
    maximum_opt_out_rate: float = MAXIMUM_OPT_OUT_RATE,
) -> CampaignOpportunityDecision:
    """Return a conservative campaign/no-campaign decision from frozen numeric facts."""

    if not 0 <= minimum_forecast_quality <= 1:
        raise InvalidValue("minimum_forecast_quality must be between zero and one")
    if minimum_demand_gap_units < 0:
        raise InvalidValue("minimum_demand_gap_units must be non-negative")

    missing = tuple(
        f"{code}_missing" for code, field in _REQUIRED_FIELDS if getattr(inputs, field) is None
    )
    if missing:
        return CampaignOpportunityDecision("insufficient_data", missing, None, 0.0)
    assert inputs.forecast_quality is not None
    assert inputs.forecast_is_stale is not None
    assert inputs.expected_demand_units is not None
    assert inputs.capacity_units is not None
    assert inputs.inventory_available is not None
    assert inputs.direct_cost_margin_floor_met is not None
    assert inputs.consented_audience_count is not None
    assert inputs.quiet_hours_blocked is not None
    assert inputs.budget_available is not None
    assert inputs.recent_complaint_rate is not None
    assert inputs.recent_opt_out_rate is not None

    freshness_reasons: list[str] = []
    if inputs.forecast_is_stale:
        freshness_reasons.append("forecast_stale")
    if inputs.forecast_quality < minimum_forecast_quality:
        freshness_reasons.append("forecast_quality_below_threshold")
    if freshness_reasons:
        return CampaignOpportunityDecision(
            "insufficient_data",
            tuple(freshness_reasons),
            None,
            inputs.forecast_quality,
        )

    gap = max(inputs.capacity_units - inputs.expected_demand_units, 0)
    blockers: list[str] = []
    if not inputs.inventory_available:
        blockers.append("inventory_constraint")
    if not inputs.direct_cost_margin_floor_met:
        blockers.append("direct_cost_margin_floor_not_met")
    if inputs.consented_audience_count == 0:
        blockers.append("no_consented_audience")
    if inputs.quiet_hours_blocked:
        blockers.append("quiet_hours_blocked")
    if not inputs.budget_available:
        blockers.append("budget_unavailable")
    if inputs.recent_complaint_rate > maximum_complaint_rate:
        blockers.append("complaint_rate_too_high")
    if inputs.recent_opt_out_rate > maximum_opt_out_rate:
        blockers.append("opt_out_rate_too_high")
    if blockers:
        return CampaignOpportunityDecision(
            "do_not_campaign",
            tuple(blockers),
            gap,
            inputs.forecast_quality,
        )
    if gap < minimum_demand_gap_units:
        return CampaignOpportunityDecision(
            "observe_only",
            ("demand_gap_below_threshold",),
            gap,
            inputs.forecast_quality,
        )
    return CampaignOpportunityDecision(
        "recommend_campaign",
        ("deterministic_gates_passed",),
        gap,
        inputs.forecast_quality,
    )


@dataclass(frozen=True)
class StockLine:
    """재고 한 줄. `unit_verified` 는 F032 단위 규칙을 통과했는지 나타낸다.

    F032(재고·발주)의 규칙은 재고 줄의 단위가 발주 정책의 단위와 정확히 같아야 한다는
    것이다. 서버에는 환산 규칙이 없으므로 같지 않으면 그 줄은 환산할 수 없다. 이 값은
    그 판단 결과(`unit_conversion_unavailable` 경고가 없는가)를 그대로 받는다.
    """

    sku: str
    unit: str
    quantity: int
    unit_verified: bool


#: 단위 구성의 한 줄. (품목, 단위, 단위 검증 통과 여부). 수량은 넣지 않는다.
UnitCompositionLine = tuple[str, str, bool]


@dataclass(frozen=True)
class StockUnitSummary:
    """단위별 재고 합계. 총량은 모든 줄이 단위 하나로 검증될 때만 존재한다."""

    totals_by_unit: dict[str, int]
    unsummable_skus: tuple[str, ...]
    #: 단위를 무시하고 모든 줄을 더한 값. F040 이전의 합계와 같고, 단위가 섞였을 때
    #: 점주가 확인한 뒤 쿠폰 상한과 비교하는 **참고값**으로만 쓴다. 정확한 총량이 아니다.
    reference_total_units: int = 0
    #: 품목과 단위의 구성(품목 순). 수량이 바뀌어도 같고, 단위나 품목이 바뀌면 달라진다.
    composition: tuple[UnitCompositionLine, ...] = ()

    @property
    def summable(self) -> bool:
        return not self.unsummable_skus and len(self.totals_by_unit) <= 1

    @property
    def unit(self) -> str | None:
        if self.summable and self.totals_by_unit:
            return next(iter(self.totals_by_unit))
        return None

    @property
    def total_units(self) -> int | None:
        if not self.summable:
            return None
        return sum(self.totals_by_unit.values())


def summarize_stock_by_unit(lines: Iterable[StockLine]) -> StockUnitSummary:
    """단위가 다른 재고를 한 숫자로 더하지 않고 단위별로 모은다.

    단위 검증을 통과하지 못한 줄은 합계에서 빼되 `unsummable_skus` 에 남긴다. 조용히
    빠지면 총량이 실제보다 작아 보이는데도 이유를 알 수 없다.
    """

    materialized = list(lines)
    totals: dict[str, int] = {}
    unsummable: list[str] = []
    for line in materialized:
        if not line.unit_verified:
            unsummable.append(line.sku)
            continue
        totals[line.unit] = totals.get(line.unit, 0) + max(line.quantity, 0)
    return StockUnitSummary(
        dict(sorted(totals.items())),
        tuple(unsummable),
        reference_total_units=sum(max(line.quantity, 0) for line in materialized),
        composition=tuple(
            sorted((line.sku, line.unit, line.unit_verified) for line in materialized)
        ),
    )


# --- 단위가 섞인 재고의 점주 확인 (P71-F040b) ---------------------------------------------
#
# 사용자 결정(2026-10-10): 단위가 섞인 매장은 점주가 '재고 비교가 정확하지 않을 수 있음'을
# 확인한 기록이 있을 때만 캠페인 계획을 허용한다. 확인은 재고 단위 구성에 묶이고, 구성이
# 바뀌면 쓰지 않는다. 쿠폰 상한과 재고 수량을 비교하는 규칙의 의미는 바꾸지 않는다.

#: 점주가 확인하는 문장의 코드. 화면 문구는 이 코드를 표시용으로 옮긴 것이다.
MIXED_UNIT_ACK_STATEMENT = "mixed_unit_inventory_reference_only"

#: 확인을 남길 수 있는 역할. 직원, 점장, 감사 역할은 이 결정을 내리지 않는다.
MIXED_UNIT_ACK_ROLES: frozenset[str] = frozenset({"owner", "hq_admin"})

INVENTORY_BASIS_EXACT_UNIT = "exact_unit"
INVENTORY_BASIS_REFERENCE_ONLY = "reference_only_mixed_units"
INVENTORY_BASIS_ACKNOWLEDGEMENT_REQUIRED = "acknowledgement_required"
INVENTORY_BASIS_NOT_ACKNOWLEDGEABLE = "not_acknowledgeable"


def unit_composition_fingerprint(composition: Iterable[UnitCompositionLine]) -> str:
    """단위 구성의 지문. 순서와 수량에는 영향받지 않고, 품목과 단위가 바뀌면 달라진다."""

    return canonical_payload_hash(
        {
            "lines": [
                {"sku": sku, "unit": unit, "unit_verified": verified}
                for sku, unit, verified in sorted(composition)
            ]
        }
    )


def decide_inventory_basis(summary: StockUnitSummary, *, acknowledged: bool) -> str:
    """재고 비교를 어떤 근거로 할 수 있는지 정한다.

    - 단위가 하나이면 정확한 비교이고 확인이 필요 없다.
    - 단위 검증에 실패한 줄이 있으면 환산 규칙이 없으므로 확인으로 열 수 없다.
    - 검증된 단위가 둘 이상이면 확인이 있을 때만 참고용 비교를 허용한다.
    """

    if summary.summable:
        return INVENTORY_BASIS_EXACT_UNIT
    if summary.unsummable_skus:
        return INVENTORY_BASIS_NOT_ACKNOWLEDGEABLE
    if not acknowledged:
        return INVENTORY_BASIS_ACKNOWLEDGEMENT_REQUIRED
    return INVENTORY_BASIS_REFERENCE_ONLY
