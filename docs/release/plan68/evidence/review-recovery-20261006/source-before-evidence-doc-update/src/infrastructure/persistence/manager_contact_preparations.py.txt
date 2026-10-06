"""Current selected Case and schedule inputs to an immutable APP inquiry.

This owner does not approve, send, or treat a client hash as a source. Runtime
linking validates the current source before and after the normal run factory;
unlinked runs cannot be claimed. Effect owners validate in their own transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from psycopg.errors import LockNotAvailable
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_next_action import ManagerActionAdmission, NextActionSubjectKind
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.services.approval_proposal_identity import AGENT_PROPOSER_ACTOR_ID
from src.domain.services.manager_contact_delivery import INQUIRY_POLICY_TOOL, inquiry_steps
from src.domain.services.manager_contact_markers import is_manager_contact_approval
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
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    decode_accepted_snapshot,
)
from src.infrastructure.persistence.manager_intent_repository import work_evidence_business_dates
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
        allow_completed_replies: bool = False,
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
        # Existing employee writers hold the cycle before their common Case.
        # Refuse a held cycle while owning our source Case; never invert that wait.
        try:
            cur.execute(
                "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
                "AND week_start<=timezone(timezone,%s)::date "
                "AND week_start+6>=timezone(timezone,%s)::date FOR UPDATE NOWAIT",
                (
                    scope.tenant_id,
                    scope.store_id,
                    vacancy["shift_start_at"],
                    vacancy["shift_start_at"],
                ),
            )
            cycle = cur.fetchone()
        except LockNotAvailable as exc:
            raise ManagerContractConflict("contact schedule inputs are changing") from exc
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
        if not allow_completed_replies and any(
            row["artifact_kind"] == "withdrawal"
            or row["payload"].get("response") in {"available", "partially_available", "unavailable"}
            for row in cur.fetchall()
        ):
            raise ManagerContractConflict("contact recipient has already responded")
        self._require_reviewed_period(cur, scope, case_id, cycle)
        return source, dict(vacancy), dict(cycle), watermark

    @staticmethod
    def _require_reviewed_period(
        cur: Any, scope: ManagerWorkScope, case_id: str, cycle: Any
    ) -> None:
        cur.execute(
            "SELECT s.payload FROM agent_accepted_intent_snapshots s "
            "JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id "
            "AND c.store_id=s.store_id AND c.goal_ref='accepted-intent:'||s.snapshot_id::text "
            "WHERE s.tenant_id=%s AND s.case_id=%s AND s.store_id=%s",
            (scope.tenant_id, case_id, scope.store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("contact reviewed weekly period is unavailable")
        accepted = decode_accepted_snapshot(row["payload"])
        days = work_evidence_business_dates(
            cur, scope.tenant_id, {case_id: accepted.reviewed_payload.basis}
        )
        day = days.get(case_id)
        if (
            accepted.scope != scope
            or accepted.case_id != case_id
            or accepted.reviewed_payload.feature_id != "F03"
            or accepted.expires_at <= db_now(cur)
            or day is None
            or not cycle["week_start"] <= day <= cycle["week_start"] + timedelta(days=6)
        ):
            raise ManagerContractConflict("contact vacancy differs from its reviewed weekly period")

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

    def validate_in_transaction(
        self, cur: Any, identity: ProductIdentity, *, preparation_id: str
    ) -> dict[str, Any]:
        return self._validate_preparation(cur, identity, preparation_id=preparation_id)

    def _validate_preparation(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        preparation_id: str,
        allow_completed_replies: bool = False,
    ) -> dict[str, Any]:
        """Replies can only be skipped by the exact already-approved effect owner."""
        self._schedules._require_write(identity)
        if identity.store_id is None:
            raise PermissionDenied("contact requires the verified current store")
        scope = ManagerWorkScope(identity.tenant_id, identity.store_id)
        cur.execute(
            "SELECT * FROM manager_vacancy_contact_preparations "
            "WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (scope.tenant_id, scope.store_id, preparation_id),
        )
        row = cur.fetchone()
        if row is None or str(row["prepared_by"]) != identity.actor_id:
            raise PermissionDenied("contact preparation differs from the current caller")
        cur.execute(
            "SELECT id,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (scope.tenant_id, identity.actor_id, identity.role),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("contact caller's current membership is unavailable")
        actor = ManagerRepositoryActor(
            scope.tenant_id,
            identity.actor_id,
            "human",
            f"membership:{member['id']}",
            member["authenticated_at"],
            0,
        )
        public = parse_manager_contact_approval_payload(
            row["manager_contact_preview"], row["manager_contact_semantic_hash"]
        )
        source, vacancy, cycle, watermark = self._current(
            cur,
            identity,
            actor=actor,
            scope=scope,
            case_id=str(row["case_id"]),
            vacancy_id=str(row["vacancy_id"]),
            contact=public.contact,
            allow_completed_replies=allow_completed_replies,
        )
        self._validate_row(row, source, vacancy, cycle, watermark, db_now(cur))
        return dict(row)

    def _linked_preparation_for_run(
        self, cur: Any, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        """Read the immutable run link before acquiring any mutable execution row."""
        cur.execute(
            "SELECT p.*,r.runtime_identity,r.capability,r.execution_mode,"
            "r.store_id AS run_store_id "
            "FROM manager_vacancy_contact_runtime_links link "
            "JOIN manager_vacancy_contact_preparations p ON p.tenant_id=link.tenant_id "
            "AND p.id=link.preparation_id JOIN graph_runs r ON r.tenant_id=link.tenant_id "
            "AND r.run_id=link.run_id WHERE link.tenant_id=%s AND link.run_id=%s",
            (tenant_id, run_id),
        )
        prepared = cur.fetchone()
        if prepared is None:
            raise PermissionDenied("contact run has no exact immutable preparation link")
        frozen = prepared["runtime_identity"]
        if (
            prepared["capability"] != "peo01"
            or prepared["execution_mode"] != "live"
            or str(prepared["run_store_id"]) != str(prepared["store_id"])
            or frozen.get("authority_context") != self.runtime_authority(prepared)
            or frozen.get("actor_id") != str(prepared["prepared_by"])
        ):
            raise PermissionDenied("contact run frozen authority differs")
        return dict(prepared)

    def lock_case_for_run_in_transaction(
        self, cur: Any, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        """Case-first prefix before approval, run and outbox locks."""
        prepared = self._linked_preparation_for_run(cur, tenant_id=tenant_id, run_id=run_id)
        cur.execute(
            "SELECT case_id FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s FOR UPDATE",
            (tenant_id, prepared["store_id"], prepared["case_id"]),
        )
        if cur.fetchone() is None:
            raise ManagerContractConflict("contact source Case is unavailable")
        return dict(prepared)

    def validate_run_in_transaction(
        self, cur: Any, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        return self._validate_run(cur, tenant_id=tenant_id, run_id=run_id)

    def _validate_run(
        self,
        cur: Any,
        *,
        tenant_id: str,
        run_id: str,
        allow_completed_replies: bool = False,
    ) -> dict[str, Any]:
        prepared = self.lock_case_for_run_in_transaction(cur, tenant_id=tenant_id, run_id=run_id)
        frozen = prepared["runtime_identity"]
        return self._validate_preparation(
            cur,
            ProductIdentity(
                tenant_id,
                str(prepared["prepared_by"]),
                frozen["actor_role"],
                str(prepared["store_id"]),
            ),
            preparation_id=str(prepared["id"]),
            allow_completed_replies=allow_completed_replies,
        )

    def _reviewer_actor(
        self, cur: Any, reviewer: ProductIdentity, prepared: Any
    ) -> ManagerRepositoryActor:
        self._schedules._require_write(reviewer)
        if reviewer.tenant_id != str(prepared["tenant_id"]) or (
            reviewer.store_id is not None and reviewer.store_id != str(prepared["store_id"])
        ):
            raise PermissionDenied("contact reviewer differs from the current store scope")
        cur.execute(
            "SELECT id,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (reviewer.tenant_id, reviewer.actor_id, reviewer.role),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("contact reviewer's current membership is unavailable")
        actor = ManagerRepositoryActor(
            reviewer.tenant_id,
            reviewer.actor_id,
            "human",
            f"membership:{member['id']}",
            member["authenticated_at"],
            0,
        )
        self._access.bind_in_transaction(
            cur, ManagerWorkScope(reviewer.tenant_id, str(prepared["store_id"])), actor
        )
        return actor

    def lock_case_for_approval_in_transaction(
        self, cur: Any, *, tenant_id: str, approval_id: str, reviewer: ProductIdentity | None
    ) -> bool:
        cur.execute(
            "SELECT * FROM approval_requests WHERE tenant_id=%s AND id=%s", (tenant_id, approval_id)
        )
        row = cur.fetchone()
        if row is None or not is_manager_contact_approval(row):
            return False
        if reviewer is None:
            raise PermissionDenied("contact approval needs a verified current product reviewer")
        prepared = self._linked_preparation_for_run(
            cur, tenant_id=tenant_id, run_id=str(row["run_id"])
        )
        self._reviewer_actor(cur, reviewer, prepared)
        self.lock_case_for_run_in_transaction(cur, tenant_id=tenant_id, run_id=str(row["run_id"]))
        return True

    def validate_approval_in_transaction(
        self, cur: Any, *, tenant_id: str, approval: Any, reviewer: ProductIdentity
    ) -> dict[str, Any]:
        return self._validate_approval(
            cur, tenant_id=tenant_id, approval=approval, reviewer=reviewer
        )

    def _validate_approval(
        self,
        cur: Any,
        *,
        tenant_id: str,
        approval: Any,
        reviewer: ProductIdentity,
        allow_completed_replies: bool = False,
    ) -> dict[str, Any]:
        prepared = self._linked_preparation_for_run(
            cur, tenant_id=tenant_id, run_id=str(approval["run_id"])
        )
        actor = self._reviewer_actor(cur, reviewer, prepared)
        prepared = self._validate_run(
            cur,
            tenant_id=tenant_id,
            run_id=str(approval["run_id"]),
            allow_completed_replies=allow_completed_replies,
        )
        public = parse_manager_contact_approval_payload(
            prepared["manager_contact_preview"], prepared["manager_contact_semantic_hash"]
        )
        if (
            approval.get("manager_contact_preview") != public.to_payload()
            or approval.get("manager_contact_semantic_hash") != public.semantic_hash
            or approval.get("aggregate_steps") != prepared["aggregate_steps"]
            or approval.get("aggregate_payload_hash") != prepared["aggregate_payload_hash"]
            or approval.get("execute_before") != prepared["execute_before"]
            or approval.get("action_preview") != public.action_preview
            or approval.get("target_kind") != INQUIRY_POLICY_TOOL
            or approval.get("target_id") != str(approval["run_id"])
            or approval.get("required_role") != "store_mgr"
            or approval.get("action_risk_tier") != "R3"
            or str(approval.get("caller_actor_id")) != str(prepared["prepared_by"])
            or approval.get("auth_type") != "on_behalf_of"
            or str(approval.get("requester_actor_id")) != AGENT_PROPOSER_ACTOR_ID
            or approval.get("outbox_job_type") != "aggregate_saga"
            or approval.get("outbox_idempotency_key")
            != f"f03:vacancy-contact-aggregate:{prepared['id']}"
            or approval.get("payload_hash") != prepared["aggregate_payload_hash"]
            or approval.get("payload_ref")
            != f"aggregate-saga:sha256:{prepared['aggregate_payload_hash']}"
            or approval.get("preview_ref")
            != (
                f"manager-contact:v{public.to_payload()['schema_version']}:"
                f"sha256:{public.semantic_hash}"
            )
        ):
            raise ManagerContractConflict(
                "contact approval differs from the exact prepared inquiry"
            )
        # Source validation binds the historical caller. Restore the current
        # reviewer binding before the approval owner continues, in this same Tx.
        self._access.bind_in_transaction(
            cur, ManagerWorkScope(reviewer.tenant_id, str(prepared["store_id"])), actor
        )
        return prepared

    def lock_case_for_dispatch_in_transaction(
        self, cur: Any, *, tenant_id: str, approval_id: str
    ) -> dict[str, Any]:
        cur.execute(
            "SELECT * FROM approval_requests WHERE tenant_id=%s AND id=%s", (tenant_id, approval_id)
        )
        approval = cur.fetchone()
        if approval is None or not is_manager_contact_approval(approval):
            raise PermissionDenied("contact dispatch has no exact inquiry approval")
        self.lock_case_for_run_in_transaction(
            cur, tenant_id=tenant_id, run_id=str(approval["run_id"])
        )
        return dict(approval)

    def validate_dispatch_in_transaction(self, cur: Any, claim: Any) -> dict[str, Any]:
        approval = self.lock_case_for_dispatch_in_transaction(
            cur, tenant_id=claim.tenant_id, approval_id=claim.approval_request_id
        )
        if approval["status"] != "approved" or approval["decided_by"] is None:
            raise PermissionDenied("contact dispatch requires the actual human approval")
        cur.execute(
            "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role IN ('owner','hq_admin','store_manager') AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (claim.tenant_id, str(approval["decided_by"])),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("contact approver's current authority is unavailable")
        prepared = self._validate_approval(
            cur,
            tenant_id=claim.tenant_id,
            allow_completed_replies=True,
            approval=approval,
            reviewer=ProductIdentity(
                claim.tenant_id,
                str(approval["decided_by"]),
                member["role"],
                str(approval["store_id"]),
            ),
        )
        if type(claim.step_index) is not int or not 0 <= claim.step_index < len(
            prepared["aggregate_steps"]
        ):
            raise ManagerContractConflict(
                "contact child index differs from its approved preparation"
            )
        frozen = prepared["aggregate_steps"][claim.step_index]
        if (
            any(
                str(getattr(claim, key)) != str(frozen[key])
                for key in (
                    "step_id",
                    "step_index",
                    "step_kind",
                    "tool_name",
                    "tool_schema_hash",
                    "risk_tier",
                    "target_ref",
                    "payload_ref",
                    "payload_hash",
                    "idempotency_key",
                )
            )
            or claim.execute_before != prepared["execute_before"]
        ):
            raise ManagerContractConflict(
                "contact child differs from its exact approved preparation"
            )
        return prepared

    def validate_review_in_transaction(
        self, cur: Any, reviewer: ProductIdentity, approval_id: str
    ) -> dict[str, Any]:
        cur.execute(
            "SELECT * FROM approval_requests WHERE tenant_id=%s AND id=%s",
            (reviewer.tenant_id, approval_id),
        )
        approval = cur.fetchone()
        if approval is None:
            raise ManagerContractConflict("contact review is unavailable")
        return self.validate_approval_in_transaction(
            cur, tenant_id=reviewer.tenant_id, approval=approval, reviewer=reviewer
        )

    def validate_staging_in_transaction(
        self,
        cur: Any,
        run_id: str,
        scope: Any,
        public: ManagerContactApprovalPreview,
        intent: dict[str, Any],
    ) -> None:
        prepared = self.validate_run_in_transaction(cur, tenant_id=scope.tenant_id, run_id=run_id)
        if (
            public.to_payload() != prepared["manager_contact_preview"]
            or public.semantic_hash != prepared["manager_contact_semantic_hash"]
            or intent.get("tool_name") != "schedule_vacancy_inquire"
            or intent.get("aggregate_steps") != prepared["aggregate_steps"]
        ):
            raise ManagerContractConflict("contact staging changed its exact preparation")

    @staticmethod
    def runtime_authority(row: Any) -> dict[str, str]:
        return {
            "authority_kind": "product_preparation",
            "preparation_kind": "f03_vacancy_contact",
            "preparation_id": str(row["id"]),
            "aggregate_payload_hash": row["aggregate_payload_hash"],
            "manager_contact_semantic_hash": row["manager_contact_semantic_hash"],
            "case_id": str(row["case_id"]),
        }

    def attach_runtime(
        self, identity: ProductIdentity, *, preparation_id: str, runtime_gateway: Any
    ) -> dict[str, Any]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                prepared = self.validate_in_transaction(
                    cur, identity, preparation_id=preparation_id
                )
        # The normal factory owns a separate transaction. A crash or stop in this
        # gap may leave a run, but cannot leave a claimable execution without a link.
        key = f"f03:vacancy-contact:{preparation_id}"
        created = runtime_gateway.create_product_workflow(
            identity,
            capability="peo01",
            store_id=str(prepared["store_id"]),
            session_id=key,
            idempotency_key=key,
            authority_context=self.runtime_authority(prepared),
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                prepared = self.validate_in_transaction(
                    cur, identity, preparation_id=preparation_id
                )
                cur.execute(
                    "INSERT INTO manager_vacancy_contact_runtime_links(tenant_id,store_id,"
                    "preparation_id,run_id,aggregate_payload_hash,manager_contact_semantic_hash) "
                    "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,preparation_id) DO NOTHING",
                    (
                        identity.tenant_id,
                        prepared["store_id"],
                        preparation_id,
                        created["run_id"],
                        prepared["aggregate_payload_hash"],
                        prepared["manager_contact_semantic_hash"],
                    ),
                )
                cur.execute(
                    "SELECT * FROM manager_vacancy_contact_runtime_links "
                    "WHERE tenant_id=%s AND preparation_id=%s",
                    (identity.tenant_id, preparation_id),
                )
                linked = cur.fetchone()
                if linked is None or str(linked["run_id"]) != str(created["run_id"]):
                    raise ManagerContractConflict(
                        "contact runtime replay changed its exact binding"
                    )
                return dict(linked)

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
