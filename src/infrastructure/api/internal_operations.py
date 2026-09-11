"""Internal Phase 2 operations persistence/API; all outputs are read models or proposals."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal, NoReturn
from uuid import UUID, uuid4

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
    recommend_order_with_policy,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.phase2_growth import (
    DemandForecast,
    DemandSample,
    MonitorSnapshot,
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
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.internal_operations")

ConnFactory = Callable[[], Connection]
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
    quantity: int = Field(ge=0)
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

    @model_validator(mode="after")
    def _validate_snapshot(self) -> InventorySnapshotBody:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observedAt must be timezone-aware")
        skus = [line.sku for line in self.lines]
        if len(skus) != len(set(skus)):
            raise ValueError("snapshot sku must be unique")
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


class OrderProposalExportBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    proposal_version: int = Field(alias="proposalVersion", gt=0)
    format: Literal["csv", "text"]
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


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
    quantity: int = Field(gt=0)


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


class InquiryTransitionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


@dataclass(frozen=True)
class _StoreAccess:
    store_ids: tuple[str, ...]
    tenant_wide: bool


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
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        skus = [line.item_id for line in lines]
        if len(skus) != len(set(skus)):
            raise InvalidValue("inventory snapshot sku must be unique")
        if source_mode not in {"USER_INPUT", "CSV"}:
            raise InvalidValue("inventory source mode must be USER_INPUT or CSV")
        if any(line.tenant_id != identity.tenant_id for line in lines):
            raise CrossTenantAccess("inventory snapshot tenant mismatch")
        payload = [
            {
                "sku": line.item_id,
                "quantity": line.quantity,
                "unit": line.unit,
                "daily_usage_units": line.daily_usage_units,
                "unit_cost_krw": line.unit_cost_krw,
                "confidence": line.confidence,
            }
            for line in lines
        ]
        snapshot_id = str(uuid4())
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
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
        except UniqueViolation as exc:
            raise InternalOperationsConflict("inventory snapshot already exists") from exc
        return {
            "snapshot_id": snapshot_id,
            "observed_at": observed_at,
            "source_mode": source_mode,
            "source_watermark": source_watermark,
            "line_count": len(lines),
        }

    def inventory_status(self, identity: ProductIdentity, *, store_id: str) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM inventory_snapshots WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY observed_at DESC,created_at DESC,id DESC LIMIT 1",
                    (identity.tenant_id, store_id),
                )
                snapshot = cur.fetchone()
                if snapshot is None:
                    return {
                        "store_id": store_id,
                        "snapshot": None,
                        "items": [],
                        "delivery_evidence_level": "LOCAL_INTEGRATED",
                        "data_source_mode": None,
                        "effect_capability": "PROPOSAL_ONLY",
                    }
                raw_lines = snapshot["lines"]
                policies = {
                    raw["sku"]: self._policy_from_row(dict(raw))
                    for raw in cur.execute(
                        "SELECT DISTINCT ON (sku) * FROM inventory_policies "
                        "WHERE tenant_id=%s AND store_id=%s ORDER BY sku,version DESC",
                        (identity.tenant_id, store_id),
                    ).fetchall()
                }

        observed_at = snapshot["observed_at"]
        items: list[dict[str, Any]] = []
        for raw in raw_lines:
            line = InventorySnapshotLine(
                tenant_id=identity.tenant_id,
                item_id=raw["sku"],
                quantity=raw["quantity"],
                unit=raw["unit"],
                daily_usage_units=raw["daily_usage_units"],
                unit_cost_krw=raw["unit_cost_krw"],
                confidence=raw["confidence"],
            )
            policy = policies.get(line.item_id)
            if policy is None:
                items.append(
                    {
                        "sku": line.item_id,
                        "unit": line.unit,
                        "quantity": line.quantity,
                        "status": "blocked",
                        "warnings": ["policy_missing", "unit_conversion_unavailable"],
                    }
                )
                continue
            try:
                projection = recommend_order_with_policy(
                    tenant_id=identity.tenant_id,
                    inventory=line,
                    policy=policy,
                    as_of=observed_at.astimezone(KST).date(),
                )
            except InvalidValue:
                items.append(
                    {
                        "sku": line.item_id,
                        "unit": line.unit,
                        "quantity": line.quantity,
                        "status": "blocked",
                        "warnings": ["unit_conversion_unavailable"],
                    }
                )
                continue
            stale = self._now() > observed_at + timedelta(hours=policy.freshness_max_hours)
            items.append(
                {
                    "sku": projection.item_id,
                    "unit": projection.unit,
                    "quantity": line.quantity,
                    "depletion_on": (
                        projection.depletion_on.isoformat() if projection.depletion_on else None
                    ),
                    "reorder_on": (
                        projection.reorder_on.isoformat() if projection.reorder_on else None
                    ),
                    "recommended_quantity": projection.recommended_quantity,
                    "expected_cost_krw": projection.expected_cost_krw,
                    "formula_inputs": projection.formula_inputs,
                    "rounding_reason": projection.rounding_reason,
                    "policy_version": projection.policy_version,
                    "supplier_id": projection.supplier_id,
                    "status": "blocked" if stale else "proposal_ready",
                    "warnings": ["inventory_stale"] if stale else [],
                }
            )
        return {
            "store_id": store_id,
            "snapshot": {
                "id": str(snapshot["id"]),
                "observed_at": observed_at,
                "source_mode": snapshot["source_mode"],
                "source_watermark": snapshot["source_watermark"],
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
    ) -> tuple[str, OrderRecommendation, dict[str, Any]]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    policy = self._latest_policy(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=store_id,
                        sku=inventory.item_id,
                    )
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
                        formula_inputs: dict[str, int] = {}
                        rounding_reason = "legacy_unpacked_recommendation"
                    else:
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
                        warnings = []
                        formula_inputs = projection.formula_inputs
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
        except UniqueViolation as exc:
            raise InternalOperationsConflict(
                "order recommendation idempotency key already exists"
            ) from exc
        self._case_projector.project(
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

    def _proposal_store(self, cur: Any, identity: ProductIdentity, proposal_id: str) -> str:
        cur.execute(
            "SELECT store_id::text FROM orders WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, proposal_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("order proposal is outside tenant scope")
        store_id = row["store_id"]
        self._store_access(cur, identity, store_id)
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
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order proposal version already exists") from exc
        occurred_at = self._now()
        self._case_projector.transition(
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
        return result

    def export_order_proposal(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        proposal_version: int,
        format: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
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
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order proposal export already exists") from exc
        export_ref = f"state:order_proposal_exports:{result['export_id']}"
        occurred_at = self._now()
        self._case_projector.transition(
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
            occurred_at=occurred_at,
            evidence_refs=(export_ref,),
        )
        return result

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
                    allowed_units = {line["sku"]: line["unit"] for line in version["item_lines"]}
                    if any(allowed_units.get(line["sku"]) != line["unit"] for line in edited_lines):
                        raise InvalidValue(
                            "manual order line unit must match the immutable proposal version"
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
                    result = {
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
        except UniqueViolation as exc:
            raise InternalOperationsConflict("manual order attestation already exists") from exc
        attestation_state_ref = f"state:manual_order_attestations:{result['attestation_id']}"
        self._case_projector.transition(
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
            # 증거 ref에는 의미(수기확인서)를 실어야 도메인이 MANUAL_ATTESTED로 읽는다 —
            # 출처만 실으면 케이스가 "실행 안 됨"으로 표시된다(진단 #21).
            evidence_refs=(manual_attestation_ref(attestation_state_ref),),
        )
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
                    allowed_units = {line["sku"]: line["unit"] for line in version["item_lines"]}
                    if any(
                        allowed_units.get(line["sku"]) != line["unit"] for line in received_lines
                    ):
                        raise InvalidValue(
                            "arrival line unit must match the immutable proposal version"
                        )
                    event_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO order_arrival_events("
                        "id,tenant_id,store_id,proposal_id,proposal_version,event_type,"
                        "arrived_at,received_lines,evidence_ref,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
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
                            idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    result = {
                        "event_id": event_id,
                        "proposal_version": proposal_version,
                        "event_type": event_type,
                        "arrived_at": arrived_at,
                        "source_mode": "MANUAL_ATTESTATION",
                        "provider_receipt": False,
                        "effect_capability": "PROPOSAL_ONLY",
                    }
        except UniqueViolation as exc:
            raise InternalOperationsConflict("order arrival event already exists") from exc
        event_ref = f"state:order_arrival_events:{result['event_id']}"
        projection = _order_proposal_case_projection(
            identity,
            store_id=store_id,
            proposal_id=proposal_id,
            version=version,
            observed_at=version["created_at"],
            transition_ref=event_ref,
        )
        if event_type == "received":
            self._case_projector.transition(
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
            self._case_projector.transition(
                projection,
                scope,
                target=CaseLifecycle.NEEDS_TAKEOVER,
                actor_type="product_user",
                actor_ref=identity.actor_id,
                occurred_at=arrived_at,
                evidence_refs=(event_ref, evidence_ref),
                reopen_signal="order_arrival_exception",
            )
        return result

    def get_order_proposal(self, identity: ProductIdentity, *, proposal_id: str) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._proposal_store(cur, identity, proposal_id)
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
    ) -> dict[str, Any]:
        cur.execute(
            "UPDATE inquiry_threads SET status=%s, version=version+1, updated_at=%s, "
            "assigned_actor_id=COALESCE(%s, assigned_actor_id), "
            "assigned_role=COALESCE(%s, assigned_role), "
            "assigned_at=COALESCE(%s, assigned_at), "
            "answered_at=COALESCE(%s, answered_at), "
            "customer_confirmed_at=COALESCE(%s, customer_confirmed_at), "
            "closed_at=COALESCE(%s, closed_at) "
            "WHERE tenant_id=%s AND store_id=%s AND id=%s AND version=%s RETURNING *",
            (
                status.value,
                now,
                assigned_actor_id,
                assigned_role,
                assigned_at,
                answered_at,
                customer_confirmed_at,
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


def _inquiry_target(role: str) -> str:
    """Compatibility alias for callers that used the pre-SUP target helper."""

    return inquiry_target_for(role)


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
        if isinstance(exc, PermissionDenied | CrossTenantAccess):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InternalOperationsConflict | IllegalTransition):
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
            items = _configured().list_demand_forecasts(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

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
            )
        except Exception as exc:
            _translate(exc)
        return {
            "status": "created",
            "item": item,
            "effect_capability": "PROPOSAL_ONLY",
        }

    @router.get("/v1/inventory/status")
    def inventory_status(request: Request, store_id: Annotated[UUID, Query()]) -> dict[str, Any]:
        try:
            item = _configured().inventory_status(_identity(request), store_id=str(store_id))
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
