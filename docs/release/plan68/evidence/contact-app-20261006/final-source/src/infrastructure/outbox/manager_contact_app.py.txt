"""Owned approved inquiry to local APP content and durable per-recipient phase evidence."""

from collections.abc import Callable
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import CheckViolation
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import parse_manager_contact_approval_payload
from src.domain.services.manager_contact_selection import (
    ContactPhase,
    RecipientContactState,
    contact_recipients,
)
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregatePermanentDispatchError,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.manager_contact_preparations import (
    PostgresManagerContactPreparations,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerContactAppPublisher:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        owner: PostgresManagerContactPreparations,
        spec_for: Callable[[Any], Any],
    ) -> None:
        self._connect = conn_factory
        self._owner = owner
        self._spec_for = spec_for
        self._authorizer = PostgresAggregateDispatchAuthorizer(
            conn_factory, manager_contact_owner=owner
        )

    def __call__(self, claim: Any, scope: Any) -> str:
        try:
            receipt_ref = self._publish(claim, scope)
        except (
            AggregateDispatchAuthorizationDenied,
            ManagerContractConflict,
            InvalidValue,
            PermissionDenied,
            CheckViolation,
        ) as exc:
            # The local transaction rolled back: no APP content or receipt was accepted.
            raise AggregatePermanentDispatchError(
                "contact current APP effect is unavailable"
            ) from exc

        self._observe_committed_availability(claim, scope)
        return receipt_ref

    def _observe_committed_availability(self, claim: Any, scope: Any) -> None:
        # Publication has committed before opening this connection. Any failure now
        # is an unknown outcome with durable content, never a known no-effect error.
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._owner.lock_case_for_dispatch_in_transaction(
                    cur, tenant_id=scope.tenant_id, approval_id=claim.approval_request_id
                )
                outbox, step = PostgresAggregateSagaService._lock_claim(cur, claim, scope)
                now = db_now(cur)
                if (
                    step["started_at"] is None
                    or outbox["cancel_requested_at"] is not None
                    or step["cancel_requested_at"] is not None
                    or step["lease_expires_at"] <= now
                    or outbox["lease_expires_at"] <= now
                ):
                    raise PermissionDenied("contact postcommit lease is no longer current")
                spec = self._spec_for(claim)
                if spec is None:
                    raise PermissionDenied("contact exact registry binding is unavailable")
                self._authorizer.authorize_from_cursor(
                    cur,
                    claim,
                    scope,
                    spec,
                    step_row={**dict(step), "step_id": str(step["step_id"])},
                )
                self._owner.validate_dispatch_in_transaction(cur, claim)
                cur.execute(
                    "SELECT id,store_id,result FROM manager_vacancy_contact_receipts "
                    "WHERE tenant_id=%s AND step_id=%s",
                    (claim.tenant_id, claim.step_id),
                )
                receipt = cur.fetchone()
                if receipt is None:
                    raise InvalidValue("contact committed receipt is unavailable")
                if receipt["result"] != "app_available":
                    return
                cur.execute(
                    "INSERT INTO manager_vacancy_contact_availability_observations "
                    "(tenant_id,receipt_id,store_id,step_id) VALUES (%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,receipt_id) DO NOTHING",
                    (claim.tenant_id, receipt["id"], receipt["store_id"], claim.step_id),
                )

    def _publish(self, claim: Any, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._owner.lock_case_for_dispatch_in_transaction(
                    cur, tenant_id=scope.tenant_id, approval_id=claim.approval_request_id
                )
                outbox, step = PostgresAggregateSagaService._lock_claim(cur, claim, scope)
                now = db_now(cur)
                if (
                    step["started_at"] is None
                    or outbox["cancel_requested_at"] is not None
                    or step["cancel_requested_at"] is not None
                    or step["lease_expires_at"] <= now
                    or outbox["lease_expires_at"] <= now
                ):
                    raise PermissionDenied("contact started lease is no longer current")
                spec = self._spec_for(claim)
                if spec is None:
                    raise PermissionDenied("contact exact registry binding is unavailable")
                self._authorizer.authorize_from_cursor(
                    cur,
                    claim,
                    scope,
                    spec,
                    step_row={**dict(step), "step_id": str(step["step_id"])},
                )
                prepared = self._owner.validate_dispatch_in_transaction(cur, claim)
                run_id = self._run_id(cur, claim)
                public = parse_manager_contact_approval_payload(
                    prepared["manager_contact_preview"], prepared["manager_contact_semantic_hash"]
                )
                cur.execute(
                    "SELECT * FROM manager_vacancy_contact_receipts WHERE tenant_id=%s AND "
                    "step_id=%s",
                    (claim.tenant_id, claim.step_id),
                )
                old = cur.fetchone()
                if old is not None:
                    return f"state:manager_vacancy_contact_receipts:{old['id']}"
                payload = prepared["step_payloads"][claim.step_index]
                if canonical_payload_hash(payload) != claim.payload_hash:
                    raise InvalidValue("contact child payload hash differs")
                phase = ContactPhase(payload["phase"])
                cur.execute(
                    "SELECT receipt.recipient_id,receipt.phase,seen.observed_at FROM "
                    "manager_vacancy_contact_receipts receipt LEFT JOIN "
                    "manager_vacancy_contact_availability_observations seen ON "
                    "seen.tenant_id=receipt.tenant_id AND seen.receipt_id=receipt.id "
                    "WHERE receipt.tenant_id=%s AND receipt.vacancy_id=%s "
                    "AND receipt.result='app_available'",
                    (claim.tenant_id, prepared["vacancy_id"]),
                )
                prior = {
                    (row["recipient_id"], row["phase"]): row["observed_at"]
                    for row in cur.fetchall()
                }
                cur.execute(
                    "SELECT DISTINCT ON (subject_staff_id) subject_staff_id,artifact_kind,"
                    "payload FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND "
                    "vacancy_id=%s AND subject_staff_id=ANY(%s::text[]) AND artifact_kind IN "
                    "('candidate_response','withdrawal') ORDER BY subject_staff_id,"
                    "created_at DESC,id DESC",
                    (claim.tenant_id, prepared["vacancy_id"], list(public.contact.recipient_ids)),
                )
                replies = {
                    row["subject_staff_id"]: "withdrawn"
                    if row["artifact_kind"] == "withdrawal"
                    else row["payload"].get("response")
                    for row in cur.fetchall()
                }
                states = tuple(
                    RecipientContactState(
                        recipient,
                        replies.get(recipient),
                        prior.get((recipient, "initial")) is not None,
                        (recipient, "initial") in prior,
                        (recipient, "followup") in prior,
                        True,
                        prior.get((recipient, "initial")),
                    )
                    for recipient in public.contact.recipient_ids
                )
                selected = contact_recipients(
                    public.contact,
                    phase=phase,
                    states=states,
                    at=now,
                    frozen_followup_due_at=public.contact.followup_at,
                    parent_active=True,
                )
                recipient = payload["recipient_id"]
                result, skip_reason, notification_id = "skipped", None, None
                if recipient in selected:
                    # Existing owned ranking snapshot makes the exact delivered request reachable
                    # through the current employee's established self reply boundary.
                    cur.execute(
                        "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                        (claim.tenant_id, prepared["vacancy_id"]),
                    )
                    vacancy = cur.fetchone()
                    linked = self._owner._linked_preparation_for_run(
                        cur, tenant_id=claim.tenant_id, run_id=run_id
                    )
                    original = linked["runtime_identity"]
                    sender = ProductIdentity(
                        claim.tenant_id,
                        str(prepared["prepared_by"]),
                        original["actor_role"],
                        str(prepared["store_id"]),
                    )
                    self._owner._schedules._create_candidate_snapshot(cur, sender, vacancy)
                    notification_id = str(
                        uuid5(
                            NAMESPACE_URL, f"store-os:contact-app:{claim.tenant_id}:{claim.step_id}"
                        )
                    )
                    cur.execute(
                        "INSERT INTO notification_deliveries(id,tenant_id,run_id,channel,"
                        "template_id,target_ref,idempotency_key,status,title,body) VALUES "
                        "(%s,%s,%s,'app','manager_vacancy_contact:v1',%s,%s,'app_available',"
                        "'대체근무 요청',%s)",
                        (
                            notification_id,
                            claim.tenant_id,
                            run_id,
                            claim.target_ref,
                            claim.idempotency_key,
                            payload["message"],
                        ),
                    )
                    result = "app_available"
                elif (recipient, phase.value) in prior:
                    skip_reason = "already_recorded"
                elif replies.get(recipient) is not None:
                    skip_reason = "answered"
                elif prior.get((recipient, "initial")) is None:
                    skip_reason = "initial_unavailable"
                else:
                    skip_reason = "initial_too_late"
                receipt_id = str(
                    uuid5(
                        NAMESPACE_URL, f"store-os:contact-receipt:{claim.tenant_id}:{claim.step_id}"
                    )
                )
                cur.execute(
                    "INSERT INTO manager_vacancy_contact_receipts(tenant_id,id,store_id,"
                    "case_id,vacancy_id,preparation_id,run_id,approval_request_id,step_id,"
                    "recipient_id,phase,payload_hash,result,skip_reason,notification_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        claim.tenant_id,
                        receipt_id,
                        prepared["store_id"],
                        prepared["case_id"],
                        prepared["vacancy_id"],
                        prepared["id"],
                        run_id,
                        claim.approval_request_id,
                        claim.step_id,
                        recipient,
                        phase.value,
                        claim.payload_hash,
                        result,
                        skip_reason,
                        notification_id,
                    ),
                )
                return f"state:manager_vacancy_contact_receipts:{receipt_id}"

    @staticmethod
    def _run_id(cur: Any, claim: Any) -> str:
        cur.execute(
            "SELECT run_id FROM approval_requests WHERE tenant_id=%s AND id=%s",
            (claim.tenant_id, claim.approval_request_id),
        )
        row = cur.fetchone()
        if row is None:
            raise InvalidValue("contact approval is unavailable")
        return str(row["run_id"])
