"""F05 direct-ingredient-cost margin read API over the existing MON-02 formula."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Any, Literal, NoReturn
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.case_ownership import CaseOwnership, resolve_case_ownership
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
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.finance")
_SEOUL = timezone(timedelta(hours=9))
"""🔒 서울 영업일. 이 레포는 UTC 날짜를 심어 다음 날 마진이 빈 화면이 된 적이 있다."""

_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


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
    settlement_status: Literal["unavailable"] = "unavailable"
    forbidden_claims: tuple[str, ...]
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
    if value in {"pos", "live", "toss", "toss_place", "payhere", "okpos"}:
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
        return require_store_in_scope(cur, identity, store_id)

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
            "SELECT id::text, menu_id, units_sold, qty, amount, source, source_row_id, "
            "business_date, sold_at, ingested_at FROM sales WHERE tenant_id=%s "
            "AND store_id=%s AND COALESCE(business_date, "
            "timezone('Asia/Seoul', sold_at)::date)=%s ORDER BY ingested_at, id",
            (identity.tenant_id, store_id, business_date),
        )
        return costs, [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _normalize_sales(
        sales_rows: list[dict[str, Any]],
    ) -> tuple[dict[str, int], dict[str, Decimal], dict[str, list[str]], int, list[str]]:
        """판매 행 → 메뉴별 수량·금액·근거. 읽을 수 없는 행은 `missing` 으로 남긴다."""
        units_by_menu: dict[str, int] = {}
        amount_by_menu: dict[str, Decimal] = {}
        refs_by_menu: dict[str, list[str]] = {}
        invalid = 0
        missing: list[str] = []
        for row in sales_rows:
            _source_mode(row.get("source"))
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

        rates: list[float] = []
        for peer_id in peer_ids[:_PEER_BASELINE_MAX_STORES]:
            cost_rows, sales_rows = self._read_inputs(cur, identity, peer_id, business_date)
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
            if report.overall_margin_rate is not None:
                rates.append(report.overall_margin_rate)
        return rates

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
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("finance projection clock must be timezone-aware")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                member_store_ids = self._require_access(cur, identity, store_id)
                cost_rows, sales_rows = self._read_inputs(cur, identity, store_id, business_date)
                # ⚠️ 또래 조회는 **같은 트랜잭션·같은 스코프 안**에서 한다. 밖으로 빼면
                #    RLS GUC 가 풀린 연결에서 다른 매장을 읽게 된다.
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
        for menu_id, cost, units, line in priced_menus:
            unit_cost = int(cost["unit_cost_krw"])
            sell_price = int(cost["sell_price_krw"])
            domain_lines.append(line)
            configured_sales = sell_price * units
            observed_amount = amount_by_menu.get(menu_id, Decimal(0))
            if observed_amount and observed_amount != configured_sales:
                warnings.append(f"sales_amount_differs_from_configured_price:{menu_id}")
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
        return MenuCostEntryDTO(
            id=row_id,
            store_id=store_id,
            menu_id=body.menu_id,
            name=body.name,
            unit_cost_krw=body.unit_cost_krw,
            sell_price_krw=body.sell_price_krw,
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
        return self._clock().astimezone(_SEOUL).date()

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
