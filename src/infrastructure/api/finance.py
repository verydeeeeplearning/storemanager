"""F05 direct-ingredient-cost margin read API over the existing MON-02 formula."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal, NoReturn
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.errors import InvalidValue, PermissionDenied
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
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.finance")
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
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
    settlement_status: Literal["unavailable"] = "unavailable"
    forbidden_claims: tuple[str, ...]
    external_effect_count: Literal[0] = 0


class MarginFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: MarginReadModelDTO  # type: ignore[assignment]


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


_OWNER_KINDS = {
    "owner": CaseOwnerKind.OWNER,
    "hq_admin": CaseOwnerKind.HQ_ADMIN,
    "store_manager": CaseOwnerKind.STORE_MANAGER,
}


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
    def _require_access(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        if identity.role not in _READ_ROLES:
            raise PermissionDenied("finance margin reads are restricted to operations roles")
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        cur.execute(
            "SELECT store_id::text FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        memberships = cur.fetchall()
        if not memberships:
            raise PermissionDenied("active tenant membership is required")
        if identity.role != "hq_admin" and store_id not in {
            row["store_id"] for row in memberships if row["store_id"] is not None
        }:
            raise PermissionDenied("store is outside the active membership scope")
        cur.execute(
            "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, store_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("store is outside the tenant scope")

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
                self._require_access(cur, identity, store_id)
                cost_rows, sales_rows = self._read_inputs(cur, identity, store_id, business_date)

        missing: list[str] = []
        warnings: list[str] = []
        invalid_sales_rows = 0
        units_by_menu: dict[str, int] = {}
        amount_by_menu: dict[str, Decimal] = {}
        sales_refs_by_menu: dict[str, list[str]] = {}
        for row in sales_rows:
            _source_mode(row.get("source"))
            menu_id = str(row.get("menu_id") or "").strip()
            units = row.get("units_sold")
            units = row.get("qty") if units is None else units
            if not menu_id or units is None:
                invalid_sales_rows += 1
                missing.append(f"sales.row:{row['id']}.menu_id_or_units_sold")
                continue
            units_by_menu[menu_id] = units_by_menu.get(menu_id, 0) + int(units)
            amount = row.get("amount")
            if amount is not None:
                amount_by_menu[menu_id] = amount_by_menu.get(menu_id, Decimal(0)) + Decimal(
                    str(amount)
                )
            sales_refs_by_menu.setdefault(menu_id, []).append(f"sales:{row['id']}")
        if not sales_rows:
            missing.append("sales")

        costs_by_menu: dict[str, dict[str, Any]] = {}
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

        domain_lines = []
        response_lines: list[MarginLineDTO] = []
        excluded_menu_ids: list[str] = []
        for menu_id in sorted(units_by_menu):
            cost = costs_by_menu.get(menu_id)
            if cost is None:
                excluded_menu_ids.append(menu_id)
                missing.append(f"recipe_or_menu_cost:{menu_id}")
                continue
            unit_cost = int(cost["unit_cost_krw"])
            sell_price = int(cost["sell_price_krw"])
            units = units_by_menu[menu_id]
            line = compute_menu_margin(
                menu_id=menu_id,
                name=str(cost.get("name") or menu_id),
                unit_cost_krw=unit_cost,
                sell_price_krw=sell_price,
                units_sold=units,
            )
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
                    owner_kind=_OWNER_KINDS[snapshot["created_role"]],
                    owner_ref=snapshot["created_by"],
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
