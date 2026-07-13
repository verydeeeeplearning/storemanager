"""Authenticated product API for starting and observing production agent runs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

import jwt
from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

IdentityResolver = Callable[[str], object]
_RUN_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
AgentCapability = Literal["mon03", "exe01", "peo01", "peo02", "lab01"]


class AgentRunBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    capability: AgentCapability
    store_id: UUID = Field(alias="storeId")
    session_id: str = Field(alias="sessionId", min_length=1, max_length=200)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class PostgresAgentRunService:
    def __init__(self, conn_factory: Any, *, run_factory: Any, salt_version: str) -> None:
        if not salt_version.strip():
            raise ValueError("runtime canary salt version is required")
        self._connect = conn_factory
        self._runs = run_factory
        self._salt = salt_version

    @staticmethod
    def _require_role(identity: ProductIdentity) -> None:
        if identity.role not in _RUN_ROLES:
            raise PermissionDenied("agent run creation requires a manager role")

    def _require_store(self, identity: ProductIdentity, store_id: str) -> None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM stores s WHERE s.tenant_id=%s AND s.id=%s AND EXISTS ("
                    "SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=s.tenant_id "
                    "AND m.user_id=%s AND m.role=%s AND m.status='active' "
                    "AND (m.store_id IS NULL OR m.store_id=s.id))",
                    (identity.tenant_id, store_id, identity.actor_id, identity.role),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("active store membership is required")

    def create(
        self,
        identity: ProductIdentity,
        *,
        capability: AgentCapability,
        store_id: str,
        session_id: str,
        idempotency_key: str,
    ) -> dict[str, object]:
        self._require_role(identity)
        self._require_store(identity, store_id)
        result = self._runs.create(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
            session_id=session_id,
            capability=capability,
            idempotency_key=idempotency_key,
            salt_version=self._salt,
        )
        return {
            "run_id": result.run_id,
            "status": result.status,
            "assignment": result.assignment,
            "variant_ref": result.variant_ref,
            "model_name": result.model_name,
            "created": result.created,
        }

    def get(self, identity: ProductIdentity, run_id: str) -> dict[str, object]:
        self._require_role(identity)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT r.run_id,r.store_id,r.capability,r.status,r.termination_reason,"
                    "r.created_at,r.updated_at,a.assignment,a.selected_variant "
                    "FROM graph_runs r JOIN runtime_canary_assignments a "
                    "ON a.tenant_id=r.tenant_id AND a.run_id=r.run_id "
                    "WHERE r.tenant_id=%s AND r.run_id=%s",
                    (identity.tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise KeyError(run_id)
                self._require_store(identity, str(row["store_id"]))
                selected = row["selected_variant"]
                return {
                    "run_id": str(row["run_id"]),
                    "store_id": str(row["store_id"]),
                    "capability": row["capability"],
                    "status": row["status"],
                    "termination_reason": row["termination_reason"],
                    "assignment": row["assignment"],
                    "variant_ref": selected["variant_ref"],
                    "model_name": selected["model_name"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }


def create_agent_run_router(
    *, identity_resolver: IdentityResolver | None, service: PostgresAgentRunService | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/agent-runs")

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None or service is None:
            raise HTTPException(status_code=503, detail="agent runtime is not configured")
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token:
            raise HTTPException(status_code=401, detail="bearer token required")
        try:
            value = identity_resolver(token)
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="invalid token") from exc
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="identity verification unavailable"
            ) from exc
        if not isinstance(value, ProductIdentity):
            raise HTTPException(status_code=401, detail="verified identity required")
        return value

    @router.post("")
    def create_run(body: AgentRunBody, request: Request) -> dict[str, object]:
        try:
            return service.create(  # type: ignore[union-attr]
                identity(request),
                capability=body.capability,
                store_id=str(body.store_id),
                session_id=body.session_id,
                idempotency_key=body.idempotency_key,
            )
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(status_code=409, detail="agent run is not admissible") from exc

    @router.get("/{run_id}")
    def get_run(run_id: UUID, request: Request) -> dict[str, object]:
        try:
            return service.get(identity(request), str(run_id))  # type: ignore[union-attr]
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail="forbidden") from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="agent run not found") from exc

    return router
