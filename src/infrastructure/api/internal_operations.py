"""Internal Phase 2 operations persistence/API; all outputs are read models or proposals."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, NoReturn
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.application.use_cases.phase2_growth import (
    build_monitor_snapshot,
    run_demand_forecast,
)
from src.application.use_cases.phase2_operations import (
    build_franchise_roadmap,
    recommend_order,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_growth import (
    DemandForecast,
    DemandSample,
    MonitorSnapshot,
    StoreKpi,
)
from src.domain.entities.phase2_operations import (
    FranchiseRoadmap,
    InventoryPosition,
    LocationChecklistRule,
    OrderRecommendation,
    RoadmapStage,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.internal_operations")

ConnFactory = Callable[[], Connection]
IdentityResolver = Callable[[str], object]
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_ROADMAP_WRITE_ROLES = frozenset({"owner", "hq_admin"})
_INQUIRY_CREATE_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})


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

    @model_validator(mode="after")
    def _aware_measurement(self) -> StoreMetricsBody:
        if self.measured_at.tzinfo is None or self.measured_at.utcoffset() is None:
            raise ValueError("measuredAt must be timezone-aware")
        return self


class DemandSampleBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    slot: str = Field(min_length=1, max_length=100)
    units: int = Field(ge=0)
    quality_score: float = Field(alias="qualityScore", ge=0, le=1)


class DemandForecastBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    pos_samples: list[DemandSampleBody] = Field(default_factory=list, alias="posSamples")
    user_input_samples: list[DemandSampleBody] = Field(
        default_factory=list, alias="userInputSamples"
    )
    quality_threshold: float = Field(default=0.8, alias="qualityThreshold", ge=0, le=1)
    units_per_staff: int = Field(default=10, alias="unitsPerStaff", gt=0)
    order_days: int = Field(default=7, alias="orderDays", gt=0)
    season_multiplier: float = Field(default=1.0, alias="seasonMultiplier", gt=0)
    horizon: str = Field(default="7d", min_length=1, max_length=100)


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
    checklist_rules: list[ChecklistRuleBody] = Field(
        default_factory=list, alias="checklistRules"
    )


class InquiryBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    subject: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=4000)


@dataclass(frozen=True)
class _StoreAccess:
    store_ids: tuple[str, ...]
    tenant_wide: bool


class PostgresInternalOperationsService:
    """Membership-locked PostgreSQL vertical slice for internal Phase 2 operations."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _require_role(identity: ProductIdentity, roles: frozenset[str]) -> None:
        if identity.role not in roles:
            raise PermissionDenied(f"role={identity.role!r} is not permitted")

    @staticmethod
    def _store_access(
        cur: Any, identity: ProductIdentity, requested_store_id: str | None = None
    ) -> _StoreAccess:
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        rows = cur.fetchall()
        if not rows:
            raise PermissionDenied("active tenant membership is required")
        tenant_wide = identity.role == "hq_admin"
        allowed = tuple(
            sorted(
                {
                    str(row["store_id"])
                    for row in rows
                    if row["store_id"] is not None
                }
            )
        )
        if not tenant_wide and not allowed:
            raise PermissionDenied("active store membership is required")
        if requested_store_id is not None:
            if not tenant_wide and requested_store_id not in allowed:
                raise PermissionDenied("store is outside the active membership scope")
            cur.execute(
                "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                (identity.tenant_id, requested_store_id),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("store is outside the tenant scope")
            return _StoreAccess((requested_store_id,), tenant_wide)
        if tenant_wide:
            cur.execute(
                "SELECT id::text AS id FROM stores WHERE tenant_id=%s ORDER BY id",
                (identity.tenant_id,),
            )
            allowed = tuple(row["id"] for row in cur.fetchall())
        return _StoreAccess(allowed, tenant_wide)

    def save_store_metrics(
        self,
        identity: ProductIdentity,
        *,
        kpi: StoreKpi,
        measured_at: datetime,
        source_ref: str,
    ) -> None:
        self._require_role(identity, _WRITE_ROLES)
        if kpi.tenant_id != identity.tenant_id:
            raise CrossTenantAccess("metric tenant mismatch")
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
                            "id, tenant_id, store_id, metric, value, measured_at, source_ref) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (
                                str(uuid4()),
                                identity.tenant_id,
                                kpi.store_id,
                                metric,
                                value,
                                measured_at,
                                source_ref,
                            ),
                        )
        except UniqueViolation as exc:
            raise InternalOperationsConflict("metric measurement already exists") from exc

    def monitor_snapshot(
        self, identity: ProductIdentity, *, store_id: str | None
    ) -> MonitorSnapshot:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                access = self._store_access(cur, identity, store_id)
                if not access.store_ids:
                    return build_monitor_snapshot(identity.tenant_id, ())
                cur.execute(
                    "SELECT DISTINCT ON (store_id, metric) store_id::text, metric, value "
                    "FROM store_metrics WHERE tenant_id=%s AND store_id=ANY(%s::uuid[]) "
                    "ORDER BY store_id, metric, measured_at DESC, id DESC",
                    (identity.tenant_id, list(access.store_ids)),
                )
                rows = cur.fetchall()
        grouped: dict[str, dict[str, float]] = {}
        for row in rows:
            grouped.setdefault(row["store_id"], {})[row["metric"]] = float(row["value"])
        required = {"fulfillment_rate", "sales_krw", "claims"}
        kpis = tuple(
            StoreKpi(
                identity.tenant_id,
                scoped_store_id,
                values["fulfillment_rate"],
                int(values["sales_krw"]),
                int(values["claims"]),
            )
            for scoped_store_id, values in grouped.items()
            if required <= values.keys()
        )
        return build_monitor_snapshot(identity.tenant_id, kpis)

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
    ) -> DemandForecast:
        self._require_role(identity, _WRITE_ROLES)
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
                payload = _forecast_item(forecast)
                cur.execute(
                    "INSERT INTO forecasts("
                    "id, tenant_id, store_id, type, horizon, value, quality_score, "
                    "data_source, payload) VALUES (%s,%s,%s,'demand',%s,%s,%s,%s,%s)",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        horizon,
                        forecast.expected_units,
                        forecast.confidence,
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
                    "SELECT * FROM forecasts WHERE tenant_id=%s AND store_id=%s "
                    "AND type='demand' ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [dict(row) for row in cur.fetchall()]

    def create_order_recommendation(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        name: str,
        inventory: InventoryPosition,
        as_of: date,
        idempotency_key: str,
    ) -> OrderRecommendation:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    recommendation = recommend_order(
                        tenant_id=identity.tenant_id, inventory=inventory, as_of=as_of
                    )
                    proposal = _recommendation_item(recommendation)
                    proposal.update(
                        {
                            "daily_usage_units": inventory.daily_usage_units,
                            "lead_time_days": inventory.lead_time_days,
                            "target_cover_days": inventory.target_cover_days,
                            "proposal_only": True,
                            "external_effect": False,
                            "execution_performed": False,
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
                    cur.execute(
                        "INSERT INTO orders("
                        "id, tenant_id, store_id, item, qty, recommended_at, status, "
                        "amount_krw, idempotency_key, proposal) "
                        "VALUES (%s,%s,%s,%s,%s,%s,'recommended',%s,%s,%s)",
                        (
                            str(uuid4()),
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
                    return recommendation
        except UniqueViolation as exc:
            raise InternalOperationsConflict(
                "order recommendation idempotency key already exists"
            ) from exc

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
                    "SELECT * FROM orders WHERE tenant_id=%s AND store_id=%s "
                    "AND status='recommended' ORDER BY recommended_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [dict(row) for row in cur.fetchall()]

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
    ) -> dict[str, Any]:
        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        if not subject.strip() or not message.strip():
            raise InvalidValue("inquiry subject and message are required")
        to_role = _inquiry_target(identity.role)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO inquiry_threads("
                    "id, tenant_id, store_id, actor_id, from_role, to_role, subject, messages) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        identity.role,
                        to_role,
                        subject.strip(),
                        Jsonb(
                            [
                                {
                                    "from_actor_id": identity.actor_id,
                                    "from_role": identity.role,
                                    "body": message.strip(),
                                }
                            ]
                        ),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return dict(row)

    def list_inquiries(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _INQUIRY_CREATE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                if identity.role in {"owner", "store_manager"}:
                    recipient_clause = "OR to_role='store_manager'"
                elif identity.role == "hq_admin":
                    recipient_clause = "OR to_role='hq_admin'"
                else:
                    recipient_clause = ""
                cur.execute(
                    "SELECT * FROM inquiry_threads WHERE tenant_id=%s AND store_id=%s "
                    f"AND (actor_id=%s {recipient_clause}) "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id, identity.actor_id),
                )
                return [dict(row) for row in cur.fetchall()]


def _inquiry_target(role: str) -> str:
    targets = {
        "staff": "store_manager",
        "store_manager": "hq_admin",
        "owner": "hq_admin",
        "hq_admin": "platform",
    }
    try:
        return targets[role]
    except KeyError as exc:
        raise PermissionDenied(f"role={role!r} cannot create inquiries") from exc


def _snapshot_item(snapshot: MonitorSnapshot) -> dict[str, Any]:
    return {
        "tenant_id": snapshot.tenant_id,
        "total_sales_krw": snapshot.total_sales_krw,
        "autonomy_level": "L0",
        "cells": [
            {
                "store_id": cell.store_id,
                "health_score": cell.health_score,
                "fulfillment_rate": cell.fulfillment_rate,
                "sales_krw": cell.sales_krw,
                "claims": cell.claims,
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
        "confidence": forecast.confidence,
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
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token:
            raise HTTPException(status_code=401, detail="unauthorized")
        try:
            identity = identity_resolver(token)
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="unauthorized") from exc
        except Exception as exc:
            _log.exception("internal operations identity verification unavailable")
            raise HTTPException(
                status_code=503, detail="identity_verification_unavailable"
            ) from exc
        if not isinstance(identity, ProductIdentity):
            raise HTTPException(status_code=401, detail="unauthorized")
        return identity

    def _configured() -> PostgresInternalOperationsService:
        if service is None:
            raise HTTPException(status_code=503, detail="internal_operations_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied | CrossTenantAccess):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InternalOperationsConflict):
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
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "external_effect": False}

    @router.get("/v1/ops/monitor")
    def monitor(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
    ) -> dict[str, Any]:
        try:
            snapshot = _configured().monitor_snapshot(
                _identity(request), store_id=str(store_id) if store_id else None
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
                    )
                    for sample in body.user_input_samples
                ),
                quality_threshold=body.quality_threshold,
                units_per_staff=body.units_per_staff,
                order_days=body.order_days,
                season_multiplier=body.season_multiplier,
                horizon=body.horizon,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": _forecast_item(result)}

    @router.get("/v1/ops/demand-forecasts")
    def list_forecasts(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_demand_forecasts(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/v1/ops/order-recommendations", status_code=201)
    def order_recommendation(
        body: OrderRecommendationBody, request: Request
    ) -> dict[str, Any]:
        try:
            identity = _identity(request)
            recommendation = _configured().create_order_recommendation(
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

    @router.post("/v1/ops/franchise-roadmaps", status_code=201)
    def roadmap(body: FranchiseRoadmapBody, request: Request) -> dict[str, Any]:
        try:
            result = _configured().create_franchise_roadmap(
                _identity(request),
                store_id=str(body.store_id),
                source_brief_ref=body.source_brief_ref,
                metrics=body.metrics,
                stages=tuple(
                    RoadmapStage(stage.name, tuple(stage.exit_criteria))
                    for stage in body.stages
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
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/v1/inquiries")
    def list_inquiries(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_inquiries(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
