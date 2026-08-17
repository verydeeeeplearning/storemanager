"""PLAN_08 internal control-plane API over tenant-scoped PostgreSQL tables."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Literal, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import is_tenant_wide
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.control_plane")
ConnFactory = Callable[[], Connection]
_TENANT_ADMIN_ROLES = frozenset({"owner", "hq_admin"})


class ControlPlaneNotFound(Exception):
    """A tenant-scoped control-plane record does not exist."""


class TenantPolicyBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    monthly_model_budget_krw: int = Field(alias="monthlyModelBudgetKrw", ge=0)
    max_runs_per_day: int = Field(alias="maxRunsPerDay", ge=0)
    hitl_approval_timeout_ms: int = Field(
        default=DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
        alias="hitlApprovalTimeoutMs",
        ge=MIN_HITL_APPROVAL_TIMEOUT_MS,
        le=MAX_HITL_APPROVAL_TIMEOUT_MS,
    )
    allowed_models: list[str] = Field(alias="allowedModels", min_length=1, max_length=100)
    allowed_tools: list[str] = Field(alias="allowedTools", max_length=100)
    connector_secret_refs: dict[str, str] = Field(alias="connectorSecretRefs", max_length=100)

    @field_validator("allowed_models", "allowed_tools")
    @classmethod
    def _unique_nonempty_names(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value]
        if any(not item for item in normalized) or len(set(normalized)) != len(normalized):
            raise ValueError("policy names must be nonempty and unique")
        return normalized

    @field_validator("connector_secret_refs")
    @classmethod
    def _credential_refs_only(cls, value: dict[str, str]) -> dict[str, str]:
        normalized = {key.strip(): ref.strip() for key, ref in value.items()}
        if any(not key or not ref.startswith("cred://") for key, ref in normalized.items()):
            raise ValueError("connectorSecretRefs must contain only cred:// references")
        return normalized


class ConsentBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    subject_id: str = Field(alias="subjectId", min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=200)
    channel: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=100)
    status: Literal["granted", "objected"]


def _policy_item(row: dict[str, Any] | None, tenant_id: str) -> dict[str, Any]:
    source = row or {}
    return {
        "tenant_id": tenant_id,
        "monthly_model_budget_krw": int(source.get("monthly_model_budget_krw", 0)),
        "max_runs_per_day": int(source.get("max_runs_per_day", 0)),
        "hitl_approval_timeout_ms": int(
            source.get("hitl_approval_timeout_ms", DEFAULT_HITL_APPROVAL_TIMEOUT_MS)
        ),
        "allowed_models": list(source.get("allowed_models") or []),
        "allowed_tools": list(source.get("allowed_tools") or []),
        "connector_secret_refs": dict(source.get("connector_secret_refs") or {}),
        "updated_at": source.get("updated_at"),
    }


def _consent_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "subject_id": row["subject_id"],
        "purpose": row["purpose"],
        "channel": row["channel"],
        "version": row["version"],
        "status": row["status"],
        "recorded_at": row["recorded_at"],
    }


def _quota_status_item(
    *,
    usage_date: object,
    max_runs_per_day: int,
    runs_started_today: int,
    monthly_model_budget_krw: int,
) -> dict[str, Any]:
    """Expose only ledger-backed daily quota facts; no cost ledger is fabricated."""
    return {
        "usage_date": usage_date,
        "max_runs_per_day": max_runs_per_day,
        "runs_started_today": runs_started_today,
        "remaining_runs_today": (
            None if max_runs_per_day == 0 else max(max_runs_per_day - runs_started_today, 0)
        ),
        "daily_run_cap_enforced": max_runs_per_day > 0,
        "monthly_model_budget_krw": monthly_model_budget_krw,
        "monthly_model_budget_observation": {
            "status": "unavailable",
            "used_krw": None,
            "remaining_krw": None,
        },
    }


class PostgresControlPlaneService:
    """Use app-role + transaction-local tenant scope for every control-plane call."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _active_memberships(cur: Any, identity: ProductIdentity) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT id, brand_id, store_id, role, status, created_at "
            "FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        rows = [dict(row) for row in cur.fetchall()]
        if not rows:
            raise PermissionDenied("active tenant membership is required")
        return rows

    @staticmethod
    def _require_tenant_admin(identity: ProductIdentity) -> None:
        if identity.role not in _TENANT_ADMIN_ROLES:
            raise PermissionDenied("tenant admin role is required")

    def get_policy(self, identity: ProductIdentity) -> dict[str, Any]:
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "SELECT * FROM tenant_policies WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                row = cur.fetchone()
                return _policy_item(dict(row) if row else None, identity.tenant_id)

    def update_policy(
        self,
        identity: ProductIdentity,
        *,
        monthly_model_budget_krw: int,
        max_runs_per_day: int,
        hitl_approval_timeout_ms: int,
        allowed_models: list[str],
        allowed_tools: list[str],
        connector_secret_refs: dict[str, str],
    ) -> dict[str, Any]:
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "INSERT INTO tenant_policies(tenant_id, monthly_model_budget_krw, "
                    "max_runs_per_day, hitl_approval_timeout_ms, allowed_models, allowed_tools, "
                    "connector_secret_refs) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id) DO UPDATE SET "
                    "monthly_model_budget_krw=EXCLUDED.monthly_model_budget_krw, "
                    "max_runs_per_day=EXCLUDED.max_runs_per_day, "
                    "hitl_approval_timeout_ms=EXCLUDED.hitl_approval_timeout_ms, "
                    "allowed_models=EXCLUDED.allowed_models, allowed_tools=EXCLUDED.allowed_tools, "
                    "connector_secret_refs=EXCLUDED.connector_secret_refs, updated_at=now() "
                    "RETURNING *",
                    (
                        identity.tenant_id,
                        monthly_model_budget_krw,
                        max_runs_per_day,
                        hitl_approval_timeout_ms,
                        Jsonb(allowed_models),
                        Jsonb(allowed_tools),
                        Jsonb(connector_secret_refs),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _policy_item(dict(row), identity.tenant_id)

    def quota_status(self, identity: ProductIdentity) -> dict[str, Any]:
        """Return durable daily run usage; monthly cost needs an authoritative ledger."""
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute("SELECT timezone('Asia/Seoul', now())::date AS usage_date")
                date_row = cur.fetchone()
                assert date_row is not None
                usage_date = date_row["usage_date"]
                cur.execute(
                    "SELECT monthly_model_budget_krw, max_runs_per_day FROM tenant_policies "
                    "WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                policy = cur.fetchone()
                cur.execute(
                    "SELECT runs_started FROM tenant_daily_run_usage "
                    "WHERE tenant_id=%s AND usage_date=%s",
                    (identity.tenant_id, usage_date),
                )
                usage = cur.fetchone()
                return _quota_status_item(
                    usage_date=usage_date,
                    max_runs_per_day=int(policy["max_runs_per_day"]) if policy else 0,
                    runs_started_today=int(usage["runs_started"]) if usage else 0,
                    monthly_model_budget_krw=(
                        int(policy["monthly_model_budget_krw"]) if policy else 0
                    ),
                )

    def list_consents(
        self, identity: ProductIdentity, *, subject_id: str | None
    ) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                if identity.role not in _TENANT_ADMIN_ROLES:
                    if subject_id not in {None, identity.actor_id}:
                        raise PermissionDenied("consent records are self-scoped")
                    subject_id = identity.actor_id
                if subject_id is None:
                    cur.execute(
                        "SELECT * FROM consent_records WHERE tenant_id=%s ORDER BY recorded_at, id",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM consent_records WHERE tenant_id=%s AND subject_id=%s "
                        "ORDER BY recorded_at, id",
                        (identity.tenant_id, subject_id),
                    )
                return [_consent_item(dict(row)) for row in cur.fetchall()]

    def record_consent(
        self,
        identity: ProductIdentity,
        *,
        subject_id: str,
        purpose: str,
        channel: str,
        version: str,
        status: Literal["granted", "objected"],
    ) -> dict[str, Any]:
        if subject_id != identity.actor_id:
            raise PermissionDenied("consent may only be recorded by its subject")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "INSERT INTO consent_records("
                    "id, tenant_id, subject_id, purpose, channel, status, version) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, subject_id, purpose, channel, version) DO UPDATE SET "
                    "status=EXCLUDED.status, recorded_at=now() RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        subject_id,
                        purpose,
                        channel,
                        status,
                        version,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _consent_item(dict(row))

    def revoke_consent(self, identity: ProductIdentity, consent_id: str) -> dict[str, Any]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "SELECT * FROM consent_records WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, consent_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise ControlPlaneNotFound("consent record does not exist")
                if row["subject_id"] != identity.actor_id:
                    raise PermissionDenied("consent may only be revoked by its subject")
                cur.execute(
                    "UPDATE consent_records SET status='revoked', recorded_at=now() "
                    "WHERE tenant_id=%s AND id=%s RETURNING *",
                    (identity.tenant_id, consent_id),
                )
                updated = cur.fetchone()
                assert updated is not None
                return _consent_item(dict(updated))

    def list_stores(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                if is_tenant_wide(identity):
                    cur.execute(
                        "SELECT id, name, biz_type, region FROM stores "
                        "WHERE tenant_id=%s ORDER BY id",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT DISTINCT stores.id, stores.name, stores.biz_type, stores.region "
                        "FROM stores JOIN tenant_memberships membership "
                        "ON membership.tenant_id=stores.tenant_id "
                        "AND membership.store_id=stores.id "
                        "WHERE membership.tenant_id=%s AND membership.user_id=%s "
                        "AND membership.role=%s AND membership.status='active' ORDER BY stores.id",
                        (identity.tenant_id, identity.actor_id, identity.role),
                    )
                return [
                    {
                        "id": str(row["id"]),
                        "name": row["name"],
                        "biz_type": row["biz_type"],
                        "region": row["region"],
                    }
                    for row in cur.fetchall()
                ]

    def list_memberships(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                rows = self._active_memberships(cur, identity)
                return [
                    {
                        "id": str(row["id"]),
                        "brand_id": row["brand_id"],
                        "store_id": str(row["store_id"]) if row["store_id"] else None,
                        "role": row["role"],
                        "status": row["status"],
                        "created_at": row["created_at"],
                    }
                    for row in rows
                ]


def create_control_plane_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresControlPlaneService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/control")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "control-plane identity verification unavailable",
        )

    def _configured() -> PostgresControlPlaneService:
        if service is None:
            raise HTTPException(status_code=503, detail="control_plane_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_control_input") from exc
        if isinstance(exc, ControlPlaneNotFound):
            raise HTTPException(status_code=404, detail="control_record_not_found") from exc
        raise exc

    @router.get("/tenant-policy")
    def get_tenant_policy(request: Request) -> dict[str, object]:
        try:
            policy = _configured().get_policy(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "policy": policy}

    @router.put("/tenant-policy")
    def update_tenant_policy(body: TenantPolicyBody, request: Request) -> dict[str, object]:
        try:
            policy = _configured().update_policy(
                _identity(request),
                monthly_model_budget_krw=body.monthly_model_budget_krw,
                max_runs_per_day=body.max_runs_per_day,
                hitl_approval_timeout_ms=body.hitl_approval_timeout_ms,
                allowed_models=body.allowed_models,
                allowed_tools=body.allowed_tools,
                connector_secret_refs=body.connector_secret_refs,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "policy": policy}

    @router.get("/quota-status")
    def quota_status(request: Request) -> dict[str, object]:
        try:
            quota = _configured().quota_status(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "quota": quota}

    @router.get("/consents")
    def list_consents(
        request: Request,
        subject_id: str | None = Query(default=None, alias="subjectId", max_length=200),
    ) -> dict[str, object]:
        try:
            items = _configured().list_consents(_identity(request), subject_id=subject_id)
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/consents", status_code=201)
    def record_consent(body: ConsentBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().record_consent(
                _identity(request),
                subject_id=body.subject_id,
                purpose=body.purpose,
                channel=body.channel,
                version=body.version,
                status=body.status,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/consents/{consent_id}/revoke")
    def revoke_consent(consent_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().revoke_consent(_identity(request), str(consent_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.get("/stores")
    def list_stores(request: Request) -> dict[str, object]:
        try:
            items = _configured().list_stores(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/memberships")
    def list_memberships(request: Request) -> dict[str, object]:
        try:
            items = _configured().list_memberships(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
