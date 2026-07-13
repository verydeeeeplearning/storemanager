"""Authenticated, tenant-scoped lifecycle API for asynchronous Deep Agent jobs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

IdentityResolver = Callable[[str], object]
_JOB_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_CANCELLABLE = frozenset({"queued", "running"})
_TERMINAL = frozenset(
    {"completed", "failed", "cancelled", "timed_out", "budget_exhausted"}
)


class PostgresDeepAgentJobService:
    """Expose only safe refs and lifecycle metadata; child inputs/transcripts stay private."""

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    @staticmethod
    def _require_role(identity: ProductIdentity) -> None:
        if identity.role not in _JOB_ROLES:
            raise PermissionDenied("Deep Agent job access requires a manager role")

    @staticmethod
    def _select(*, for_update: bool = False) -> str:
        lock = " FOR UPDATE OF j" if for_update else ""
        return (
            "SELECT j.job_id,j.parent_run_id,j.capability,j.job_kind,j.status,j.task_ref,"
            "j.input_ref,j.output_schema_ref,j.error_code,j.attempts,j.max_attempts,"
            "j.deadline_at,j.created_at,j.started_at,j.finished_at,j.updated_at,"
            "d.result_ref,d.output_schema_ref AS result_output_schema_ref,"
            "d.artifact_refs,d.provenance_refs,d.usage "
            "FROM deep_agent_jobs j JOIN graph_runs r "
            "ON r.tenant_id=j.tenant_id AND r.run_id=j.parent_run_id "
            "LEFT JOIN deep_agent_results d "
            "ON d.tenant_id=j.tenant_id AND d.job_id=j.job_id "
            "WHERE j.tenant_id=%s AND j.job_id=%s AND EXISTS ("
            "SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=j.tenant_id "
            "AND m.user_id=%s AND m.role=%s AND m.status='active' "
            "AND (m.store_id IS NULL OR m.store_id=r.store_id))" + lock
        )

    @staticmethod
    def _public(row: Any) -> dict[str, object]:
        return {
            "job_id": str(row["job_id"]),
            "parent_run_id": str(row["parent_run_id"]),
            "capability": row["capability"],
            "job_kind": row["job_kind"],
            "status": row["status"],
            "task_ref": row["task_ref"],
            "input_ref": row["input_ref"],
            "output_schema_ref": row["output_schema_ref"],
            "result_ref": row["result_ref"],
            "result_output_schema_ref": row["result_output_schema_ref"],
            "artifact_refs": list(row["artifact_refs"] or ()),
            "provenance_refs": list(row["provenance_refs"] or ()),
            "usage": dict(row["usage"] or {}),
            "error_code": row["error_code"],
            "attempts": int(row["attempts"]),
            "max_attempts": int(row["max_attempts"]),
            "deadline_at": row["deadline_at"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "updated_at": row["updated_at"],
        }

    def get(self, identity: ProductIdentity, job_id: str) -> dict[str, object]:
        self._require_role(identity)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    self._select(),
                    (identity.tenant_id, job_id, identity.actor_id, identity.role),
                )
                row = cur.fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._public(row)

    def cancel(self, identity: ProductIdentity, job_id: str) -> dict[str, object]:
        """Atomically authorize, cancel, revoke a live lease, and append one audit event."""

        self._require_role(identity)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    self._select(for_update=True),
                    (identity.tenant_id, job_id, identity.actor_id, identity.role),
                )
                row = cur.fetchone()
                if row is None:
                    raise KeyError(job_id)
                status = str(row["status"])
                if status == "cancelled":
                    return {
                        "job_id": job_id,
                        "status": "cancelled",
                        "cancelled": False,
                    }
                if status not in _CANCELLABLE:
                    if status not in _TERMINAL:
                        raise RuntimeError("Deep Agent job has an invalid lifecycle state")
                    raise InvalidValue("terminal Deep Agent job cannot be cancelled")
                cur.execute(
                    "UPDATE deep_agent_jobs SET status='cancelled',lease_owner=NULL,"
                    "lease_expires_at=NULL,error_code='cancelled',finished_at=now(),"
                    "updated_at=now() WHERE tenant_id=%s AND job_id=%s",
                    (identity.tenant_id, job_id),
                )
                cur.execute(
                    "SELECT COALESCE(max(event_seq),0)+1 AS next_seq "
                    "FROM deep_agent_job_events WHERE tenant_id=%s AND job_id=%s",
                    (identity.tenant_id, job_id),
                )
                event_seq = int(cur.fetchone()["next_seq"])
                cur.execute(
                    "INSERT INTO deep_agent_job_events("
                    "event_id,tenant_id,job_id,event_seq,event_name,event_ref,details"
                    ") VALUES (%s,%s,%s,%s,'cancelled',%s,%s)",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        job_id,
                        event_seq,
                        f"audit:deep-agent:{job_id}:{event_seq}:cancelled",
                        Jsonb(
                            {
                                "error_code": "cancelled",
                                "actor_id": identity.actor_id,
                                "actor_role": identity.role,
                            }
                        ),
                    ),
                )
        return {"job_id": job_id, "status": "cancelled", "cancelled": True}


def create_deep_agent_job_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresDeepAgentJobService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/deep-agent-jobs")

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None or service is None:
            raise HTTPException(status_code=503, detail="Deep Agent jobs are not configured")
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

    @router.get("/{job_id}")
    def get_job(job_id: UUID, request: Request) -> dict[str, object]:
        try:
            return service.get(identity(request), str(job_id))  # type: ignore[union-attr]
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail="forbidden") from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Deep Agent job not found") from exc

    @router.post("/{job_id}/cancel")
    def cancel_job(job_id: UUID, request: Request) -> dict[str, object]:
        try:
            return service.cancel(identity(request), str(job_id))  # type: ignore[union-attr]
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail="forbidden") from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Deep Agent job not found") from exc
        except InvalidValue as exc:
            raise HTTPException(status_code=409, detail="Deep Agent job is terminal") from exc

    return router
