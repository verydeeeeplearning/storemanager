"""F05 direct-ingredient-cost margin read API over the existing MON-02 formula."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal, NoReturn
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.contribution import (
    BREAK_EVEN_BASIS,
    CONTRIBUTION_METRIC_SCOPE,
    BreakEvenEstimate,
    ContributionLine,
    ContributionTotals,
    VariableCost,
)
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.source_event_receipt import MENU_COSTS_SOURCE, SALES_SOURCE
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import StoreMarginRate
from src.domain.services.case_ownership import CaseOwnership, resolve_case_ownership
from src.domain.services.contribution_calc import (
    break_even,
    compute_contribution_line,
    contribution_totals,
)
from src.domain.services.korea_time import KST
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.services.margin_calc import (
    compute_margin_report,
    compute_menu_margin,
    input_quality_score,
)
from src.domain.services.margin_observation import (
    RULESET_VERSION,
    MarginExceptionFinding,
    detect_margin_exceptions,
)
from src.domain.services.sales_source_reconciliation import select_counted_rows
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import (
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import is_tenant_wide, require_store_in_scope
from src.infrastructure.api.feature_entitlements import (
    require_store_feature,
    store_feature_decision,
)
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.source_event_receipts import (
    insert_source_receipt,
    menu_cost_receipt_payload,
    sales_receipt_payload,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.finance")
"""🔒 서울 영업일. 이 레포는 UTC 날짜를 심어 다음 날 마진이 빈 화면이 된 적이 있다."""

_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
# These are the source values that can be linked to a durable POS webhook marker.
# ``pos`` is retained for the direct driver path; its rows have no webhook marker
# and therefore remain eligible until a source-specific verification contract exists.
_POS_SOURCE_VALUES = frozenset(
    {"pos", "live", "pos_partner", "toss", "tossplace", "toss_place", "payhere", "okpos", "codef"}
)


def _snapshot_ownership(snapshot: Mapping[str, Any]) -> CaseOwnership:
    """저장된 생성자 역할에서 케이스 소유를 정한다(진단 #21).

    여기 역할은 **과거에 기록된 값**이라 오늘의 역할 가드가 지켜주지 않는다 —
    역할 어휘가 바뀌거나 옛 행이 남아 있어도 조회가 500으로 죽어선 안 된다.
    """
    return resolve_case_ownership(snapshot["created_role"], actor_id=snapshot["created_by"])


_EXCLUDED_COSTS = (
    "labor",
    "rent",
    "utilities",
    "payment_fees",
    "delivery_fees",
    "tax",
    "depreciation",
    "settlement_adjustments",
)

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]


class MarginObservationConflict(Exception):
    """An idempotency key was rebound to a different observation request."""


class _FinanceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VariableCostBreakdownDTO(_FinanceModel):
    """메뉴 1건에 재료비 **말고** 더 나가는 돈 (PLAN_56 Phase 3).

    🔒 세 항목은 0 이상이다. 음수 변동비는 비용이 아니라 수익이고, 그런 입력은 실수다 —
       도메인 값객체·DB CHECK 와 같은 불변식을 계약에서도 못박는다.
    """

    packaging_krw: int = Field(ge=0)
    supplies_krw: int = Field(ge=0)
    other_krw: int = Field(ge=0)

    @property
    def total_krw(self) -> int:
        return self.packaging_krw + self.supplies_krw + self.other_krw


class MarginLineDTO(_FinanceModel):
    menu_id: str
    name: str
    units_sold: int
    sell_price_krw: int = Field(ge=0)
    direct_ingredient_cost_per_unit_krw: int = Field(ge=0)
    sales_krw: int
    direct_ingredient_cost_krw: int
    direct_cost_margin_krw: int
    direct_cost_margin_rate: float
    zone: Literal["loss", "thin", "healthy"]
    cost_basis_kind: Literal["recipe", "menu_cost"]
    cost_input_ref: str
    sales_input_refs: tuple[str, ...]

    # ── 공헌이익 (PLAN_56 Phase 3) ────────────────────────────────────────────
    #
    # 🔴 **입력이 없으면 전부 `None` 이다 — 0이 아니다.** 변동비를 안 넣은 메뉴에 0을
    #    채우면 *"그 메뉴는 변동비가 없다"* 는 거짓이 되고, 화면의 이익이 실제보다 커진다.
    #    화면은 `None` 인 줄의 그 칸을 **비운다**(0원 금지 — `feature-views.test.ts`).
    #
    # ⚠️ **음수는 막지 않는다.** 팔수록 손해인 메뉴는 실재하고, 그것을 찾아 주는 것이
    #    이 값의 목적이다. `zone == "loss"` 가 재료비 기준으로 같은 말을 한다.
    variable_cost_krw: int | None = None
    """단위당 변동비 합(재료비 **제외**). 🔒 재료비는 `direct_ingredient_cost_per_unit_krw`."""
    variable_cost_breakdown: VariableCostBreakdownDTO | None = None
    contribution_margin_krw: int | None = None
    """줄 전체 공헌이익 = (판매가 − 재료비 − 변동비) × 판매수량."""
    contribution_margin_rate: float | None = None


# ⚠️ 또래 조회는 매장마다 질의 두 번이다. 상한 없이 두면 매장이 많은 테넌트에서
#    한 번의 마진 조회가 매장 수만큼 불어난다. 자른 사실은 `store_count` 로 드러난다.
_PEER_BASELINE_MAX_STORES = 30

# ⚠️ 추이는 하루당 조회 두 번이다. 상한이 없으면 한 번의 요청이 임의로 길어진다.
_TREND_MIN_DAYS = 1
_TREND_MAX_DAYS = 30


class MarginPeerBaselineDTO(_FinanceModel):
    """**표준 대비** 비교의 근거 (PLAN_54 C2 Phase 2).

    🔴 브리핑 카드는 *"마진이 표준 대비 4.2%p 낮습니다"* 라고 말하는데, 그 "표준"이
       백엔드 어디에도 없었다 — 카드 제목은 시드가 심은 문자열이었고, 마진 응답에는
       비교 개념이 아예 없었다. 점주가 *"표준은 어디 나오나요"* 라고 물으면 답할
       화면이 없다.

    🔒 **표준 = 그날 마진이 계산된, 호출자가 볼 수 있는 다른 매장들의 중앙값.**
       설정값이 아니라 **관측값**이다 — 그래서 근거가 데이터 안에 있고, 아직 아무도
       목표를 입력하지 않았다는 이유로 fail-closed 되지 않는다.

    🔒 **또래가 없으면 이 객체 자체가 `None` 이다.** 0 이나 자기 자신을 표준이라 하면
       격차가 **항상 0%p** 가 되어 "아무 문제 없다" 는 거짓 신호가 된다.
    """

    basis: Literal["tenant_peer_median"] = "tenant_peer_median"
    store_count: int = Field(ge=1)
    """비교에 쓰인 **다른** 매장 수. 자기 자신은 세지 않는다."""
    direct_cost_margin_rate: float
    delta_pp: float
    """이 매장 − 표준, **%p**. 음수면 표준보다 낮다."""


class BreakEvenDTO(_FinanceModel):
    """신고 고정비 기준 손익분기 **추정** (PLAN_56 Phase 3).

    🔴 **영업이익 계산이 아니다.** 점주가 직접 적은 고정비를 공헌이익률로 나눈 값이고,
       그 근거가 `basis` 에 **값으로** 남는다 — 산문으로만 적으면 화면을 옮길 때 사라진다.

    🔒 **그릴 수 없으면 이 객체가 아예 없다.** 고정비 미신고를 0원으로 그리면
       *"이미 흑자"* 가 되고, 공헌이익률 0 이하를 숫자로 그리면 무한대를 금액으로 쓴다.
    """

    monthly_fixed_cost_krw: int = Field(ge=0)
    monthly_break_even_sales_krw: int = Field(ge=0)
    #: 영업일수를 **신고했을 때만** 채워진다. 🔒 30일로 짐작하지 않는다.
    daily_break_even_sales_krw: int | None = None
    operating_days_per_month: int | None = None
    basis: Literal["declared_fixed_costs"] = BREAK_EVEN_BASIS


class MarginContributionDTO(_FinanceModel):
    """공헌이익 구획 (PLAN_56 Phase 3 · 피드백 P3).

    🔴 **재료비만 뺀 숫자와 같은 화면에 나온다.** 그래서 `metric_scope` 로 서로 다른 값임을
       스스로 말한다 — 두 금액이 같은 뜻으로 읽히는 것이 이 Phase 가 고치려는 오독이다.

    🔒 **변동비를 입력한 메뉴들만** 합산한다. 미입력 메뉴를 0으로 채우면 합계가 실제보다
       커지므로, 빠졌다는 사실을 `totals_scope` 와 두 개수로 드러낸다.
    """

    metric_scope: Literal["sales_minus_ingredient_and_declared_variable_cost"] = (
        CONTRIBUTION_METRIC_SCOPE
    )
    #: 🔒 **우리가 실제로 뺀 것만** 적는다. 수수료·임대료는 여기 없다(`excluded_costs` 참조).
    included_costs: tuple[str, ...] = (
        "direct_ingredient_cost",
        "packaging",
        "supplies",
        "other_variable",
    )
    total_contribution_margin_krw: int
    contribution_margin_rate: float | None
    total_variable_cost_krw: int
    """재료비 **제외** 변동비 합계. 재료비는 `total_direct_ingredient_cost_krw` 에 있다."""
    covered_menu_count: int = Field(ge=0)
    total_menu_count: int = Field(ge=0)
    #: 🔒 어휘는 `MarginReadModelDTO.totals_scope` 와 **글자까지 같다** — 같은 질문이다.
    totals_scope: Literal["all_priced_sales", "included_lines_only", "unavailable"]
    break_even: BreakEvenDTO | None = None

    @property
    def uncovered_menu_count(self) -> int:
        """변동비를 아직 안 넣은 메뉴 수. ⚠️ 합계 옆에 그려야 점주가 믿을 만큼만 믿는다."""
        return max(0, self.total_menu_count - self.covered_menu_count)


class MarginReadModelDTO(_FinanceModel):
    store_id: str
    business_date: date
    metric_name: Literal["direct_cost_margin_krw"] = "direct_cost_margin_krw"
    metric_label: Literal["상품 직접 원재료비 기준 마진"] = "상품 직접 원재료비 기준 마진"
    metric_definition_version: Literal["f05.direct_cost_margin.v1"] = "f05.direct_cost_margin.v1"
    metric_scope: Literal["sales_minus_direct_ingredient_cost"] = (
        "sales_minus_direct_ingredient_cost"
    )
    sales_value_basis: Literal["configured_sell_price_x_units_sold"] = (
        "configured_sell_price_x_units_sold"
    )
    included_costs: tuple[str, ...]
    excluded_costs: tuple[str, ...]
    calculation_status: Literal["complete", "partial", "blocked"]
    totals_scope: Literal["all_priced_sales", "included_lines_only", "unavailable"]
    lines: tuple[MarginLineDTO, ...]
    total_sales_krw: int | None
    total_direct_ingredient_cost_krw: int | None
    total_direct_cost_margin_krw: int | None
    direct_cost_margin_rate: float | None
    input_quality_score: float = Field(ge=0, le=1)
    input_completeness_ratio: float = Field(ge=0, le=1)
    missing_fields: tuple[str, ...]
    excluded_menu_ids: tuple[str, ...]
    accuracy_warnings: tuple[str, ...]
    peer_baseline: MarginPeerBaselineDTO | None = None
    #: 🔴 **변동비 입력이 하나도 없으면 이 구획 자체가 없다** — 0원 합계는 거짓이다.
    contribution: MarginContributionDTO | None = None
    settlement_status: Literal["unavailable"] = "unavailable"
    forbidden_claims: tuple[str, ...]
    #: 🔒 **벽을 넘는 것이 아니라 고쳐 적는다** (PLAN_56 D3b).
    #:
    #: `operating_profit` 금지는 그대로 산다 — 고정비를 **뺀 적이 없으므로** 그렇게 부를 수
    #: 없다. 그런데 손익분기는 *신고한 고정비를 나눈 추정* 이라 다른 주장이고, 금지 목록만
    #: 있으면 그 구분이 산문에만 남는다. 허용도 **값으로** 적어야 화면이 따라간다.
    #:
    #: ⚠️ 두 목록은 겹치지 않는다. 겹치면 어느 쪽이 이기는지 알 길이 없다.
    allowed_claims: tuple[str, ...] = ("break_even_estimate_from_declared_fixed_costs",)
    external_effect_count: Literal[0] = 0


class MarginFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: MarginReadModelDTO  # type: ignore[assignment]


class MarginTrendPointDTO(_FinanceModel):
    """하루 한 점. 🔒 **자료가 없는 날은 `None` 이다** — 0 이 아니다.

    휴무일과 "매출이 0원인 날" 은 다르다. 0 으로 채우면 추이가 바닥을 찍고 점주는
    없었던 폭락을 본다.
    """

    business_date: date
    calculation_status: Literal["complete", "partial", "blocked"]
    total_sales_krw: int | None
    total_direct_cost_margin_krw: int | None
    direct_cost_margin_rate: float | None


class MarginTrendComparisonDTO(_FinanceModel):
    """마지막 날 대비 **직전에 계산된 날**. 🔒 비교할 것이 없으면 이 객체가 없다."""

    previous_business_date: date
    sales_delta_krw: int
    margin_rate_delta_pp: float


class MarginTrendDTO(_FinanceModel):
    store_id: str
    points: tuple[MarginTrendPointDTO, ...]
    comparison: MarginTrendComparisonDTO | None = None


class MarginTrendEnvelopeDTO(_FinanceModel):
    data: MarginTrendDTO


class MenuCostEntryBody(_FinanceModel):
    """점주가 직접 적는 **메뉴 원가** (PLAN_54 C2 Phase 3).

    🔒 수정은 덮어쓰기가 아니라 **새 이력**이다. `menu_costs` 는 `effective_from`·
       `created_at` 으로 최신 것이 이기는 테이블이고(`0053`), 어제 계산이 왜 그랬는지
       되짚을 수 없으면 마진표는 근거 없는 숫자가 된다.
    """

    store_id: UUID
    menu_id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    unit_cost_krw: int = Field(ge=0)
    sell_price_krw: int = Field(ge=0)
    effective_from: date | None = None


class MenuCostEntryDTO(_FinanceModel):
    id: str
    store_id: str
    menu_id: str
    name: str
    unit_cost_krw: int
    sell_price_krw: int
    effective_from: date
    source: Literal["user_input"] = "user_input"


class MenuVariableCostBody(_FinanceModel):
    """점주가 직접 적는 **메뉴별 변동비** (PLAN_56 Phase 3 · 피드백 P3).

    🔒 **재료비는 여기서 받지 않는다**(D2a). 그것은 `menu-costs` 의 일이고, 두 사실은
       서로 다른 때에 서로 다른 이유로 바뀐다(매입가 ↔ 용기 거래처). 이력이 따로 가므로
       재료비를 새로 적어도 여기 값이 사라지지 않는다.

    ⚠️ **세 항목을 다 받는다 — 안 낸 항목은 0이다.** 부분 갱신을 허용하면 "이번엔 포장비만
       적었다" 가 나머지를 지운 것인지 그대로 둔 것인지 몸통만 봐서는 알 수 없다.
    """

    store_id: UUID
    menu_id: str = Field(min_length=1, max_length=200)
    packaging_krw: int = Field(ge=0)
    supplies_krw: int = Field(ge=0)
    other_krw: int = Field(ge=0)
    effective_from: date | None = None


class MenuVariableCostDTO(_FinanceModel):
    id: str
    store_id: str
    menu_id: str
    packaging_krw: int
    supplies_krw: int
    other_krw: int
    total_krw: int
    effective_from: date
    source: Literal["user_input"] = "user_input"


class StoreFixedCostBody(_FinanceModel):
    """매장 **월 고정비** 한 칸 (PLAN_56 Phase 3).

    임대료·인건비·공과금의 합계다. 쪼개 받지 않는 이유는, 쪼갠 칸을 아무도 다 안 채우면
    손익분기 구획이 통째로 안 나오기 때문이다 — 한 칸이면 점주가 5초에 답한다.

    🔒 **영업일수는 선택이다.** 안 적으면 일 목표를 그리지 않는다. 30일로 짐작하면
       주 5일 매장의 목표가 조용히 틀어지고, 틀린 목표는 맞는 목표와 똑같이 생겼다.
    """

    store_id: UUID
    monthly_fixed_cost_krw: int = Field(ge=0)
    operating_days_per_month: int | None = Field(default=None, ge=1, le=31)
    effective_from: date | None = None


class StoreFixedCostDTO(_FinanceModel):
    id: str
    store_id: str
    monthly_fixed_cost_krw: int
    operating_days_per_month: int | None
    effective_from: date


class SalesEntryBody(_FinanceModel):
    """점주가 직접 적는 **판매량** (PLAN_54 C2 Phase 3).

    🔒 금액은 받지 않는다. 마진 계산은 `설정된 판매가 × 수량` 이고
       (`sales_value_basis`), 여기서 금액을 따로 받으면 두 숫자가 갈려 화면이
       *"기록된 판매 금액이 설정된 판매가와 다릅니다"* 를 스스로 만들어 낸다.
    """

    store_id: UUID
    business_date: date
    menu_id: str = Field(min_length=1, max_length=200)
    units_sold: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=200)


class SalesEntryDTO(_FinanceModel):
    id: str
    store_id: str
    business_date: date
    menu_id: str
    units_sold: int
    source: Literal["user_input"] = "user_input"
    deduplicated: bool = False


class MarginObservationBody(_FinanceModel):
    store_id: UUID
    business_date: date
    idempotency_key: str = Field(min_length=8, max_length=200)


class MarginExceptionDTO(_FinanceModel):
    exception_id: str
    type: Literal[
        "cost_jump",
        "negative_margin",
        "low_margin",
        "missing_recipe",
        "sales_anomaly",
        "stale_input",
    ]
    subject_ref: str
    observed_value: dict[str, Any]
    baseline: dict[str, Any]
    evidence_refs: tuple[str, ...]
    state: Literal["open"]
    severity: Literal["attention", "urgent"]
    high_impact: bool


class MarginObservationDTO(_FinanceModel):
    snapshot_id: str
    store_id: str
    business_date: date
    recipe_watermark: str
    sales_watermark: str
    total_sales_krw: int | None
    total_direct_cost_krw: int | None
    direct_cost_margin_krw: int | None
    direct_cost_margin_rate: float | None
    exclusions: tuple[str, ...]
    confidence: float = Field(ge=0, le=1)
    ruleset_version: str
    data_source_mode: DataSourceMode
    calculation_status: Literal["complete", "partial", "blocked"]
    observed_at: datetime
    exceptions: tuple[MarginExceptionDTO, ...]
    projected_case_ids: tuple[str, ...]
    effect_capability: Literal["INTERNAL_WRITE"] = "INTERNAL_WRITE"
    approval_created: Literal[False] = False
    outbox_created: Literal[False] = False
    receipt_created: Literal[False] = False
    external_effect_count: Literal[0] = 0
    deduplicated: bool


def _source_mode(raw: object) -> DataSourceMode:
    value = str(raw or "user_input").strip().lower()
    if value == "fixture":
        raise InvalidValue("fixture margin inputs are prohibited")
    if value in _POS_SOURCE_VALUES:
        return DataSourceMode.LIVE
    if value == "csv":
        return DataSourceMode.CSV
    if value == "manual_attestation":
        return DataSourceMode.MANUAL_ATTESTATION
    return DataSourceMode.USER_INPUT


def _combined_mode(modes: set[DataSourceMode]) -> DataSourceMode:
    if not modes:
        return DataSourceMode.USER_INPUT
    if len(modes) == 1:
        return next(iter(modes))
    return DataSourceMode.MIXED


def _unique(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _aggregate_watermark(kind: str, values: tuple[str, ...], business_date: date) -> str:
    if not values:
        return f"{kind}:missing:{business_date.isoformat()}"
    return f"{kind}:sha256:{canonical_payload_hash({'watermarks': sorted(values)})}"


def _case_title(exception_type: str) -> str:
    return {
        "negative_margin": "직접원가 기준 적자 메뉴 확인 필요",
        "missing_recipe": "마진 계산용 레시피 입력 필요",
        "sales_anomaly": "마진 계산용 판매 입력 확인 필요",
        "stale_input": "오래된 마진 입력 갱신 필요",
    }.get(exception_type, "마진 예외 확인 필요")


class PostgresFinanceService:
    """Membership-scoped, read-only F05 projection over real State Plane rows."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Clock | None = None,
        stale_after: timedelta = timedelta(hours=24),
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._stale_after = stale_after
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    @staticmethod
    def _require_access(cur: Any, identity: ProductIdentity, store_id: str) -> tuple[str, ...]:
        """접근을 강제하고 **호출자의 매장 목록**을 돌려준다.

        🔒 목록을 돌려주는 이유는 또래 표준(`_peer_baseline`)이 그것을 쓰기 때문이다.
           거기서 멤버십을 다시 조회하면 인가 판정이 두 곳이 되고, 이 레포는 그때
           한쪽만 갱신되는 것을 이미 겪었다.
        """
        if identity.role not in _READ_ROLES:
            raise PermissionDenied("finance margin reads are restricted to operations roles")
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        member_store_ids = require_store_in_scope(cur, identity, store_id)
        require_store_feature(cur, identity, store_id, feature="F05")
        return member_store_ids

    @staticmethod
    def _read_inputs(
        cur: Any, identity: ProductIdentity, store_id: str, business_date: date
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        cur.execute(
            "SELECT DISTINCT ON (menu_id) id::text, menu_id, name, unit_cost_krw, "
            "sell_price_krw, priced, store_id::text, basis_kind, source, source_ref, "
            "effective_from, created_at FROM menu_costs WHERE tenant_id=%s "
            "AND (store_id=%s OR store_id IS NULL) AND effective_from<=%s "
            "ORDER BY menu_id, (store_id IS NOT NULL) DESC, effective_from DESC, "
            "created_at DESC, id DESC",
            (identity.tenant_id, store_id, business_date),
        )
        costs = [dict(row) for row in cur.fetchall()]
        cur.execute(
            "SELECT s.id::text, s.menu_id, s.units_sold, s.qty, s.amount, s.source, "
            "s.source_row_id, s.business_date, s.sold_at, s.ingested_at, ("
            "lower(COALESCE(s.source,'')) = ANY(%s::text[]) "
            "AND EXISTS (SELECT 1 FROM pos_webhook_events AS marker "
            "WHERE marker.tenant_id=s.tenant_id AND marker.store_id=s.store_id "
            "AND lower(marker.provider)=lower(s.source) "
            "AND marker.payload_ref=s.raw_payload_ref "
            "AND COALESCE(marker.downstream_status,'pending') <> 'ready')"
            ") AS pos_quality_blocked FROM sales AS s WHERE s.tenant_id=%s "
            "AND s.store_id=%s AND COALESCE(s.business_date, "
            "timezone('Asia/Seoul', s.sold_at)::date)=%s ORDER BY s.ingested_at, s.id",
            (sorted(_POS_SOURCE_VALUES), identity.tenant_id, store_id, business_date),
        )
        # P71-F051: 같은 메뉴가 여러 원천(POS, 파일, 수기)에서 오면 우선순위가 가장 높은 원천의
        # 행만 집계에 쓴다. 낮은 원천의 행은 지우지 않고 `sales-reconciliation` 대사에 남는다.
        sales = select_counted_rows([dict(row) for row in cur.fetchall()])
        return costs, [dict(row) for row in sales]

    @staticmethod
    def _read_contribution_inputs(
        cur: Any, identity: ProductIdentity, store_id: str, business_date: date
    ) -> tuple[dict[str, VariableCost], dict[str, Any] | None]:
        """메뉴별 변동비 + 매장 월 고정비 (PLAN_56 Phase 3).

        🔒 **`_read_inputs` 를 늘리지 않았다.** 그 함수는 호출자가 셋이고 둘(케이스 투영·
           관측 기록)은 공헌이익을 쓰지 않는다. 반환 튜플을 늘리면 그 둘이 쓰지도 않는
           질의 둘을 매번 더 돌린다.

        🔴 **행이 없는 메뉴는 딕셔너리에 없다** — `VariableCost(0,0,0)` 을 채우지 않는다.
           그 구분이 *"변동비가 0원인 메뉴"* 와 *"아직 안 넣은 메뉴"* 를 가른다.

        🔒 정렬은 `menu_costs` 와 **같다**(매장 지정 행이 테넌트 기본을 이긴다). 한쪽만
           다른 규칙을 쓰면 같은 메뉴에서 다른 매장의 값이 짝지어진다.
        """
        cur.execute(
            "SELECT DISTINCT ON (menu_id) menu_id, packaging_krw, supplies_krw, other_krw "
            "FROM menu_variable_costs WHERE tenant_id=%s "
            "AND (store_id=%s OR store_id IS NULL) AND effective_from<=%s "
            "ORDER BY menu_id, (store_id IS NOT NULL) DESC, effective_from DESC, "
            "created_at DESC, id DESC",
            (identity.tenant_id, store_id, business_date),
        )
        variable = {
            str(row["menu_id"]): VariableCost(
                packaging_krw=int(row["packaging_krw"]),
                supplies_krw=int(row["supplies_krw"]),
                other_krw=int(row["other_krw"]),
            )
            for row in cur.fetchall()
        }
        cur.execute(
            "SELECT monthly_fixed_cost_krw, operating_days_per_month FROM store_fixed_costs "
            "WHERE tenant_id=%s AND store_id=%s AND effective_from<=%s "
            "ORDER BY effective_from DESC, created_at DESC, id DESC LIMIT 1",
            (identity.tenant_id, store_id, business_date),
        )
        fixed_row = cur.fetchone()
        return variable, (dict(fixed_row) if fixed_row else None)

    @staticmethod
    def _contribution_for(
        *,
        menu_id: str,
        name: str,
        sell_price_krw: int,
        unit_cost_krw: int,
        units: int,
        variable: VariableCost | None,
        warnings: list[str],
    ) -> ContributionLine | None:
        """변동비가 입력된 메뉴만 공헌이익을 낸다. 🔴 없으면 `None` — 0이 아니다.

        ⚠️ **위생 검사에 걸린 줄도 `None` 이다.** 부자재만으로 판매가를 넘는 것은 자릿수
           실수이므로 계산을 접고 `accuracy_warnings` 로 드러낸다 — 조용히 버리면 점주는
           자기가 넣은 값이 왜 화면에 없는지 알 수 없다.
        """
        if variable is None:
            return None
        try:
            return compute_contribution_line(
                menu_id=menu_id,
                name=name,
                sell_price_krw=sell_price_krw,
                direct_ingredient_cost_per_unit_krw=unit_cost_krw,
                variable=variable,
                units_sold=units,
            )
        except ValueError:
            warnings.append(f"variable_cost_exceeds_sell_price:{menu_id}")
            return None

    @staticmethod
    def _contribution_block(
        lines: list[ContributionLine],
        *,
        priced_menu_count: int,
        fixed_cost_row: dict[str, Any] | None,
    ) -> MarginContributionDTO | None:
        """공헌이익 구획. 🔴 **입력이 하나도 없으면 구획 자체가 없다.**

        0원 합계를 내면 *"변동비가 없다"* 로 읽혀 이익이 실제보다 커 보인다 — 그것이
        이 Phase 가 고치려는 오독이므로, 없을 때는 아무 숫자도 그리지 않는다.

        🔒 **분모는 *팔린* 메뉴가 아니라 *마진을 낸* 메뉴다.** 원가가 없어 제외된 메뉴는
           이미 `excluded_menu_ids` 와 바깥 `totals_scope` 가 말한다 — 이 칸이 그것까지
           세면 한 숫자가 **두 질문에 답하게** 되고, 화면은 *"변동비를 안 적어서"* 빠진
           것과 *"원가가 없어서"* 빠진 것을 구별하지 못한다(`[[one-field-two-questions]]`).
        """
        totals: ContributionTotals = contribution_totals(lines, total_menu_count=priced_menu_count)
        if totals.total_contribution_krw is None:
            return None

        estimate: BreakEvenEstimate | None = None
        if fixed_cost_row is not None:
            estimate = break_even(
                monthly_fixed_cost_krw=int(fixed_cost_row["monthly_fixed_cost_krw"]),
                contribution_margin_rate=totals.contribution_margin_rate,
                operating_days_per_month=fixed_cost_row["operating_days_per_month"],
            )
        return MarginContributionDTO(
            total_contribution_margin_krw=totals.total_contribution_krw,
            contribution_margin_rate=totals.contribution_margin_rate,
            total_variable_cost_krw=sum(
                line.variable.total_krw * line.units_sold for line in lines
            ),
            covered_menu_count=totals.covered_menu_count,
            total_menu_count=totals.total_menu_count,
            totals_scope=totals.totals_scope.value,
            break_even=(
                None
                if estimate is None
                else BreakEvenDTO(
                    monthly_fixed_cost_krw=estimate.monthly_fixed_cost_krw,
                    monthly_break_even_sales_krw=estimate.monthly_break_even_sales_krw,
                    daily_break_even_sales_krw=estimate.daily_break_even_sales_krw,
                    operating_days_per_month=estimate.operating_days_per_month,
                )
            ),
        )

    @staticmethod
    def _normalize_sales(
        sales_rows: list[dict[str, Any]],
    ) -> tuple[dict[str, int], dict[str, Decimal], dict[str, list[str]], int, list[str]]:
        """판매 행 → 메뉴별 수량·금액·근거. 읽을 수 없는 행은 `missing` 으로 남긴다.

        A POS webhook is persisted before its downstream quality callback runs.  The
        durable marker therefore travels with the sales row and is treated as an
        invalid finance input until it is explicitly ``ready``.  Manual rows and
        legacy/direct POS rows without a linked marker keep their existing meaning.
        """
        units_by_menu: dict[str, int] = {}
        amount_by_menu: dict[str, Decimal] = {}
        refs_by_menu: dict[str, list[str]] = {}
        invalid = 0
        missing: list[str] = []
        for row in sales_rows:
            _source_mode(row.get("source"))
            if PostgresFinanceService._is_pos_quality_blocked(row):
                invalid += 1
                missing.append(f"sales.row:{row['id']}.pos_quality")
                continue
            menu_id = str(row.get("menu_id") or "").strip()
            units = row.get("units_sold")
            units = row.get("qty") if units is None else units
            if not menu_id or units is None:
                invalid += 1
                missing.append(f"sales.row:{row['id']}.menu_id_or_units_sold")
                continue
            units_by_menu[menu_id] = units_by_menu.get(menu_id, 0) + int(units)
            amount = row.get("amount")
            if amount is not None:
                amount_by_menu[menu_id] = amount_by_menu.get(menu_id, Decimal(0)) + Decimal(
                    str(amount)
                )
            refs_by_menu.setdefault(menu_id, []).append(f"sales:{row['id']}")
        if not sales_rows:
            missing.append("sales")
        return units_by_menu, amount_by_menu, refs_by_menu, invalid, missing

    @staticmethod
    def _is_pos_quality_blocked(row: Mapping[str, Any]) -> bool:
        """Return whether a linked POS marker keeps a row out of finance aggregates.

        The SQL reader computes ``pos_quality_blocked`` from the tenant/store/payload
        relationship to ``pos_webhook_events``.  Keeping this small source guard in
        the normalizer also protects manual rows if a caller supplies a generic row
        shape with an unrelated marker field.
        """
        source = str(row.get("source") or "").strip().lower()
        return source in _POS_SOURCE_VALUES and row.get("pos_quality_blocked") is True

    @staticmethod
    def _normalize_costs(
        cost_rows: list[dict[str, Any]],
    ) -> tuple[dict[str, dict[str, Any]], list[str]]:
        """원가 행 → 메뉴별 원가. 값이 갖춰지지 않은 행은 `missing` 으로 남긴다."""
        costs_by_menu: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        for row in cost_rows:
            _source_mode(row.get("source"))
            menu_id = str(row.get("menu_id") or "").strip()
            valid = (
                bool(menu_id)
                and row.get("priced") is True
                and row.get("unit_cost_krw") is not None
                and row.get("sell_price_krw") is not None
                and int(row["unit_cost_krw"]) >= 0
                and int(row["sell_price_krw"]) >= 0
            )
            if not valid:
                missing.append(f"menu_cost.row:{row['id']}.priced_direct_cost")
                continue
            costs_by_menu[menu_id] = row
        return costs_by_menu, missing

    @staticmethod
    def _priced_menus(
        units_by_menu: dict[str, int], costs_by_menu: dict[str, dict[str, Any]]
    ) -> tuple[list[tuple[str, dict[str, Any], int, Any]], list[str], list[str]]:
        """가격이 매겨진 메뉴만 골라 도메인 줄을 만든다.

        🔒 **본 매장과 또래가 이 함수 하나를 쓴다.** 두 벌로 두면 같은 값을 만드는 코드가
           둘이 되고, 이 레포는 그때 반드시 한쪽만 테스트된다는 것을 이미 겪었다
           (*"코드가 둘인데 테스트가 하나"*). 표준이 본 매장과 다른 규칙으로 계산되면
           격차가 조용히 틀리고, 그 틀림은 화면에서 구별되지 않는다.
        """
        priced: list[tuple[str, dict[str, Any], int, Any]] = []
        excluded: list[str] = []
        missing: list[str] = []
        for menu_id in sorted(units_by_menu):
            cost = costs_by_menu.get(menu_id)
            if cost is None:
                excluded.append(menu_id)
                missing.append(f"recipe_or_menu_cost:{menu_id}")
                continue
            units = units_by_menu[menu_id]
            line = compute_menu_margin(
                menu_id=menu_id,
                name=str(cost.get("name") or menu_id),
                unit_cost_krw=int(cost["unit_cost_krw"]),
                sell_price_krw=int(cost["sell_price_krw"]),
                units_sold=units,
            )
            priced.append((menu_id, cost, units, line))
        return priced, excluded, missing

    def _peer_rates(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
        member_store_ids: tuple[str, ...],
    ) -> list[float]:
        """호출자가 볼 수 있는 **다른** 매장들의 그날 마진율 (PLAN_54 C2 Phase 2).

        🔒 **인가가 계산보다 먼저다.** 또래를 읽는 것은 다른 매장 데이터를 읽는 것이다.
           테넌트 경계는 RLS 가 막지만, 같은 테넌트 안에서도 **호출자가 볼 수 있는
           매장만** 세야 한다 — 아니면 매장 하나만 맡은 점장이 다른 지점 마진을
           중앙값으로 역산할 수 있다.

        ⚠️ 반드시 `margins()` 의 트랜잭션 **안**에서 부른다. 밖으로 빼면 RLS GUC 가
           풀린 연결에서 다른 매장을 읽게 된다.
        """
        if is_tenant_wide(identity):
            cur.execute(
                "SELECT id::text AS id FROM stores WHERE tenant_id=%s AND id<>%s ORDER BY id",
                (identity.tenant_id, store_id),
            )
            peer_ids = [str(row["id"]) for row in cur.fetchall()]
        else:
            peer_ids = [peer for peer in member_store_ids if peer != store_id]

        # A draft peer must not close an eligible primary store. Exclude it from the
        # comparison sample, using the same entitlement rule as explicit targets;
        # no eligible peers retains the existing unavailable baseline (never 0%).
        eligible_peer_ids = tuple(
            peer
            for peer in peer_ids[:_PEER_BASELINE_MAX_STORES]
            if store_feature_decision(cur, identity, peer, feature="F05").allowed
        )
        rows = self.rate_rows(
            cur,
            identity,
            store_ids=eligible_peer_ids,
            business_date=business_date,
        )
        return [row.margin_rate for row in rows]

    def rate_rows(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        store_ids: tuple[str, ...],
        business_date: date,
    ) -> list[StoreMarginRate]:
        """매장별 그날 공헌이익 — **이 하나를 또래 표준과 대화 표면이 함께 쓴다**.

        🔒 여기가 갈라지면 화면이 말하는 "표준"과 대화가 말하는 "표준"이 달라지고, 그
           불일치는 점주가 둘을 나란히 볼 때만 드러난다. `_priced_menus` 가 이미 같은
           이유로 한 벌인 것과 같은 규칙이다.

        ⚠️ 반드시 호출자의 트랜잭션·스코프 **안**에서 부른다(RLS GUC).
        """
        rows: list[StoreMarginRate] = []
        for target_id in store_ids:
            require_store_feature(cur, identity, target_id, feature="F05")
            cost_rows, sales_rows = self._read_inputs(cur, identity, target_id, business_date)
            units_by_menu, _, _, _, _ = self._normalize_sales(sales_rows)
            costs_by_menu, _ = self._normalize_costs(cost_rows)
            priced, _, _ = self._priced_menus(units_by_menu, costs_by_menu)
            # 🔒 그날 계산이 안 되는 매장은 **세지 않는다.** 0% 로 세면 표준이 통째로
            #    끌려 내려가고, 매출이 없던 매장 하나가 다른 매장을 적자처럼 보이게 한다.
            if not sales_rows or not priced:
                continue
            report = compute_margin_report(
                [line for _, _, _, line in priced],
                tenant_id=identity.tenant_id,
                generated_at=business_date.isoformat(),
                quality_score=1.0,
            )
            if report.overall_margin_rate is None:
                continue
            rows.append(
                StoreMarginRate(
                    store_id=target_id,
                    # 이름은 호출자가 채운다 — 또래 표준은 이름을 안 쓰고, 여기서 매장마다
                    # 한 번 더 조회하면 12곳에 12쿼리가 그냥 붙는다.
                    name="",
                    revenue_krw=report.total_revenue_krw,
                    direct_cost_krw=report.total_cost_krw,
                    margin_rate=report.overall_margin_rate,
                )
            )
        return rows

    @staticmethod
    def _baseline_from(rates: list[float], own_rate: float | None) -> MarginPeerBaselineDTO | None:
        """또래 마진율들 → 표준과 격차. 순수 함수라 경계 조건이 눈에 보인다.

        🔒 **또래가 없거나 자기 마진을 못 냈으면 `None` 이다.** 0 이나 자기 자신을
           표준이라 하면 격차가 **항상 0%p** 가 되어 "아무 문제 없다" 는 거짓 신호가
           된다. 비교할 것이 없는데 표준만 덩그러니 보여줘도 그 숫자가 이 매장의
           것으로 읽힌다.
        """
        if own_rate is None or not rates:
            return None
        ordered = sorted(rates)
        middle = len(ordered) // 2
        median = (
            ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
        )
        return MarginPeerBaselineDTO(
            store_count=len(ordered),
            direct_cost_margin_rate=round(median, 6),
            # %p 는 **비율 차이**다. 0.658 - 0.70 = -0.042 → -4.2%p.
            delta_pp=round((own_rate - median) * 100, 6),
        )

    def _source_evidence(
        self,
        *,
        rows: list[dict[str, Any]],
        kind: Literal["sales", "menu_costs"],
        store_id: str,
        business_date: date,
        missing_fields: tuple[str, ...],
        completeness_ratio: float,
        now: datetime,
    ) -> tuple[SourceEvidenceDTO, ...]:
        grouped: dict[DataSourceMode, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(_source_mode(row.get("source")), []).append(row)
        evidence: list[SourceEvidenceDTO] = []
        for mode in sorted(grouped, key=str):
            group = grouped[mode]
            time_field = "ingested_at" if kind == "sales" else "created_at"
            newest = max(group, key=lambda row: row[time_field])
            observed_at = newest[time_field]
            if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
                raise InvalidValue(f"{kind} provenance timestamp is invalid")
            stale_after = observed_at + self._stale_after
            evidence.append(
                SourceEvidenceDTO(
                    source_ref=f"{kind}:{mode.value.lower()}:{store_id}:{business_date}",
                    source_mode=mode,
                    observed_at=observed_at,
                    watermark=f"{kind}:{newest['id']}",
                    freshness=FreshnessDTO(
                        source_mode=mode,
                        observed_at=observed_at,
                        watermark=f"{kind}:{newest['id']}",
                        stale_after=stale_after,
                        is_stale=now > stale_after,
                        missing_fields=missing_fields,
                        completeness_ratio=completeness_ratio,
                    ),
                )
            )
        return tuple(evidence)

    def margins(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
    ) -> MarginFeatureEnvelopeDTO:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.margins_from_cursor(
                    cur, identity, store_id=store_id, business_date=business_date
                )

    def margins_from_cursor(
        self, cur: Any, identity: ProductIdentity, *, store_id: str, business_date: date
    ) -> MarginFeatureEnvelopeDTO:
        """Reuse the canonical projection inside an already scoped publication transaction."""
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("finance projection clock must be timezone-aware")
        member_store_ids = self._require_access(cur, identity, store_id)
        cost_rows, sales_rows = self._read_inputs(cur, identity, store_id, business_date)
        variable_by_menu, fixed_cost_row = self._read_contribution_inputs(
            cur, identity, store_id, business_date
        )
        peer_rates = self._peer_rates(
            cur,
            identity,
            store_id=store_id,
            business_date=business_date,
            member_store_ids=member_store_ids,
        )

        warnings: list[str] = []
        # 🔒 정규화·가격 판정은 **또래 매장과 같은 함수**를 쓴다(PLAN_54 C2 Phase 2).
        #    표준이 본 매장과 다른 규칙으로 계산되면 격차가 조용히 틀리고, 그 틀림은
        #    화면에서 구별되지 않는다.
        (
            units_by_menu,
            amount_by_menu,
            sales_refs_by_menu,
            invalid_sales_rows,
            sales_missing,
        ) = self._normalize_sales(sales_rows)
        costs_by_menu, cost_missing = self._normalize_costs(cost_rows)
        priced_menus, excluded_menu_ids, priced_missing = self._priced_menus(
            units_by_menu, costs_by_menu
        )
        missing: list[str] = [*sales_missing, *cost_missing, *priced_missing]

        domain_lines = []
        response_lines: list[MarginLineDTO] = []
        contribution_lines: list[ContributionLine] = []
        for menu_id, cost, units, line in priced_menus:
            unit_cost = int(cost["unit_cost_krw"])
            sell_price = int(cost["sell_price_krw"])
            domain_lines.append(line)
            configured_sales = sell_price * units
            observed_amount = amount_by_menu.get(menu_id, Decimal(0))
            if observed_amount and observed_amount != configured_sales:
                warnings.append(f"sales_amount_differs_from_configured_price:{menu_id}")
            contribution = self._contribution_for(
                menu_id=menu_id,
                name=line.name,
                sell_price_krw=sell_price,
                unit_cost_krw=unit_cost,
                units=units,
                variable=variable_by_menu.get(menu_id),
                warnings=warnings,
            )
            if contribution is not None:
                contribution_lines.append(contribution)
            response_lines.append(
                MarginLineDTO(
                    menu_id=menu_id,
                    name=line.name,
                    units_sold=units,
                    sell_price_krw=sell_price,
                    direct_ingredient_cost_per_unit_krw=unit_cost,
                    sales_krw=configured_sales,
                    direct_ingredient_cost_krw=unit_cost * units,
                    direct_cost_margin_krw=line.direct_cost_margin_krw,
                    direct_cost_margin_rate=line.margin_rate,
                    zone=line.zone.value,
                    cost_basis_kind=cost["basis_kind"],
                    cost_input_ref=f"menu_cost:{cost['id']}",
                    sales_input_refs=tuple(sales_refs_by_menu[menu_id]),
                    # 🔴 변동비를 안 넣은 메뉴는 여기가 전부 `None` 이다 — 0이 아니다.
                    variable_cost_krw=(
                        None if contribution is None else contribution.variable.total_krw
                    ),
                    variable_cost_breakdown=(
                        None
                        if contribution is None
                        else VariableCostBreakdownDTO(
                            packaging_krw=contribution.variable.packaging_krw,
                            supplies_krw=contribution.variable.supplies_krw,
                            other_krw=contribution.variable.other_krw,
                        )
                    ),
                    contribution_margin_krw=(
                        None if contribution is None else contribution.contribution_margin_krw
                    ),
                    contribution_margin_rate=(
                        None if contribution is None else contribution.contribution_margin_rate
                    ),
                )
            )

        sold_menu_count = len(units_by_menu)
        priced_count = len(response_lines)
        row_completeness = (
            (len(sales_rows) - invalid_sales_rows) / len(sales_rows) if sales_rows else 0.0
        )
        cost_completeness = priced_count / sold_menu_count if sold_menu_count else 0.0
        completeness = round(min(row_completeness, cost_completeness), 6)
        sales_modes = {_source_mode(row.get("source")) for row in sales_rows}
        base_quality = input_quality_score(
            total_menus=sold_menu_count,
            menus_priced=priced_count,
            sales_from_pos=bool(sales_modes) and sales_modes == {DataSourceMode.LIVE},
        )
        quality = round(base_quality * row_completeness, 6)
        report = compute_margin_report(
            domain_lines,
            tenant_id=identity.tenant_id,
            generated_at=now.isoformat(),
            quality_score=quality,
        )

        sales_evidence = self._source_evidence(
            rows=sales_rows,
            kind="sales",
            store_id=store_id,
            business_date=business_date,
            missing_fields=tuple(item for item in missing if item.startswith("sales")),
            completeness_ratio=row_completeness,
            now=now,
        )
        cost_evidence = self._source_evidence(
            rows=cost_rows,
            kind="menu_costs",
            store_id=store_id,
            business_date=business_date,
            missing_fields=tuple(
                item for item in missing if item.startswith(("menu_cost", "recipe_or_menu_cost"))
            ),
            completeness_ratio=cost_completeness,
            now=now,
        )
        evidence = sales_evidence + cost_evidence
        stale_kinds = {
            item.source_ref.split(":", 1)[0] for item in evidence if item.freshness.is_stale
        }
        warnings.extend(f"stale_{kind}_input" for kind in sorted(stale_kinds))
        if missing:
            warnings.append("incomplete_inputs_totals_cover_included_lines_only")

        blocked = not sales_rows or not response_lines
        partial = bool(missing or warnings)
        calculation_status: Literal["complete", "partial", "blocked"] = (
            "blocked" if blocked else "partial" if partial else "complete"
        )
        totals_scope: Literal["all_priced_sales", "included_lines_only", "unavailable"] = (
            "unavailable"
            if blocked
            else "included_lines_only"
            if calculation_status == "partial"
            else "all_priced_sales"
        )
        modes = {item.source_mode for item in evidence}
        data = MarginReadModelDTO(
            store_id=store_id,
            business_date=business_date,
            included_costs=("direct_ingredient_cost",),
            excluded_costs=_EXCLUDED_COSTS,
            calculation_status=calculation_status,
            totals_scope=totals_scope,
            lines=tuple(response_lines),
            total_sales_krw=None if blocked else report.total_revenue_krw,
            total_direct_ingredient_cost_krw=None if blocked else report.total_cost_krw,
            total_direct_cost_margin_krw=(None if blocked else report.total_direct_cost_margin_krw),
            direct_cost_margin_rate=None if blocked else report.overall_margin_rate,
            input_quality_score=quality,
            input_completeness_ratio=completeness,
            missing_fields=_unique(missing),
            excluded_menu_ids=tuple(excluded_menu_ids),
            accuracy_warnings=_unique(warnings),
            peer_baseline=self._baseline_from(
                peer_rates, None if blocked else report.overall_margin_rate
            ),
            contribution=(
                None
                if blocked
                else self._contribution_block(
                    contribution_lines,
                    priced_menu_count=priced_count,
                    fixed_cost_row=fixed_cost_row,
                )
            ),
            forbidden_claims=(
                "operating_profit",
                "settlement_complete",
                "cash_reconciled",
            ),
        )
        return MarginFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="mon02",
            contributing_capability_refs=(),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=_combined_mode(modes),
            source_evidence=evidence,
            effect_capability=EffectCapability.READ_ONLY,
            available_actions=(),
            projection_as_of=now,
        )

    @staticmethod
    def _request_hash(store_id: str, business_date: date) -> str:
        return canonical_payload_hash(
            {"store_id": store_id, "business_date": business_date.isoformat()}
        )

    @staticmethod
    def _load_exceptions(cur: Any, snapshot_id: str) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT * FROM margin_exceptions WHERE snapshot_id=%s ORDER BY created_at,id",
            (snapshot_id,),
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _validate_replay(row: dict[str, Any], request_hash: str) -> None:
        if row["request_hash"] != request_hash:
            raise MarginObservationConflict("idempotency key was rebound")

    def _existing_observation(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        idempotency_key: str,
        request_hash: str,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM margin_snapshots WHERE tenant_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, idempotency_key),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                snapshot = dict(row)
                self._validate_replay(snapshot, request_hash)
                return snapshot, self._load_exceptions(cur, str(snapshot["id"]))

    @staticmethod
    def _findings(projection: MarginFeatureEnvelopeDTO) -> tuple[MarginExceptionFinding, ...]:
        data = projection.data
        domain_lines = tuple(
            compute_menu_margin(
                menu_id=line.menu_id,
                name=line.name,
                unit_cost_krw=line.direct_ingredient_cost_per_unit_krw,
                sell_price_krw=line.sell_price_krw,
                units_sold=line.units_sold,
            )
            for line in data.lines
        )
        line_evidence = {
            line.menu_id: (line.cost_input_ref, *line.sales_input_refs) for line in data.lines
        }
        source_refs = tuple(item.source_ref for item in projection.source_evidence)
        stale_refs = tuple(
            item.source_ref for item in projection.source_evidence if item.freshness.is_stale
        )
        return detect_margin_exceptions(
            lines=domain_lines,
            line_evidence=line_evidence,
            missing_recipe_menu_ids=data.excluded_menu_ids,
            source_evidence_refs=source_refs,
            stale_source_refs=stale_refs,
            input_completeness_ratio=data.input_completeness_ratio,
            calculation_blocked=data.calculation_status == "blocked",
            sales_missing="sales" in data.missing_fields,
        )

    def _append_observation(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
        idempotency_key: str,
        request_hash: str,
        projection: MarginFeatureEnvelopeDTO,
        findings: tuple[MarginExceptionFinding, ...],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
        snapshot_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:f05-margin-observation:{identity.tenant_id}:{idempotency_key}",
            )
        )
        data = projection.data
        recipe_watermarks = tuple(
            item.freshness.watermark
            for item in projection.source_evidence
            if item.source_ref.startswith("menu_costs:") and item.freshness.watermark is not None
        )
        sales_watermarks = tuple(
            item.freshness.watermark
            for item in projection.source_evidence
            if item.source_ref.startswith("sales:") and item.freshness.watermark is not None
        )
        recipe_watermark = _aggregate_watermark("recipe", recipe_watermarks, business_date)
        sales_watermark = _aggregate_watermark("sales", sales_watermarks, business_date)
        exclusions = tuple(
            dict.fromkeys(
                (*data.excluded_costs, *(f"menu:{item}" for item in data.excluded_menu_ids))
            )
        )
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        deduplicated = False
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_access(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO margin_snapshots("
                    "id,tenant_id,store_id,business_date,recipe_watermark,sales_watermark,"
                    "menu_lines,total_sales_krw,total_direct_cost_krw,"
                    "direct_cost_margin_krw,direct_cost_margin_rate,exclusions,confidence,"
                    "ruleset_version,data_source_mode,calculation_status,observed_at,"
                    "request_hash,idempotency_key,created_by,created_role) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "%s,%s,%s) ON CONFLICT (tenant_id,idempotency_key) DO NOTHING "
                    "RETURNING *",
                    (
                        snapshot_id,
                        identity.tenant_id,
                        store_id,
                        business_date,
                        recipe_watermark,
                        sales_watermark,
                        Jsonb([line.model_dump(mode="json") for line in data.lines]),
                        data.total_sales_krw,
                        data.total_direct_ingredient_cost_krw,
                        data.total_direct_cost_margin_krw,
                        data.direct_cost_margin_rate,
                        list(exclusions),
                        data.input_quality_score,
                        RULESET_VERSION,
                        projection.data_source_mode.value,
                        data.calculation_status,
                        projection.projection_as_of,
                        request_hash,
                        idempotency_key,
                        identity.actor_id,
                        identity.role,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    deduplicated = True
                    cur.execute(
                        "SELECT * FROM margin_snapshots WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    inserted = cur.fetchone()
                    if inserted is None:
                        raise MarginObservationConflict("idempotency replay row is missing")
                    snapshot = dict(inserted)
                    self._validate_replay(snapshot, request_hash)
                else:
                    snapshot = dict(inserted)
                    for finding in findings:
                        fingerprint = canonical_payload_hash(
                            {
                                "baseline": finding.baseline,
                                "evidence_refs": finding.evidence_refs,
                                "observed_value": finding.observed_value,
                                "ruleset_version": RULESET_VERSION,
                                "subject_ref": finding.subject_ref,
                                "type": finding.type.value,
                            }
                        )
                        exception_id = str(
                            uuid5(
                                NAMESPACE_URL,
                                f"store-os:f05-margin-exception:{snapshot_id}:{fingerprint}",
                            )
                        )
                        cur.execute(
                            "INSERT INTO margin_exceptions("
                            "id,tenant_id,store_id,snapshot_id,type,subject_ref,"
                            "observed_value,baseline,evidence_refs,state,severity,high_impact,"
                            "exception_fingerprint,created_by) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'open',%s,%s,%s,%s)",
                            (
                                exception_id,
                                identity.tenant_id,
                                store_id,
                                snapshot_id,
                                finding.type.value,
                                finding.subject_ref,
                                Jsonb(finding.observed_value),
                                Jsonb(finding.baseline),
                                list(finding.evidence_refs),
                                finding.severity,
                                finding.high_impact,
                                fingerprint,
                                identity.actor_id,
                            ),
                        )
                exceptions = self._load_exceptions(cur, str(snapshot["id"]))
        return snapshot, exceptions, deduplicated

    def _project_high_impact_cases(
        self,
        snapshot: dict[str, Any],
        exceptions: list[dict[str, Any]],
    ) -> tuple[str, ...]:
        case_ids: list[str] = []
        scope = GucTenantScope(str(snapshot["tenant_id"]))
        for exception in exceptions:
            if not exception["high_impact"]:
                continue
            evidence_refs = tuple(
                dict.fromkeys(
                    (
                        f"margin-snapshot:{snapshot['id']}",
                        *exception["evidence_refs"],
                    )
                )
            )
            case = self._case_projector.project(
                FeatureCaseProjection(
                    tenant_id=str(snapshot["tenant_id"]),
                    store_id=str(snapshot["store_id"]),
                    feature_id="F05",
                    primary_capability_id="mon02",
                    contributing_capability_refs=(f"mon02:margin-snapshot:{snapshot['id']}",),
                    source_type="margin_exception",
                    source_ref=f"margin-exception:{exception['id']}",
                    goal_ref="goal:f05-margin-input-correction",
                    title=_case_title(exception["type"]),
                    kind=ManagerCaseKind.EXCEPTION,
                    severity=(
                        CaseSeverity.URGENT
                        if exception["severity"] == "urgent"
                        else CaseSeverity.ATTENTION
                    ),
                    user_attention=(
                        UserAttention.IMMEDIATE
                        if exception["type"] == "negative_margin"
                        else UserAttention.DECISION
                    ),
                    owner_kind=_snapshot_ownership(snapshot).kind,
                    owner_ref=_snapshot_ownership(snapshot).ref,
                    observed_at=snapshot["observed_at"],
                    stale_after=snapshot["observed_at"] + self._stale_after,
                    source_watermark=exception["exception_fingerprint"],
                    confidence=float(snapshot["confidence"]),
                    confidence_basis="deterministic_mon02_inputs_and_ruleset",
                    data_source_mode=DataSourceMode(snapshot["data_source_mode"]),
                    effect_capability=EffectCapability.INTERNAL_WRITE,
                    canonical_refs=(
                        f"margin-snapshot:{snapshot['id']}",
                        f"margin-exception:{exception['id']}",
                    ),
                    evidence_refs=evidence_refs,
                    next_check_at=snapshot["observed_at"] + self._stale_after,
                    next_action_kind=NextActionKind.PROVIDE_FACTS,
                    next_action_label="마진 입력 근거 확인",
                ),
                scope,
                actor_type="product_user",
                actor_ref=snapshot["created_by"],
            )
            case_ids.append(case.case_id)
        return tuple(case_ids)

    @staticmethod
    def _observation_dto(
        snapshot: dict[str, Any],
        exceptions: list[dict[str, Any]],
        case_ids: tuple[str, ...],
        *,
        deduplicated: bool,
    ) -> MarginObservationDTO:
        return MarginObservationDTO(
            snapshot_id=str(snapshot["id"]),
            store_id=str(snapshot["store_id"]),
            business_date=snapshot["business_date"],
            recipe_watermark=snapshot["recipe_watermark"],
            sales_watermark=snapshot["sales_watermark"],
            total_sales_krw=snapshot["total_sales_krw"],
            total_direct_cost_krw=snapshot["total_direct_cost_krw"],
            direct_cost_margin_krw=snapshot["direct_cost_margin_krw"],
            direct_cost_margin_rate=(
                float(snapshot["direct_cost_margin_rate"])
                if snapshot["direct_cost_margin_rate"] is not None
                else None
            ),
            exclusions=tuple(snapshot["exclusions"]),
            confidence=float(snapshot["confidence"]),
            ruleset_version=snapshot["ruleset_version"],
            data_source_mode=DataSourceMode(snapshot["data_source_mode"]),
            calculation_status=snapshot["calculation_status"],
            observed_at=snapshot["observed_at"],
            exceptions=tuple(
                MarginExceptionDTO(
                    exception_id=str(item["id"]),
                    type=item["type"],
                    subject_ref=item["subject_ref"],
                    observed_value=item["observed_value"],
                    baseline=item["baseline"],
                    evidence_refs=tuple(item["evidence_refs"]),
                    state=item["state"],
                    severity=item["severity"],
                    high_impact=item["high_impact"],
                )
                for item in exceptions
            ),
            projected_case_ids=case_ids,
            deduplicated=deduplicated,
        )

    def margin_trend(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
        days: int,
    ) -> MarginTrendEnvelopeDTO:
        """최근 `days` 영업일의 마진·매출 (PLAN_54 C2 Phase 5).

        🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 기간 비교도 추이도 없는
           **단일 시점 마진표**였다.

        🔒 **하루치 계산은 오늘 화면과 같은 코드를 탄다.** 다른 규칙으로 계산되면
           어제와 오늘이 서로를 반박한다.
        """
        if not _TREND_MIN_DAYS <= days <= _TREND_MAX_DAYS:
            # ⚠️ 하루당 조회 두 번이다. 상한 없이 두면 한 번의 요청이 임의로 길어진다.
            raise InvalidValue("trend window is out of range")

        window = [business_date - timedelta(days=offset) for offset in reversed(range(days))]
        scope = GucTenantScope(identity.tenant_id)
        points: list[MarginTrendPointDTO] = []
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_access(cur, identity, store_id)
                for day in window:
                    points.append(self._trend_point(cur, identity, store_id=store_id, day=day))

        return MarginTrendEnvelopeDTO(
            data=MarginTrendDTO(
                store_id=store_id,
                points=tuple(points),
                comparison=self._trend_comparison(points),
            )
        )

    def _trend_point(
        self, cur: Any, identity: ProductIdentity, *, store_id: str, day: date
    ) -> MarginTrendPointDTO:
        cost_rows, sales_rows = self._read_inputs(cur, identity, store_id, day)
        units_by_menu, _, _, _, sales_missing = self._normalize_sales(sales_rows)
        costs_by_menu, cost_missing = self._normalize_costs(cost_rows)
        priced, _, priced_missing = self._priced_menus(units_by_menu, costs_by_menu)

        if not sales_rows or not priced:
            return MarginTrendPointDTO(
                business_date=day,
                calculation_status="blocked",
                total_sales_krw=None,
                total_direct_cost_margin_krw=None,
                direct_cost_margin_rate=None,
            )
        report = compute_margin_report(
            [line for _, _, _, line in priced],
            tenant_id=identity.tenant_id,
            generated_at=day.isoformat(),
            quality_score=1.0,
        )
        incomplete = bool(sales_missing or cost_missing or priced_missing)
        return MarginTrendPointDTO(
            business_date=day,
            calculation_status="partial" if incomplete else "complete",
            total_sales_krw=report.total_revenue_krw,
            total_direct_cost_margin_krw=report.total_direct_cost_margin_krw,
            direct_cost_margin_rate=report.overall_margin_rate,
        )

    @staticmethod
    def _trend_comparison(
        points: list[MarginTrendPointDTO],
    ) -> MarginTrendComparisonDTO | None:
        """마지막 날 vs **직전에 계산된 날**.

        🔒 바로 어제가 아니라 *계산된* 직전 날과 견준다 — 휴무일을 건너뛰지 않으면
           비교가 늘 `None` 이 되어 이 기능이 존재하지 않는 것과 같아진다.

        🔒 비교할 것이 없으면 `None` 이다. 0 을 그리면 "변화 없음" 이라는 거짓 주장이 된다.
        """
        computed = [
            point
            for point in points
            if point.total_sales_krw is not None and point.direct_cost_margin_rate is not None
        ]
        if len(computed) < 2:
            return None
        latest, previous = computed[-1], computed[-2]
        latest_rate = latest.direct_cost_margin_rate or 0.0
        previous_rate = previous.direct_cost_margin_rate or 0.0
        return MarginTrendComparisonDTO(
            previous_business_date=previous.business_date,
            sales_delta_krw=int(latest.total_sales_krw or 0) - int(previous.total_sales_krw or 0),
            margin_rate_delta_pp=round((latest_rate - previous_rate) * 100, 6),
        )

    def record_menu_cost(
        self, identity: ProductIdentity, body: MenuCostEntryBody
    ) -> MenuCostEntryDTO:
        """메뉴 원가 한 건을 **이력으로** 남긴다 (PLAN_54 C2 Phase 3).

        🔴 이 경로가 없어서 마진 화면의 빈 상태가 권하는 *"직접 입력"* 이 막다른 길이었다.
           production 코드에서 `menu_costs` 에 INSERT 하는 곳이 **0곳**이었다 —
           시드 스크립트만 썼다.
        """
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("menu cost entry requires a manager role")
        store_id = str(body.store_id)
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")

        effective_from = body.effective_from or self._seoul_today()
        row_id = str(uuid4())
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F05")
                cur.execute(
                    "INSERT INTO menu_costs("
                    "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
                    "basis_kind,source,source_ref,effective_from,created_at) "
                    # 🔒 `source` 는 **`user_input`** 이다. POS 로 적으면 자료 충실도가
                    #    부풀고, 그 숫자가 화면이 "얼마나 믿을 수 있나" 에 답하는 근거다.
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'menu_cost','user_input',%s,%s,%s)",
                    (
                        row_id,
                        identity.tenant_id,
                        store_id,
                        body.menu_id,
                        body.name,
                        body.unit_cost_krw,
                        body.sell_price_krw,
                        f"manual:{identity.actor_id}",
                        effective_from,
                        self._clock(),
                    ),
                )
                # PLAN68 K07: the manager inbox learns about this row from the same commit.
                insert_source_receipt(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    source=MENU_COSTS_SOURCE,
                    source_row_id=row_id,
                    business_date=effective_from,
                    actor_ref=identity.actor_id,
                    payload=menu_cost_receipt_payload(
                        menu_id=body.menu_id,
                        name=body.name,
                        unit_cost_krw=body.unit_cost_krw,
                        sell_price_krw=body.sell_price_krw,
                        effective_from=effective_from,
                    ),
                )
        return MenuCostEntryDTO(
            id=row_id,
            store_id=store_id,
            menu_id=body.menu_id,
            name=body.name,
            unit_cost_krw=body.unit_cost_krw,
            sell_price_krw=body.sell_price_krw,
            effective_from=effective_from,
        )

    def record_menu_variable_cost(
        self, identity: ProductIdentity, body: MenuVariableCostBody
    ) -> MenuVariableCostDTO:
        """메뉴별 변동비 한 건을 **이력으로** 남긴다 (PLAN_56 Phase 3).

        🔒 인가는 `record_menu_cost` 와 **같은 세 겹**이다 — 역할 · 신원의 매장 범위 ·
           `require_store_in_scope`(RLS 뒤의 멤버십). 새 표라고 해서 새 규칙을 쓰지 않는다.

        ⚠️ 값객체를 **먼저** 만든다. 음수 거부가 DB CHECK 에만 있으면 실패가 500 으로
           나가고, 점주는 자기가 뭘 잘못 넣었는지 알 수 없다.
        """
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("menu variable cost entry requires a manager role")
        store_id = str(body.store_id)
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")

        try:
            variable = VariableCost(
                packaging_krw=body.packaging_krw,
                supplies_krw=body.supplies_krw,
                other_krw=body.other_krw,
            )
        except ValueError as exc:
            raise InvalidValue(str(exc)) from exc

        effective_from = body.effective_from or self._seoul_today()
        row_id = str(uuid4())
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F05")
                cur.execute(
                    "INSERT INTO menu_variable_costs("
                    "id,tenant_id,store_id,menu_id,packaging_krw,supplies_krw,other_krw,"
                    "source,source_ref,effective_from,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,'user_input',%s,%s,%s)",
                    (
                        row_id,
                        identity.tenant_id,
                        store_id,
                        body.menu_id,
                        variable.packaging_krw,
                        variable.supplies_krw,
                        variable.other_krw,
                        f"manual:{identity.actor_id}",
                        effective_from,
                        self._clock(),
                    ),
                )
        return MenuVariableCostDTO(
            id=row_id,
            store_id=store_id,
            menu_id=body.menu_id,
            packaging_krw=variable.packaging_krw,
            supplies_krw=variable.supplies_krw,
            other_krw=variable.other_krw,
            total_krw=variable.total_krw,
            effective_from=effective_from,
        )

    def record_store_fixed_cost(
        self, identity: ProductIdentity, body: StoreFixedCostBody
    ) -> StoreFixedCostDTO:
        """매장 월 고정비를 **이력으로** 남긴다 (PLAN_56 Phase 3).

        🔴 이 값이 없으면 손익분기 구획이 통째로 안 나온다 — 0원으로 대신하지 않는다.
        """
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("fixed cost entry requires a manager role")
        store_id = str(body.store_id)
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")

        effective_from = body.effective_from or self._seoul_today()
        row_id = str(uuid4())
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F05")
                cur.execute(
                    "INSERT INTO store_fixed_costs("
                    "id,tenant_id,store_id,monthly_fixed_cost_krw,operating_days_per_month,"
                    "source_ref,effective_from,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        row_id,
                        identity.tenant_id,
                        store_id,
                        body.monthly_fixed_cost_krw,
                        body.operating_days_per_month,
                        f"manual:{identity.actor_id}",
                        effective_from,
                        self._clock(),
                    ),
                )
        return StoreFixedCostDTO(
            id=row_id,
            store_id=store_id,
            monthly_fixed_cost_krw=body.monthly_fixed_cost_krw,
            operating_days_per_month=body.operating_days_per_month,
            effective_from=effective_from,
        )

    def record_sales_entry(
        self, identity: ProductIdentity, body: SalesEntryBody
    ) -> tuple[SalesEntryDTO, bool]:
        """판매량 한 건. 🔒 **같은 키로 다시 보내면 새로 만들지 않는다.**

        두 번 눌러 매출이 두 배가 되면 그 화면의 숫자는 전부 못 믿는 값이 된다.
        같은 키에 **다른 사실**이 오면 그건 재시도가 아니라 사고이므로 409 다 —
        조용히 덮으면 앞의 입력이 흔적 없이 사라진다.
        """
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("sales entry requires a manager role")
        store_id = str(body.store_id)
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                require_store_feature(cur, identity, store_id, feature="F05")
                cur.execute(
                    "SELECT id::text AS id, store_id::text AS store_id, menu_id, units_sold, "
                    "business_date FROM sales WHERE tenant_id=%s AND idempotency_key=%s "
                    "FOR UPDATE",
                    (identity.tenant_id, body.idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    same = (
                        str(existing["store_id"]) == store_id
                        and str(existing["menu_id"]) == body.menu_id
                        and int(existing["units_sold"] or 0) == body.units_sold
                        and existing["business_date"] == body.business_date
                    )
                    if not same:
                        raise MarginObservationConflict(
                            "idempotency key was rebound to different sales facts"
                        )
                    return (
                        SalesEntryDTO(
                            id=str(existing["id"]),
                            store_id=store_id,
                            business_date=body.business_date,
                            menu_id=body.menu_id,
                            units_sold=body.units_sold,
                            deduplicated=True,
                        ),
                        True,
                    )

                row_id = str(uuid4())
                now = self._clock()
                cur.execute(
                    "INSERT INTO sales("
                    "id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,source,"
                    "business_date,ingested_at,idempotency_key) "
                    # 🔒 `amount` 는 넣지 않는다 — 마진은 **설정된 판매가 × 수량**으로
                    #    계산되고, 금액을 따로 적으면 두 숫자가 갈려 화면이 스스로
                    #    "판매 금액이 설정된 판매가와 다릅니다" 를 만들어 낸다.
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,'user_input',%s,%s,%s)",
                    (
                        row_id,
                        identity.tenant_id,
                        store_id,
                        now,
                        body.menu_id,
                        body.units_sold,
                        body.units_sold,
                        body.business_date,
                        now,
                        body.idempotency_key,
                    ),
                )
                # PLAN68 K07: only a new row publishes; the deduplicated retry above returned.
                insert_source_receipt(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    source=SALES_SOURCE,
                    source_row_id=row_id,
                    business_date=body.business_date,
                    actor_ref=identity.actor_id,
                    payload=sales_receipt_payload(
                        menu_id=body.menu_id,
                        units_sold=body.units_sold,
                        business_date=body.business_date,
                    ),
                )
        return (
            SalesEntryDTO(
                id=row_id,
                store_id=store_id,
                business_date=body.business_date,
                menu_id=body.menu_id,
                units_sold=body.units_sold,
            ),
            False,
        )

    def _seoul_today(self) -> date:
        """🔒 **서울 날짜다.** UTC 로 자르면 한국 자정~09시 사이 입력이 하루 전으로 박히고,
        그 화면은 다음 날 빈 화면이 된다 — 이 레포가 시드에서 이미 겪었다."""
        return self._clock().astimezone(KST).date()

    def observe_margin(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
        idempotency_key: str,
    ) -> MarginObservationDTO:
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("margin observations require a manager role")
        request_hash = self._request_hash(store_id, business_date)
        existing = self._existing_observation(
            identity,
            store_id=store_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            snapshot, exceptions = existing
            case_ids = self._project_high_impact_cases(snapshot, exceptions)
            return self._observation_dto(snapshot, exceptions, case_ids, deduplicated=True)

        projection = self.margins(
            identity,
            store_id=store_id,
            business_date=business_date,
        )
        snapshot, exceptions, deduplicated = self._append_observation(
            identity,
            store_id=store_id,
            business_date=business_date,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            projection=projection,
            findings=self._findings(projection),
        )
        case_ids = self._project_high_impact_cases(snapshot, exceptions)
        return self._observation_dto(snapshot, exceptions, case_ids, deduplicated=deduplicated)


def create_finance_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresFinanceService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "finance identity verification unavailable",
        )

    def configured() -> PostgresFinanceService:
        if service is None:
            raise HTTPException(status_code=503, detail="finance_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, MarginObservationConflict):
            raise HTTPException(status_code=409, detail="idempotency_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_margin_input") from exc
        raise exc

    @router.get("/v1/finance/margins", response_model=MarginFeatureEnvelopeDTO)
    def margins(
        request: Request,
        store_id: Annotated[UUID, Query()],
        business_date: Annotated[date, Query(alias="date")],
    ) -> MarginFeatureEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().margins(
                actor,
                store_id=str(store_id),
                business_date=business_date,
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/finance/margin-trend", response_model=MarginTrendEnvelopeDTO)
    def margin_trend(
        request: Request,
        store_id: Annotated[UUID, Query()],
        business_date: Annotated[date, Query(alias="date")],
        days: Annotated[int, Query()] = 7,
    ) -> MarginTrendEnvelopeDTO:
        """🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 추이도 기간 비교도 없었다."""
        try:
            return configured().margin_trend(
                identity(request),
                store_id=str(store_id),
                business_date=business_date,
                days=days,
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/finance/menu-costs", status_code=201, response_model=MenuCostEntryDTO)
    def menu_cost_entry(request: Request, body: MenuCostEntryBody) -> MenuCostEntryDTO:
        """🔴 **마진 화면의 빈 상태가 권하던 길**이 여기서 처음 열린다 (PLAN_54 C2 Phase 3).

        그 화면은 *"POS 연동 또는 직접 입력"* 이라 말하는데 직접 입력하는 경로가
        제품에 없었다 — production 코드에서 `menu_costs` 에 INSERT 하는 곳이 0곳이었다.
        """
        try:
            return configured().record_menu_cost(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/finance/menu-variable-costs",
        status_code=201,
        response_model=MenuVariableCostDTO,
    )
    def menu_variable_cost_entry(
        request: Request, body: MenuVariableCostBody
    ) -> MenuVariableCostDTO:
        """🔴 커피 한 잔에 같이 나가는 컵·뚜껑·홀더 (PLAN_56 Phase 3 · 피드백 P3).

        재료비만 뺀 마진은 실제보다 높다 — 그 숫자로 가격을 정하면 손해를 본다.
        """
        try:
            return configured().record_menu_variable_cost(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/finance/store-fixed-costs",
        status_code=201,
        response_model=StoreFixedCostDTO,
    )
    def store_fixed_cost_entry(request: Request, body: StoreFixedCostBody) -> StoreFixedCostDTO:
        """🔴 *"얼마를 팔아야 남나"* 에 답하려면 고정비가 있어야 한다 (PLAN_56 Phase 3)."""
        try:
            return configured().record_store_fixed_cost(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post("/v1/finance/sales-entries", response_model=SalesEntryDTO)
    def sales_entry(request: Request, body: SalesEntryBody, response: Response) -> SalesEntryDTO:
        """🔒 **재제출은 200, 새로 만들면 201.** 두 번 눌러 매출이 두 배가 되면 그 화면의
        숫자는 전부 못 믿는 값이 된다. 같은 키에 다른 사실이 오면 409 다."""
        try:
            entry, deduplicated = configured().record_sales_entry(identity(request), body)
        except Exception as exc:
            translate(exc)
        response.status_code = 200 if deduplicated else 201
        return entry

    @router.post(
        "/v1/finance/margin-observations",
        response_model=MarginObservationDTO,
    )
    def margin_observation(
        request: Request,
        body: MarginObservationBody,
    ) -> MarginObservationDTO:
        try:
            actor = identity(request)
            return configured().observe_margin(
                actor,
                store_id=str(body.store_id),
                business_date=body.business_date,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            translate(exc)

    return router
