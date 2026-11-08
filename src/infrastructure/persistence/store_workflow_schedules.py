"""A scoped durable calendar cursor feeds the existing accepted workflow queue atomically."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.store_workflow import WorkflowDefinition
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.services.store_workflow_schedule import due_schedule
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

_DUE = """
 tenant_id=%s AND store_id=ANY(%s::uuid[]) AND workflow_id=ANY(%s::uuid[])
 AND state='active' AND next_due_at<=%s AND current_activation_command_id IS NOT NULL
 AND (last_schedule_error IS NULL OR last_schedule_checked_at<=%s-interval '60 seconds')
"""


def _ids(values: tuple[str, ...], *, empty: bool = False) -> tuple[str, ...]:
    if not isinstance(values, tuple) or len(values) > 100 or (not values and not empty):
        raise InvalidValue("예약 실행 범위를 지정해 주세요.")
    try:
        return tuple(sorted({str(UUID(value)) for value in values}))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue("예약 실행 범위의 식별자를 확인해 주세요.") from exc


class PostgresStoreWorkflowSchedules:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        submit_scheduled: Callable[..., dict[str, Any]],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._submit, self._clock = submit_scheduled, clock

    def _now(self, cur: Any) -> datetime:
        now = (
            self._clock()
            if self._clock is not None
            else cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        )
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("예약 실행 시각에는 시간대가 필요합니다.")
        return now.astimezone(UTC)

    def run_once(
        self,
        tenant_id: str,
        *,
        store_ids: tuple[str, ...],
        workflow_ids: tuple[str, ...] | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        tenant_id = _ids((tenant_id,))[0]
        stores = _ids(store_ids)
        workflows = None if workflow_ids is None else _ids(workflow_ids, empty=True)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("예약 순회 건수는 1부터 100까지 지정해 주세요.")
        report: dict[str, Any] = {"scanned": 0, "queued": 0, "outcomes": [], "errors": []}
        if workflows == ():
            return report
        actor = self._access.resolve_service(tenant_id)
        scope = ManagerWorkScope(tenant_id, None)
        with self._access.session(scope, actor) as cur:
            now = self._now(cur)
            # Apply both optional allowlists before discovery; never claim then filter.
            cur.execute(
                "SELECT store_id,workflow_id,current_activation_command_id,next_due_at "
                "FROM store_workflows WHERE tenant_id=%s AND store_id=ANY(%s::uuid[]) "
                "AND (%s::uuid[] IS NULL OR workflow_id=ANY(%s::uuid[])) "
                "AND state='active' AND next_due_at<=%s "
                "AND current_activation_command_id IS NOT NULL "
                "AND (last_schedule_error IS NULL "
                "OR last_schedule_checked_at<=%s-interval '60 seconds') "
                "ORDER BY next_due_at,workflow_id LIMIT %s",
                (
                    tenant_id,
                    list(stores),
                    None if workflows is None else list(workflows),
                    None if workflows is None else list(workflows),
                    now,
                    now,
                    limit,
                ),
            )
            candidates = cur.fetchall()
        report["scanned"] = len(candidates)
        for candidate in candidates:
            workflow_id = str(candidate["workflow_id"])
            store_id = str(candidate["store_id"])
            try:
                status = self._consume(tenant_id, store_id, workflow_id, actor)
            except Exception as exc:  # noqa: BLE001 — other scoped schedules remain independent
                code = "schedule_submission_failed"
                self._record_failure(tenant_id, store_id, workflow_id, actor, candidate, code)
                report["errors"].append((workflow_id, type(exc).__name__))
                report["outcomes"].append((workflow_id, code))
            else:
                report["outcomes"].append((workflow_id, status))
                if status == "queued":
                    report["queued"] += 1
                elif status not in {"not_due", "locked"}:
                    report["errors"].append((workflow_id, status))
        return report

    def _consume(
        self, tenant_id: str, store_id: str, workflow_id: str, actor: ManagerRepositoryActor
    ) -> str:
        scope = ManagerWorkScope(tenant_id, store_id)
        with self._access.session(scope, actor) as cur:
            now = self._now(cur)
            cur.execute(
                "SELECT * FROM store_workflows WHERE " + _DUE + " FOR UPDATE SKIP LOCKED",
                (tenant_id, [store_id], [workflow_id], now, now),
            )
            head = cur.fetchone()
            if head is None:
                return "not_due"
            # Re-read DB time after lock acquisition; a long lock wait cannot authorize old work.
            now = self._now(cur)
            # Activations are append-only; the head lock pins this immutable command.
            cur.execute(
                "SELECT a.*,r.definition FROM store_workflow_activations a "
                "JOIN store_workflow_revisions r ON r.tenant_id=a.tenant_id "
                "AND r.store_id=a.store_id AND r.workflow_id=a.workflow_id "
                "AND r.revision=a.revision "
                "WHERE a.tenant_id=%s AND a.store_id=%s AND a.workflow_id=%s AND a.command_id=%s "
                "AND a.state='active' AND a.revision=%s",
                (
                    tenant_id,
                    store_id,
                    workflow_id,
                    head["current_activation_command_id"],
                    head["active_revision"],
                ),
            )
            activation = cur.fetchone()
            if activation is None or activation["membership_ref"] is None:
                self._fail(
                    cur, tenant_id, store_id, workflow_id, "activation_authority_missing", now
                )
                return "activation_authority_missing"
            cur.execute(
                "SELECT id FROM tenant_memberships WHERE tenant_id=%s AND id=%s AND user_id=%s "
                "AND role=%s AND status='active' AND (role IN ('owner','hq_admin') OR store_id=%s) "
                "FOR SHARE",
                (
                    tenant_id,
                    activation["membership_ref"],
                    str(activation["actor_id"]),
                    activation["acting_for_role"],
                    store_id,
                ),
            )
            if cur.fetchone() is None:
                self._fail(
                    cur, tenant_id, store_id, workflow_id, "activation_membership_revoked", now
                )
                return "activation_membership_revoked"
            try:
                definition = WorkflowDefinition.from_dict(activation["definition"])
                occurrence = due_schedule(
                    definition.payload["trigger"], next_due_at=head["next_due_at"], now=now
                )
            except InvalidValue:
                self._fail(cur, tenant_id, store_id, workflow_id, "schedule_invalid", now)
                return "schedule_invalid"
            if occurrence is None:
                return "not_due"
            human = ManagerRepositoryActor(
                tenant_id,
                str(activation["actor_id"]),
                "human",
                f"membership:{activation['membership_ref']}",
                now,
                0,
            )
            try:
                self._access.bind_in_transaction(cur, scope, human)
            except PermissionDenied:
                self._access.bind_in_transaction(cur, scope, actor)
                self._fail(
                    cur, tenant_id, store_id, workflow_id, "activation_membership_revoked", now
                )
                return "activation_membership_revoked"
            identity = ProductIdentity(
                tenant_id, human.principal_id, cast(Any, activation["acting_for_role"]), store_id
            )
            self._submit(
                cur,
                identity,
                store_id=store_id,
                workflow_id=workflow_id,
                revision=head["active_revision"],
                activation_command_id=str(head["current_activation_command_id"]),
                scheduled_for_at=occurrence.scheduled_for_at,
                business_date=occurrence.business_date,
                cancellation_epoch=head["cancellation_epoch"],
                coalesced_from_at=occurrence.coalesced_from_at,
            )
            cur.execute(
                "UPDATE store_workflows SET next_due_at=%s,last_schedule_error=NULL,"
                "last_schedule_checked_at=%s WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s",
                (occurrence.next_due_at, now, tenant_id, store_id, workflow_id),
            )
            return "queued"

    @staticmethod
    def _fail(cur: Any, tenant: str, store: str, workflow: str, code: str, now: datetime) -> None:
        cur.execute(
            "UPDATE store_workflows SET next_due_at=NULL,last_schedule_error=%s,"
            "last_schedule_checked_at=%s WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s",
            (code, now, tenant, store, workflow),
        )

    def _record_failure(
        self,
        tenant: str,
        store: str,
        workflow: str,
        actor: ManagerRepositoryActor,
        candidate: dict[str, Any],
        code: str,
    ) -> None:
        with self._access.session(ManagerWorkScope(tenant, store), actor) as cur:
            cur.execute(
                "UPDATE store_workflows SET last_schedule_error=%s,last_schedule_checked_at=%s "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s AND state='active' "
                "AND current_activation_command_id=%s AND next_due_at=%s",
                (
                    code,
                    self._now(cur),
                    tenant,
                    store,
                    workflow,
                    candidate["current_activation_command_id"],
                    candidate["next_due_at"],
                ),
            )
