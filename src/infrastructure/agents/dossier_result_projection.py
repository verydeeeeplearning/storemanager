"""Project immutable completed MON-03 results under the worker's tenant scope."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from psycopg.rows import dict_row

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.grants import GrantDossierConflict, PostgresGrantService
from src.infrastructure.okf.dossier_documents import PostgresDossierDocuments
from src.infrastructure.okf.dossier_result_admission import (
    DossierResultRejected,
    admit_dossier_result,
    dossier_citation_refs,
)
from src.infrastructure.persistence.dossier_result_rejections import record_dossier_result_rejection

_citation_refs = dossier_citation_refs


@dataclass(frozen=True)
class DossierProjectionReport:
    projected: tuple[str, ...] = ()
    held: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class PostgresDossierResultProjection:
    conn_factory: Callable[[], Any]
    storage: Any
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def run_once(self, scope: Any, *, limit: int = 1) -> DossierProjectionReport:
        if type(limit) is not int or not 1 <= limit <= 10:
            raise InvalidValue("dossier projection limit must be between one and ten")
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            ids = conn.execute(
                "SELECT c.case_id::text FROM grant_dossier_cases c "
                "JOIN deep_agent_jobs j ON j.tenant_id=c.tenant_id "
                "AND j.job_id=c.deep_agent_job_id "
                "JOIN deep_agent_results r ON r.tenant_id=j.tenant_id AND r.job_id=j.job_id "
                "WHERE c.tenant_id=%s AND c.state='dossier_researching' "
                "AND j.status='completed' ORDER BY c.deadline,c.case_id",
                (scope.tenant_id,),
            ).fetchall()
        projected: list[str] = []
        held: list[str] = []
        errors: list[str] = []
        for (case_id,) in ids:
            if len(projected) >= limit:
                break
            try:
                outcome = self._project(scope, case_id)
                if outcome:
                    projected.append(case_id)
                elif outcome is None:
                    errors.append(case_id)
            except (GrantDossierConflict, PermissionDenied):
                held.append(case_id)
            except Exception:  # noqa: BLE001 -- one corrupt result must not hide other results
                errors.append(case_id)
        return DossierProjectionReport(tuple(projected), tuple(held), tuple(errors))

    def _project(self, scope: Any, case_id: str) -> bool | None:
        service = PostgresGrantService(self.conn_factory, clock=self.clock)
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT c.*,c.deep_agent_job_id::text AS job_id,r.result_ref,r.output_digest,"
                    "r.output_schema_ref,j.context_projection,j.policy_snapshot_hash,"
                    "j.specialist_manifest "
                    "FROM grant_dossier_cases c JOIN deep_agent_jobs j "
                    "ON j.tenant_id=c.tenant_id AND j.job_id=c.deep_agent_job_id "
                    "JOIN deep_agent_results r ON r.tenant_id=j.tenant_id AND r.job_id=j.job_id "
                    "WHERE c.tenant_id=%s AND c.case_id=%s AND c.state='dossier_researching' "
                    "AND j.status='completed' FOR UPDATE OF c",
                    (scope.tenant_id, case_id),
                )
                row = cur.fetchone()
                if row is None:
                    return False
                service._require_current_source(cur, row, now=self.clock())
                PostgresDossierDocuments(self.conn_factory).assert_current(
                    row, row["context_projection"].get("facts", ())
                )
                try:
                    artifact = admit_dossier_result(row, self.storage)
                except DossierResultRejected as rejection:
                    service._require_current_source(cur, row, now=self.clock())
                    record_dossier_result_rejection(cur, row, rejection, self.clock())
                    return None
                now = self.clock()
                service._require_current_source(cur, row, now=now)
                PostgresDossierDocuments(self.conn_factory).assert_current(
                    row, row["context_projection"].get("facts", ())
                )
                case = service._entity(cur, row)
                artifact = replace(artifact, version=len(case.artifacts) + 1)
                service._persist_dossier_artifact(cur, row, artifact, row["result_ref"], now=now)
                return True
