"""Current selected Case and schedule inputs to an immutable APP inquiry.

This owner does not approve, link a runtime, send, or treat a client hash as a
source. Later effect owners must validate the same source in their transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from psycopg.errors import LockNotAvailable
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_next_action import ManagerActionAdmission, NextActionSubjectKind
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_delivery import inquiry_steps
from src.domain.services.manager_contact_preview import (
    ContactScope,
    ContactSenderKind,
    ManagerContactApprovalPreview,
    ManagerContactPreview,
    SelectedContactDecision,
    parse_manager_contact_approval_payload,
    validate_manager_contact_approval_source,
)
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )


class PostgresManagerContactPreparations:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        decisions: PostgresManagerDecisionRepository,
        schedules: PostgresScheduleService,
    ) -> None:
        self._connect = conn_factory
        self._decisions = decisions
        self._schedules = schedules
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def _current(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        actor: Any,
        scope: ManagerWorkScope,
        case_id: str,
        vacancy_id: str,
        contact: ContactScope,
    ) -> tuple[SelectedContactDecision, dict[str, Any], dict[str, Any], str]:
        # Current principal and selected source hold Case/correlation locks before
        # every cycle lock, matching the existing Case control lock prefix.
        selected = self._decisions.selected_in_transaction(
            cur,
            scope=scope,
            actor=actor,
            subject_kind=NextActionSubjectKind.CASE,
            subject_id=case_id,
        )
        if selected is None:
            raise ManagerContractConflict("contact source has no current selected decision")
        cur.execute(
            "SELECT feature_id,primary_capability_id FROM manager_cases "
            "WHERE tenant_id=%s AND case_id=%s AND store_id=%s",
            (scope.tenant_id, case_id, scope.store_id),
        )
        case = cur.fetchone()
        if case is None or (case["feature_id"], case["primary_capability_id"]) != ("F03", "peo01"):
            raise PermissionDenied("contact source must belong to the current staffing Case")
        source = SelectedContactDecision(selected[1], selected[0], ManagerActionAdmission.ALLOWED)
        cur.execute(
            "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (scope.tenant_id, scope.store_id, vacancy_id),
        )
        vacancy = cur.fetchone()
        if vacancy is None:
            raise InvalidValue("contact vacancy is unavailable in the selected store")
        cur.execute(
            "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
            "AND week_start<=timezone(timezone,%s)::date "
            "AND week_start+6>=timezone(timezone,%s)::date FOR UPDATE",
            (scope.tenant_id, scope.store_id, vacancy["shift_start_at"], vacancy["shift_start_at"]),
        )
        cycle = cur.fetchone()
        if cycle is None or cycle["status"] == "cancelled":
            raise ManagerContractConflict("contact requires a current schedule cycle")
        if contact.window_end > vacancy["shift_start_at"]:
            raise InvalidValue("contact window cannot extend past the vacant shift start")
        try:
            cur.execute(
                "SELECT staff.staff_id FROM staff JOIN tenant_memberships membership "
                "ON membership.tenant_id=staff.tenant_id AND membership.user_id=staff.staff_id "
                "WHERE staff.tenant_id=%s AND staff.staff_id=ANY(%s::text[]) "
                "AND membership.store_id=%s AND membership.role='staff' "
                "AND membership.status='active' AND staff.employment_status='employed' "
                "ORDER BY staff.staff_id FOR SHARE OF staff,membership NOWAIT",
                (scope.tenant_id, list(contact.recipient_ids), scope.store_id),
            )
            recipients = tuple(str(row["staff_id"]) for row in cur.fetchall())
        except LockNotAvailable as exc:
            raise ManagerContractConflict("contact recipient authority changed") from exc
        if recipients != contact.recipient_ids:
            raise ManagerContractConflict("contact recipient authority is unavailable")
        ranked, watermark, _ = self._schedules._rank_candidates(cur, identity, vacancy)
        eligible = {candidate.staff_id for candidate in ranked if candidate.eligible}
        if not set(recipients).issubset(eligible):
            raise ManagerContractConflict("contact recipient is no longer an eligible candidate")
        cur.execute(
            "SELECT DISTINCT ON (subject_staff_id) subject_staff_id,artifact_kind,payload "
            "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND store_id=%s "
            "AND vacancy_id=%s AND subject_staff_id=ANY(%s::text[]) "
            "AND artifact_kind IN ('candidate_response','withdrawal') "
            "ORDER BY subject_staff_id,created_at DESC,id DESC",
            (scope.tenant_id, scope.store_id, vacancy_id, list(recipients)),
        )
        if any(
            row["artifact_kind"] == "withdrawal"
            or row["payload"].get("response") in {"available", "partially_available", "unavailable"}
            for row in cur.fetchall()
        ):
            raise ManagerContractConflict("contact recipient has already responded")
        return source, dict(vacancy), dict(cycle), watermark

    def prepare(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        vacancy_id: str,
        contact: ContactScope,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._schedules._require_write(identity)
        if not isinstance(contact, ContactScope) or (
            contact.sender.kind is not ContactSenderKind.HUMAN
            or contact.sender.principal_id != identity.actor_id
        ):
            raise PermissionDenied("contact sender must remain the verified human caller")
        if not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key.strip()) <= 200:
            raise InvalidValue("contact command key must be explicit and bounded")
        if identity.store_id is None:
            raise PermissionDenied("contact requires the verified current store")
        scope = ManagerWorkScope(identity.tenant_id, identity.store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        request_hash = canonical_payload_hash(
            {
                "case_id": case_id,
                "vacancy_id": vacancy_id,
                "contact": contact.to_payload(),
                "prepared_by": identity.actor_id,
            }
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(scope.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                source, vacancy, cycle, watermark = self._current(
                    cur,
                    identity,
                    actor=actor,
                    scope=scope,
                    case_id=case_id,
                    vacancy_id=vacancy_id,
                    contact=contact,
                )
                now = db_now(cur)
                if now >= contact.window_end:
                    raise ManagerContractConflict("contact review window has ended")
                cur.execute(
                    "SELECT * FROM manager_vacancy_contact_preparations "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (scope.tenant_id, idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise ManagerContractConflict(
                            "contact command key changed its exact binding"
                        )
                    self._validate_row(existing, source, vacancy, cycle, watermark, now)
                    return dict(existing)
                preparation_id = str(uuid4())
                deliveries = inquiry_steps(
                    preparation_id=preparation_id,
                    tenant_id=scope.tenant_id,
                    store_id=str(scope.store_id),
                    vacancy_id=vacancy_id,
                    contact=contact,
                    followup_at=contact.followup_at,
                )
                public = ManagerContactApprovalPreview.from_private(
                    ManagerContactPreview(source, contact, now, contact.window_end)
                )
                steps = canonicalize_aggregate_steps(
                    run_id=preparation_id,
                    approval_risk_tier="R3",
                    execute_before=contact.window_end,
                    steps=[step.to_step(index) for index, step in enumerate(deliveries)],
                )
                cur.execute(
                    "INSERT INTO manager_vacancy_contact_preparations("
                    "id,tenant_id,store_id,case_id,vacancy_id,cycle_id,cycle_version,"
                    "confirmed_version,candidate_input_watermark,vacancy_payload_hash,"
                    "manager_contact_preview,manager_contact_semantic_hash,step_payloads,"
                    "aggregate_steps,aggregate_payload_hash,execute_before,prepared_by,"
                    "created_at,idempotency_key,request_hash) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "RETURNING *",
                    (
                        preparation_id,
                        scope.tenant_id,
                        scope.store_id,
                        case_id,
                        vacancy_id,
                        cycle["id"],
                        cycle["current_draft_version"],
                        cycle["confirmed_version"],
                        watermark,
                        vacancy["payload_hash"],
                        Jsonb(public.to_payload()),
                        public.semantic_hash,
                        Jsonb([step.to_payload() for step in deliveries]),
                        Jsonb(aggregate_steps_payload(steps)),
                        aggregate_payload_hash(steps),
                        contact.window_end,
                        identity.actor_id,
                        now,
                        idempotency_key,
                        request_hash,
                    ),
                )
                result = cur.fetchone()
                if result is None:
                    raise ManagerContractConflict("contact preparation was not recorded")
                return dict(result)

    @staticmethod
    def _validate_row(
        row: Any,
        source: SelectedContactDecision,
        vacancy: Any,
        cycle: Any,
        watermark: str,
        now: Any,
    ) -> None:
        public = parse_manager_contact_approval_payload(
            row["manager_contact_preview"], row["manager_contact_semantic_hash"]
        )
        validate_manager_contact_approval_source(
            public, current_selected=source, current_contact=public.contact, at=now
        )
        if (
            str(cycle["id"]) != str(row["cycle_id"])
            or cycle["current_draft_version"] != row["cycle_version"]
            or cycle["confirmed_version"] != row["confirmed_version"]
            or watermark != row["candidate_input_watermark"]
            or vacancy["payload_hash"] != row["vacancy_payload_hash"]
        ):
            raise ManagerContractConflict("contact preparation schedule inputs changed")

        deliveries = inquiry_steps(
            preparation_id=str(row["id"]),
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            vacancy_id=str(row["vacancy_id"]),
            contact=public.contact,
            followup_at=public.contact.followup_at,
        )
        frozen = canonicalize_aggregate_steps(
            run_id=str(row["id"]),
            approval_risk_tier="R3",
            execute_before=public.review_expires_at,
            steps=[step.to_step(index) for index, step in enumerate(deliveries)],
        )
        if (
            row["step_payloads"] != [step.to_payload() for step in deliveries]
            or row["aggregate_steps"] != aggregate_steps_payload(frozen)
            or row["aggregate_payload_hash"] != aggregate_payload_hash(frozen)
            or row["execute_before"] != public.review_expires_at
            or str(row["prepared_by"]) != public.contact.sender.principal_id
        ):
            raise ManagerContractConflict("contact preparation changed its reviewed child binding")
