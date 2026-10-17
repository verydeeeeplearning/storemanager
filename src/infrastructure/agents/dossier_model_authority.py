"""Recheck the bound preparation Case before each dossier model-port call."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from psycopg.rows import dict_row

from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelRequest, ModelResult, PolicySnapshot, TokenBudget
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.okf.dossier_documents import PostgresDossierDocuments


@dataclass(frozen=True)
class PostgresDossierModelAuthority:
    conn_factory: Callable[[], Any]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def __call__(self, job: Mapping[str, Any], scope: Any, request: ModelRequest) -> None:
        if (
            str(request.identity.tenant_id) != str(scope.tenant_id)
            or str(job["tenant_id"]) != str(scope.tenant_id)
            or str(request.identity.run_id) != str(job["parent_run_id"])
            or request.lease_owner is None
            or not request.lease_owner.startswith(f"deep-agent:{job['job_id']}:")
        ):
            raise PermissionDenied("dossier model authority binding changed")
        projection = job.get("context_projection", {})
        if not projection.get("facts") or not projection.get("selected_refs"):
            raise PermissionDenied("dossier model requires admitted input")
        worker = request.lease_owner.removeprefix(f"deep-agent:{job['job_id']}:")
        service = PostgresGrantService(self.conn_factory, clock=self.clock)
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT c.* FROM grant_dossier_cases c JOIN deep_agent_jobs j "
                    "ON j.tenant_id=c.tenant_id AND j.job_id=c.deep_agent_job_id "
                    "WHERE c.tenant_id=%s AND c.store_id=%s AND j.job_id=%s "
                    "AND j.parent_run_id=%s AND c.state='dossier_researching' "
                    "AND j.status='running' AND j.lease_owner=%s "
                    "AND j.lease_expires_at > now() AND j.deadline_at > now() "
                    "AND j.context_projection->>'summary_ref'='summary:dossier:'||c.case_id::text "
                    "FOR SHARE OF c",
                    (
                        scope.tenant_id,
                        request.identity.store_id,
                        job["job_id"],
                        job["parent_run_id"],
                        worker,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied(
                        "dossier model requires its active bound preparation Case"
                    )
                service._require_current_source(cur, dict(row), now=service._clock_now())
                PostgresDossierDocuments(self.conn_factory).assert_current(
                    dict(row), projection.get("facts", ())
                )


@dataclass(frozen=True)
class DossierAuthorityModelGateway:
    inner: Any
    assert_allowed: Callable[[ModelRequest], None]

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        self.assert_allowed(request)
        return self.inner.complete(request, policy, budget)
