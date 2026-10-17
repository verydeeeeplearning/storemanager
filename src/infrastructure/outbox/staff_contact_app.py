"""Approved native staff contact to local APP content and one exact receipt per recipient.

Only the existing server APP storage (`notification_deliveries`, channel app) is written. There
is no Kakao or other external channel here. The 22:00-08:00 KST hold is checked before any
content is created and again by the database triggers; a held step has not started an effect, so
it is returned as retryable and the single approved send happens at 08:00 or later.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import CheckViolation
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregatePermanentDispatchError,
    AggregateRetryableDispatchError,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts
from src.infrastructure.persistence.wakeup_claim_repository import db_now

_ANSWERS = {"available", "partially_available", "unavailable", "question"}
_HELD = "staff contact is held from 22:00 until 08:00 KST"


class PostgresStaffContactAppPublisher:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        owner: PostgresManagerStaffContacts,
        spec_for: Callable[[Any], Any],
        authorizer: PostgresAggregateDispatchAuthorizer,
    ) -> None:
        self._connect = conn_factory
        self._owner = owner
        self._spec_for = spec_for
        self._authorizer = authorizer

    def __call__(self, claim: Any, scope: Any) -> str:
        try:
            return self._publish(claim, scope)
        except AggregateRetryableDispatchError:
            raise
        except CheckViolation as exc:
            # The local transaction rolled back, so no APP content or receipt was accepted.
            if _HELD in str(exc):
                raise AggregateRetryableDispatchError(_HELD) from exc
            raise AggregatePermanentDispatchError(
                "staff contact APP effect is unavailable"
            ) from exc
        except (
            AggregateDispatchAuthorizationDenied,
            ManagerContractConflict,
            InvalidValue,
            PermissionDenied,
        ) as exc:
            raise AggregatePermanentDispatchError(
                "staff contact APP effect is unavailable"
            ) from exc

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
                    raise PermissionDenied("staff contact started lease is no longer current")
                cur.execute("SELECT app.staff_contact_quiet(app.staff_contact_dispatch_now()) AS q")
                held = cur.fetchone()
                if held is not None and held["q"]:
                    raise AggregateRetryableDispatchError(_HELD)
                spec = self._spec_for(claim)
                if spec is None:
                    raise PermissionDenied("staff contact exact registry binding is unavailable")
                self._authorizer.authorize_from_cursor(
                    cur,
                    claim,
                    scope,
                    spec,
                    step_row={**dict(step), "step_id": str(step["step_id"])},
                )
                prepared = self._owner.validate_dispatch_in_transaction(cur, claim)
                run_id = str(prepared["run_id"])
                cur.execute(
                    "SELECT * FROM manager_staff_contact_receipts "
                    "WHERE tenant_id=%s AND step_id=%s",
                    (claim.tenant_id, claim.step_id),
                )
                old = cur.fetchone()
                if old is not None:
                    return f"state:manager_staff_contact_receipts:{old['id']}"
                payload = prepared["step_payloads"][claim.step_index]
                if canonical_payload_hash(payload) != claim.payload_hash:
                    raise InvalidValue("staff contact child payload hash differs")
                recipient = payload["recipient_id"]
                result, skip_reason, notification_id = "skipped", None, None
                cur.execute(
                    "SELECT 1 FROM manager_staff_contact_receipts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND recipient_id=%s AND result='app_available'",
                    (claim.tenant_id, prepared["vacancy_id"], recipient),
                )
                recorded = cur.fetchone() is not None
                cur.execute(
                    "SELECT DISTINCT ON (subject_staff_id) artifact_kind,payload FROM "
                    "schedule_vacancy_artifacts WHERE tenant_id=%s AND vacancy_id=%s "
                    "AND subject_staff_id=%s AND artifact_kind IN "
                    "('candidate_response','withdrawal') ORDER BY subject_staff_id,"
                    "created_at DESC,id DESC",
                    (claim.tenant_id, prepared["vacancy_id"], recipient),
                )
                latest = cur.fetchone()
                answered = latest is not None and (
                    latest["artifact_kind"] == "withdrawal"
                    or latest["payload"].get("response") in _ANSWERS
                )
                if recorded:
                    skip_reason = "already_recorded"
                elif answered:
                    skip_reason = "answered"
                else:
                    # Existing ranking snapshot makes the delivered request reachable through
                    # the employee's established self reply boundary.
                    cur.execute(
                        "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                        (claim.tenant_id, prepared["vacancy_id"]),
                    )
                    vacancy = cur.fetchone()
                    sender = ProductIdentity(
                        claim.tenant_id,
                        str(prepared["acting_for_actor_id"]),
                        cast(ProductRole, str(prepared["acting_for_role"])),
                        str(prepared["store_id"]),
                    )
                    self._owner._schedules._create_candidate_snapshot(cur, sender, vacancy)
                    notification_id = str(
                        uuid5(
                            NAMESPACE_URL,
                            f"store-os:staff-contact-app:{claim.tenant_id}:{claim.step_id}",
                        )
                    )
                    cur.execute(
                        "INSERT INTO notification_deliveries(id,tenant_id,run_id,channel,"
                        "template_id,target_ref,idempotency_key,status,title,body) VALUES "
                        "(%s,%s,%s,'app','manager_staff_contact:v1',%s,%s,'app_available',"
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
                receipt_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:staff-contact-receipt:{claim.tenant_id}:{claim.step_id}",
                    )
                )
                cur.execute(
                    "INSERT INTO manager_staff_contact_receipts(tenant_id,id,store_id,case_id,"
                    "vacancy_id,preparation_id,run_id,approval_request_id,step_id,recipient_id,"
                    "payload_hash,result,skip_reason,notification_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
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
                        claim.payload_hash,
                        result,
                        skip_reason,
                        notification_id,
                    ),
                )
                return f"state:manager_staff_contact_receipts:{receipt_id}"
