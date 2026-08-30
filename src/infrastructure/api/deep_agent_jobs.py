"""MON-03 Deep Agent job의 테넌트 스코프 조회·취소 서비스 (PLAN_45 Phase 3.5 · C7).

PLAN_44가 지운 `api/deep_agent_jobs.py`에서 **서비스 클래스만** 되살렸다.
`create_deep_agent_job_router`(`/v1/deep-agent-jobs`)는 **일부러 복구하지 않았다** —
F06 대시보드는 job status를 `grants.py`의 dossier 봉투로 읽지 이 라우트로 읽지 않는다.
없는 라우트를 되살리면 PLAN_44가 줄인 OpenAPI 표면(166→153)만 다시 늘어난다.
필요해지면 그때 라우터를 별도로 추가한다.

노출 원칙은 그대로다: **안전한 ref와 lifecycle 메타데이터만** 나간다. 자식 입력과
transcript는 절대 이 표면을 통과하지 않는다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.deep_agent_job_state import DEEP_AGENT_TERMINAL
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_JOB_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_CANCELLABLE = frozenset({"queued", "running"})
# 🔒 **정본은 도메인이다** (PLAN_60 P0.8). 종전에는 이 집합이 여기와
#    `agents/deep_agent_jobs.py:94` 에 **두 벌**로 있었다 — 한쪽에 상태를 더하면 다른
#    쪽은 그것을 terminal 로 안 보고, 그 어긋남은 예외가 아니라 **조용한 오판**이 된다.
#    `test/unit/domain/test_deep_agent_job_state.py` 가 `is` 로(=='=='이 아니라) 확인한다.
_TERMINAL = DEEP_AGENT_TERMINAL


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
