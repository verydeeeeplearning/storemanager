"""Native staff contact: one reviewed preparation per mgr01 run, an approval record, and the
current-source checks that every later step (review, decision, dispatch) repeats in its own
transaction (PLAN_70 7.4, decision 7).

The producer is a bounded native run whose acting_for human accepted the Case; the service
principal is the requester. This owner never sends: it freezes the exact contact, stages the
approval row, and answers "is this still exactly what was approved" for the approval processor
and the dispatch authorizer. A changed message, recipient set, period, Case version, run or
prepared hash needs a new preparation and a new approval.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from psycopg.errors import LockNotAvailable, UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_agent_followup import require_manager_case_for_agent
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.manager_staff_contact import PreparedStaffContact, StaffContactRequest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext
from src.domain.services.korea_time import KST
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
)
from src.domain.services.staff_contact_binding import (
    StaffContactApprovalPreview,
    StaffContactNativeBinding,
    parse_staff_contact_approval_payload,
)
from src.domain.services.staff_contact_delivery import (
    STAFF_CONTACT_DELIVERY_SCHEMA,
    STAFF_CONTACT_DELIVERY_TOOL,
    STAFF_CONTACT_PREPARE_TOOL,
    staff_contact_steps,
)
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_staff_contact import ManagerStaffContactPort
    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.persistence.manager_agent_operational_sources import (
        PostgresManagerAgentOperationalSources,
    )
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )

_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_APPROVER_ROLES = ("owner", "hq_admin", "store_manager")
_ANSWERS = {"available", "partially_available", "unavailable", "question"}


def _canonical_uuid(value: object, label: str) -> str:
    try:
        if isinstance(value, str) and str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise InvalidValue(f"{label} requires a canonical UUID")


class PostgresManagerStaffContacts:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        operational_sources: PostgresManagerAgentOperationalSources,
        cases: PostgresManagerCaseRepository,
        schedules: PostgresScheduleService,
        approval_stager: Any,
    ) -> None:
        self._connect = conn_factory
        self._sources = operational_sources
        self._cases = cases
        self._schedules = schedules
        self._stager = approval_stager
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    # ------------------------------------------------------------------ producer side

    @contextmanager
    def _command(self, context: RunContext, case_id: str) -> Iterator[tuple[Any, Any, Any]]:
        access = self._sources.resolve_access(context)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if context.identity.store_id is None:
                    raise PermissionDenied("staff contact requires its actual store")
                require_store_in_scope(cur, access, context.identity.store_id)
                self._cases.lock_in_transaction(
                    cur,
                    case_id,
                    GucTenantScope(access.tenant_id),
                    store_id=context.identity.store_id,
                )
                source = self._sources.validate_in_transaction(
                    cur, access, context, case_id=case_id
                )
                row = PostgresManagerAgentMessages._run(
                    cur, context.identity.run_id, access.tenant_id, lock=True
                )
                if row["runtime_identity"] != asdict(context.identity):
                    raise PermissionDenied("staff contact context differs from its service run")
                PostgresManagerAgentMessages._require_lease(cur, row, context)
                yield cur, access, source

    def prepare(
        self, context: RunContext, request: StaffContactRequest, tool_call_id: str
    ) -> PreparedStaffContact:
        """Freeze one contact for this run and stage its approval. Never sends."""
        if not isinstance(tool_call_id, str) or not 0 < len(tool_call_id.strip()) <= 200:
            raise InvalidValue("staff contact requires the actual bounded runtime call identity")
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("staff contact requires its server-bound Case")
        vacancy_id = _canonical_uuid(request.vacancy_id, "vacancy_id")
        recipients = tuple(
            sorted(_canonical_uuid(item, "recipient_id") for item in request.recipient_ids)
        )
        call_ref = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:staff-contact-call:{context.identity.tenant_id}:"
                f"{context.identity.run_id}:{tool_call_id}",
            )
        )
        request_hash = canonical_payload_hash(
            {
                "case_id": case_id,
                "vacancy_id": vacancy_id,
                "recipient_ids": list(recipients),
                "message": request.message,
                "starts_at": None if request.starts_at is None else request.starts_at.isoformat(),
                "ends_at": request.ends_at.isoformat(),
                "tool_call_ref": call_ref,
            }
        )
        with self._command(context, case_id) as (cur, access, source):
            existing = self._for_run(cur, access.tenant_id, context.identity.run_id)
            if existing is not None:
                if existing["request_hash"] != request_hash:
                    raise ManagerContractConflict(
                        "this run already prepared its one staff contact; a changed message, "
                        "recipient set or period needs a new run"
                    )
                row = existing
            else:
                row = self._insert(
                    cur,
                    context,
                    access,
                    source,
                    request,
                    vacancy_id,
                    recipients,
                    call_ref,
                    request_hash,
                )
        approval_id = self._stage(row, context)
        return self._summary(row, approval_id)

    def _for_run(self, cur: Any, tenant_id: str, run_id: str) -> Any:
        cur.execute(
            "SELECT * FROM manager_staff_contact_preparations WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        return cur.fetchone()

    def _insert(  # noqa: PLR0913
        self,
        cur: Any,
        context: RunContext,
        access: Any,
        source: Any,
        request: StaffContactRequest,
        vacancy_id: str,
        recipients: tuple[str, ...],
        call_ref: str,
        request_hash: str,
    ) -> Any:
        identity = context.identity
        case = source.current_case
        store_id = str(identity.store_id)
        require_manager_case_for_agent(case, tenant_id=access.tenant_id, store_id=store_id)
        if (
            case.feature_id != "F03"
            or case.primary_capability_id != "peo01"
            or source.accepted_snapshot is None
            or source.business_date is None
        ):
            raise PermissionDenied(
                "staff contact needs an accepted F03 staffing Case with a reviewed date"
            )
        now = db_now(cur)
        starts_at = request.starts_at or now
        for label, moment in (("starts_at", starts_at), ("ends_at", request.ends_at)):
            if moment.tzinfo is None or moment.utcoffset() is None:
                raise InvalidValue(f"staff contact {label} needs an explicit timezone")
        if starts_at < now - timedelta(seconds=5):
            raise InvalidValue("staff contact cannot start in the past")
        owner = ProductIdentity(access.tenant_id, access.actor_id, access.role, store_id)
        cur.execute(
            "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (access.tenant_id, store_id, vacancy_id),
        )
        vacancy = cur.fetchone()
        if vacancy is None:
            raise InvalidValue("contact vacancy is unavailable in the selected store")
        if request.ends_at > vacancy["shift_start_at"]:
            raise InvalidValue("contact window cannot extend past the vacant shift start")
        cycle = self._lock_cycle(cur, access.tenant_id, store_id, vacancy)
        self._require_period(cur, source.business_date, cycle, vacancy)
        watermark = self._require_recipients(cur, owner, recipients, vacancy, vacancy_id)
        contact = ContactScope(
            ContactPurpose.TRANSACTIONAL_INFORMATION,
            recipients,
            ContactChannel.APP,
            request.message,
            starts_at,
            request.ends_at,
            1,
            0,
            ContactSender(ContactSenderKind.HUMAN, access.actor_id),
        )
        service = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        if service.principal_id != identity.actor_id:
            raise PermissionDenied("staff contact requester differs from the service principal")
        binding = StaffContactNativeBinding(
            tenant_id=access.tenant_id,
            store_id=store_id,
            case_id=case.case_id,
            case_version=case.version,
            run_id=identity.run_id,
            tool_call_ref=call_ref,
            accepted_snapshot_id=source.accepted_snapshot.snapshot_id,
            acting_for_actor_id=access.actor_id,
            acting_for_role=access.role,
            requester_actor_id=identity.actor_id,
            vacancy_id=vacancy_id,
        )
        preview = StaffContactApprovalPreview.create(
            contact=contact, binding=binding, prepared_at=now, review_expires_at=contact.window_end
        )
        preparation_id = str(uuid4())
        deliveries = staff_contact_steps(preparation_id=preparation_id, preview=preview)
        steps = canonicalize_aggregate_steps(
            run_id=preparation_id,
            approval_risk_tier="R3",
            execute_before=contact.window_end,
            steps=[step.to_step(preview, index) for index, step in enumerate(deliveries)],
        )
        try:
            cur.execute(
                "INSERT INTO manager_staff_contact_preparations(id,tenant_id,store_id,case_id,"
                "run_id,tool_call_ref,accepted_snapshot_id,case_version,acting_for_actor_id,"
                "acting_for_role,requester_actor_id,vacancy_id,cycle_id,cycle_version,"
                "confirmed_version,candidate_input_watermark,vacancy_payload_hash,request_hash,"
                "prepared_hash,manager_contact_preview,manager_contact_semantic_hash,"
                "step_payloads,aggregate_steps,aggregate_payload_hash,execute_before,created_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                "%s,%s,%s) RETURNING *",
                (
                    preparation_id,
                    access.tenant_id,
                    store_id,
                    case.case_id,
                    identity.run_id,
                    call_ref,
                    binding.accepted_snapshot_id,
                    case.version,
                    access.actor_id,
                    access.role,
                    identity.actor_id,
                    vacancy_id,
                    cycle["id"],
                    cycle["current_draft_version"],
                    cycle["confirmed_version"],
                    watermark,
                    vacancy["payload_hash"],
                    request_hash,
                    preview.prepared_hash,
                    Jsonb(preview.to_payload()),
                    preview.semantic_hash,
                    Jsonb([step.to_payload(preview) for step in deliveries]),
                    Jsonb(aggregate_steps_payload(steps)),
                    aggregate_payload_hash(steps),
                    contact.window_end,
                    now,
                ),
            )
        except UniqueViolation as exc:
            raise ManagerContractConflict(
                "this run already prepared its one staff contact"
            ) from exc
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("staff contact preparation was not recorded")
        return row

    @staticmethod
    def _lock_cycle(cur: Any, tenant_id: str, store_id: str, vacancy: Any) -> Any:
        try:
            cur.execute(
                "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
                "AND week_start<=timezone(timezone,%s)::date "
                "AND week_start+6>=timezone(timezone,%s)::date FOR UPDATE NOWAIT",
                (tenant_id, store_id, vacancy["shift_start_at"], vacancy["shift_start_at"]),
            )
            cycle = cur.fetchone()
        except LockNotAvailable as exc:
            raise ManagerContractConflict("contact schedule inputs are changing") from exc
        if cycle is None or cycle["status"] == "cancelled":
            raise ManagerContractConflict("contact requires a current schedule cycle")
        return cycle

    @staticmethod
    def _require_period(cur: Any, business_date: Any, cycle: Any, vacancy: Any) -> None:
        """The vacancy must lie in the schedule week the owner reviewed when accepting the Case."""
        week_start = cycle["week_start"]
        if not week_start <= business_date <= week_start + timedelta(days=6):
            raise ManagerContractConflict("contact vacancy differs from its reviewed weekly period")
        shift_day = vacancy["shift_start_at"].astimezone(KST).date()
        if not week_start <= shift_day <= week_start + timedelta(days=6):
            raise ManagerContractConflict("contact vacancy differs from its reviewed weekly period")

    def _require_recipients(
        self,
        cur: Any,
        owner: ProductIdentity,
        recipients: tuple[str, ...],
        vacancy: Any,
        vacancy_id: str,
        *,
        allow_replied: bool = False,
    ) -> str:
        try:
            cur.execute(
                "SELECT staff.staff_id FROM staff JOIN tenant_memberships membership "
                "ON membership.tenant_id=staff.tenant_id AND membership.user_id=staff.staff_id "
                "WHERE staff.tenant_id=%s AND staff.staff_id=ANY(%s::text[]) "
                "AND membership.store_id=%s AND membership.role='staff' "
                "AND membership.status='active' AND staff.employment_status='employed' "
                "ORDER BY staff.staff_id FOR SHARE OF staff,membership NOWAIT",
                (owner.tenant_id, list(recipients), owner.store_id),
            )
            current = tuple(str(row["staff_id"]) for row in cur.fetchall())
        except LockNotAvailable as exc:
            raise ManagerContractConflict("contact recipient authority changed") from exc
        if current != recipients:
            raise ManagerContractConflict("contact recipient authority is unavailable")
        ranked, watermark, _ = self._schedules._rank_candidates(cur, owner, vacancy)
        if not set(recipients) <= {item.staff_id for item in ranked if item.eligible}:
            raise ManagerContractConflict("contact recipient is no longer an eligible candidate")
        cur.execute(
            "SELECT DISTINCT ON (subject_staff_id) subject_staff_id,artifact_kind,payload "
            "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND store_id=%s "
            "AND vacancy_id=%s AND subject_staff_id=ANY(%s::text[]) "
            "AND artifact_kind IN ('candidate_response','withdrawal') "
            "ORDER BY subject_staff_id,created_at DESC,id DESC",
            (owner.tenant_id, owner.store_id, vacancy_id, list(recipients)),
        )
        if not allow_replied and any(
            row["artifact_kind"] == "withdrawal" or row["payload"].get("response") in _ANSWERS
            for row in cur.fetchall()
        ):
            raise ManagerContractConflict("contact recipient has already responded")
        return str(watermark)

    def _stage(self, row: Any, context: RunContext) -> str:
        """Create the pending approval row. Replay returns the same row (idempotent per run)."""
        public = parse_staff_contact_approval_payload(
            row["manager_contact_preview"], row["manager_contact_semantic_hash"]
        )
        preparation_id = str(row["id"])
        scope = GucTenantScope(str(row["tenant_id"]))
        return str(
            self._stager(
                str(row["run_id"]),
                scope,
                {
                    "tool_name": STAFF_CONTACT_PREPARE_TOOL,
                    "category": "notify",
                    "tier": "R3",
                    "tool_call_id": str(
                        uuid5(
                            NAMESPACE_URL,
                            f"store-os:staff-contact-inquiry:{row['tenant_id']}:"
                            f"{row['run_id']}:{preparation_id}",
                        )
                    ),
                    "idempotency_key": f"manager-staff-contact:{preparation_id}",
                    "requester_actor_id": str(row["requester_actor_id"]),
                    "auth_type": "platform_service_account",
                    "caller_actor_id": "",
                    "store_id": str(row["store_id"]),
                    "required_approval_role": "store_mgr",
                    "action_preview": public.action_preview,
                    "preview_ref": f"manager-contact:v3:sha256:{public.semantic_hash}",
                    "payload_ref": f"aggregate-saga:sha256:{row['aggregate_payload_hash']}",
                    "job_type": "aggregate_saga",
                    "outbox_idempotency_key": f"staff-contact-aggregate:{preparation_id}",
                    "execute_before": public.review_expires_at.isoformat(),
                    "aggregate_steps": row["aggregate_steps"],
                    "manager_contact_preview": public.to_payload(),
                    "manager_contact_semantic_hash": public.semantic_hash,
                },
            )
        )

    @staticmethod
    def _summary(row: Any, approval_id: str) -> PreparedStaffContact:
        contact = row["manager_contact_preview"]["contact"]
        return PreparedStaffContact(
            str(row["id"]),
            approval_id,
            str(row["run_id"]),
            str(row["case_id"]),
            int(row["case_version"]),
            str(row["prepared_hash"]),
            datetime.fromisoformat(contact["window_start"]),
            datetime.fromisoformat(contact["window_end"]),
            len(contact["recipient_ids"]),
        )

    # ------------------------------------------------------------------ owner side

    def owns_run(self, cur: Any, tenant_id: str, run_id: str) -> bool:
        return self._for_run(cur, tenant_id, run_id) is not None

    def is_native_approval(self, cur: Any, tenant_id: str, approval: Any) -> bool:
        return approval.get("target_kind") == STAFF_CONTACT_PREPARE_TOOL and self.owns_run(
            cur, tenant_id, str(approval["run_id"])
        )

    def _prep_for_run(self, cur: Any, tenant_id: str, run_id: str) -> Any:
        row = self._for_run(cur, tenant_id, run_id)
        if row is None:
            raise PermissionDenied("staff contact run has no exact immutable preparation")
        return row

    def lock_case_for_run_in_transaction(
        self, cur: Any, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        """Case-first lock prefix before approval, run and outbox locks."""
        prepared = self._prep_for_run(cur, tenant_id, run_id)
        cur.execute(
            "SELECT case_id FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s FOR UPDATE",
            (tenant_id, prepared["store_id"], prepared["case_id"]),
        )
        if cur.fetchone() is None:
            raise ManagerContractConflict("staff contact source Case is unavailable")
        return dict(prepared)

    def validate_run_in_transaction(
        self, cur: Any, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        prepared = self.lock_case_for_run_in_transaction(cur, tenant_id=tenant_id, run_id=run_id)
        self._validate_current(cur, prepared, phase="staging")
        return prepared

    def validate_staging_in_transaction(
        self, cur: Any, run_id: str, scope: Any, public: Any, intent: dict[str, Any]
    ) -> None:
        prepared = self.validate_run_in_transaction(cur, tenant_id=scope.tenant_id, run_id=run_id)
        if (
            public.to_payload() != prepared["manager_contact_preview"]
            or public.semantic_hash != prepared["manager_contact_semantic_hash"]
            or intent.get("tool_name") != STAFF_CONTACT_PREPARE_TOOL
            or intent.get("aggregate_steps") != prepared["aggregate_steps"]
        ):
            raise ManagerContractConflict("staff contact staging changed its exact preparation")

    def lock_case_for_approval_in_transaction(
        self, cur: Any, *, tenant_id: str, approval_id: str, reviewer: ProductIdentity
    ) -> bool:
        approval = self._approval(cur, tenant_id, approval_id)
        if approval is None or not self.is_native_approval(cur, tenant_id, approval):
            return False
        prepared = self._prep_for_run(cur, tenant_id, str(approval["run_id"]))
        self._bind_reviewer(cur, reviewer, prepared)
        self.lock_case_for_run_in_transaction(
            cur, tenant_id=tenant_id, run_id=str(prepared["run_id"])
        )
        return True

    @staticmethod
    def _approval(cur: Any, tenant_id: str, approval_id: str) -> Any:
        cur.execute(
            "SELECT * FROM approval_requests WHERE tenant_id=%s AND id=%s", (tenant_id, approval_id)
        )
        return cur.fetchone()

    def _bind_reviewer(
        self, cur: Any, reviewer: ProductIdentity, prepared: Any
    ) -> ManagerRepositoryActor:
        if reviewer.role not in _WRITE_ROLES:
            raise PermissionDenied("staff contact review requires store manager authority")
        if reviewer.tenant_id != str(prepared["tenant_id"]) or (
            reviewer.store_id is not None and reviewer.store_id != str(prepared["store_id"])
        ):
            raise PermissionDenied("staff contact reviewer differs from the current store scope")
        cur.execute(
            "SELECT id,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (reviewer.tenant_id, reviewer.actor_id, reviewer.role),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("staff contact reviewer's current membership is unavailable")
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

    def validate_approval_in_transaction(
        self, cur: Any, *, tenant_id: str, approval: Any, reviewer: ProductIdentity
    ) -> dict[str, Any]:
        prepared = self._prep_for_run(cur, tenant_id, str(approval["run_id"]))
        actor = self._bind_reviewer(cur, reviewer, prepared)
        self.lock_case_for_run_in_transaction(
            cur, tenant_id=tenant_id, run_id=str(prepared["run_id"])
        )
        self._validate_current(cur, prepared, phase="approval")
        self._require_envelope(approval, prepared)
        # Source validation binds the historical acceptor. Restore the current reviewer.
        self._access.bind_in_transaction(
            cur, ManagerWorkScope(reviewer.tenant_id, str(prepared["store_id"])), actor
        )
        return dict(prepared)

    def validate_review_in_transaction(
        self, cur: Any, reviewer: ProductIdentity, approval_id: str
    ) -> dict[str, Any]:
        approval = self._approval(cur, reviewer.tenant_id, approval_id)
        if approval is None:
            raise ManagerContractConflict("staff contact review is unavailable")
        return self.validate_approval_in_transaction(
            cur, tenant_id=reviewer.tenant_id, approval=approval, reviewer=reviewer
        )

    @staticmethod
    def _require_envelope(approval: Any, prepared: Any) -> None:
        public = parse_staff_contact_approval_payload(
            prepared["manager_contact_preview"], prepared["manager_contact_semantic_hash"]
        )
        preparation_id = str(prepared["id"])
        if (
            approval.get("manager_contact_preview") != public.to_payload()
            or approval.get("manager_contact_semantic_hash") != public.semantic_hash
            or approval.get("aggregate_steps") != prepared["aggregate_steps"]
            or approval.get("aggregate_payload_hash") != prepared["aggregate_payload_hash"]
            or approval.get("execute_before") != prepared["execute_before"]
            or approval.get("action_preview") != public.action_preview
            or approval.get("target_kind") != STAFF_CONTACT_PREPARE_TOOL
            or approval.get("target_id") != str(approval["run_id"])
            or str(approval["run_id"]) != str(prepared["run_id"])
            or approval.get("required_role") != "store_mgr"
            or approval.get("action_risk_tier") != "R3"
            or approval.get("auth_type") != "platform_service_account"
            or approval.get("caller_actor_id") is not None
            or str(approval.get("requester_actor_id")) != str(prepared["requester_actor_id"])
            or approval.get("outbox_job_type") != "aggregate_saga"
            or approval.get("outbox_idempotency_key") != f"staff-contact-aggregate:{preparation_id}"
            or approval.get("payload_hash") != prepared["aggregate_payload_hash"]
            or approval.get("payload_ref")
            != f"aggregate-saga:sha256:{prepared['aggregate_payload_hash']}"
            or approval.get("preview_ref") != f"manager-contact:v3:sha256:{public.semantic_hash}"
        ):
            raise ManagerContractConflict(
                "staff contact approval differs from the exact preparation"
            )

    def record_grant_in_transaction(
        self, cur: Any, *, tenant_id: str, approval_id: str, run_id: str, approver_id: str
    ) -> None:
        """Approval evidence that replaces the graph resume nonce for this preparation only."""
        prepared = self._prep_for_run(cur, tenant_id, run_id)
        cur.execute(
            "INSERT INTO manager_staff_contact_grants(tenant_id,approval_request_id,"
            "preparation_id,run_id,store_id,decided_by,prepared_hash,aggregate_payload_hash) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,approval_request_id) "
            "DO NOTHING",
            (
                tenant_id,
                approval_id,
                prepared["id"],
                prepared["run_id"],
                prepared["store_id"],
                approver_id,
                prepared["prepared_hash"],
                prepared["aggregate_payload_hash"],
            ),
        )

    # -------------------------------------------------------------- dispatch side

    def lock_case_for_dispatch_in_transaction(
        self, cur: Any, *, tenant_id: str, approval_id: str
    ) -> dict[str, Any]:
        approval = self._approval(cur, tenant_id, approval_id)
        if approval is None or not self.is_native_approval(cur, tenant_id, approval):
            raise PermissionDenied("staff contact dispatch has no exact approved preparation")
        self.lock_case_for_run_in_transaction(
            cur, tenant_id=tenant_id, run_id=str(approval["run_id"])
        )
        return dict(approval)

    def validate_dispatch_in_transaction(self, cur: Any, claim: Any) -> dict[str, Any]:
        approval = self.lock_case_for_dispatch_in_transaction(
            cur, tenant_id=claim.tenant_id, approval_id=claim.approval_request_id
        )
        if approval["status"] != "approved" or approval["decided_by"] is None:
            raise PermissionDenied("staff contact dispatch requires the actual human approval")
        prepared = self._prep_for_run(cur, claim.tenant_id, str(approval["run_id"]))
        cur.execute(
            "SELECT 1 FROM manager_staff_contact_grants WHERE tenant_id=%s "
            "AND approval_request_id=%s AND preparation_id=%s AND prepared_hash=%s "
            "AND decided_by=%s",
            (
                claim.tenant_id,
                approval["id"],
                prepared["id"],
                prepared["prepared_hash"],
                approval["decided_by"],
            ),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("staff contact dispatch has no exact approval grant")
        cur.execute(
            "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=ANY(%s::text[]) AND status='active' ORDER BY id LIMIT 1 FOR SHARE",
            (claim.tenant_id, str(approval["decided_by"]), list(_APPROVER_ROLES)),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("staff contact approver's current authority is unavailable")
        self._require_envelope(approval, prepared)
        self._validate_current(cur, prepared, phase="dispatch")
        if type(claim.step_index) is not int or not 0 <= claim.step_index < len(
            prepared["aggregate_steps"]
        ):
            raise ManagerContractConflict("staff contact child index differs from its preparation")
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
            or claim.tool_name != STAFF_CONTACT_DELIVERY_TOOL
            or claim.tool_schema_hash != STAFF_CONTACT_DELIVERY_SCHEMA
            or claim.execute_before != prepared["execute_before"]
        ):
            raise ManagerContractConflict("staff contact child differs from its exact approval")
        self._bind_reviewer(
            cur,
            ProductIdentity(
                claim.tenant_id,
                str(approval["decided_by"]),
                member["role"],
                str(approval["store_id"]),
            ),
            prepared,
        )
        return dict(prepared)

    # ----------------------------------------------------------- current source

    def _validate_current(self, cur: Any, prepared: Any, *, phase: str) -> None:
        """Everything the preparation was frozen against, re-read in the caller's transaction."""
        public = parse_staff_contact_approval_payload(
            prepared["manager_contact_preview"], prepared["manager_contact_semantic_hash"]
        )
        binding = public.binding
        if (
            public.prepared_hash != prepared["prepared_hash"]
            or binding.run_id != str(prepared["run_id"])
            or binding.case_id != str(prepared["case_id"])
            or binding.case_version != prepared["case_version"]
        ):
            raise ManagerContractConflict(
                "staff contact preparation columns differ from its payload"
            )
        now = db_now(cur)
        if phase != "dispatch" and not now < public.review_expires_at:
            raise ManagerContractConflict("staff contact review expired")
        # Frozen child bindings are rebuilt, never trusted from storage.
        deliveries = staff_contact_steps(preparation_id=str(prepared["id"]), preview=public)
        frozen = canonicalize_aggregate_steps(
            run_id=str(prepared["id"]),
            approval_risk_tier="R3",
            execute_before=public.review_expires_at,
            steps=[step.to_step(public, index) for index, step in enumerate(deliveries)],
        )
        if (
            prepared["step_payloads"] != [step.to_payload(public) for step in deliveries]
            or prepared["aggregate_steps"] != aggregate_steps_payload(frozen)
            or prepared["aggregate_payload_hash"] != aggregate_payload_hash(frozen)
            or prepared["execute_before"] != public.review_expires_at
        ):
            raise ManagerContractConflict("staff contact preparation changed its child binding")
        # The Case's agent tool receipts are private to the accepting human (RLS on the acting-for
        # actor), and the production tick dispatches under a tenant-only scope. Bind the acceptor
        # BEFORE reading the receipt chain; otherwise a Case that recorded a result after the
        # preparation looks changed, and the approved contact is dead-lettered unsent.
        self._validate_acceptor(cur, prepared, binding, now=now)
        self._validate_case_and_run(cur, prepared, binding, now=now)
        self._validate_schedule(cur, prepared, binding, public, phase=phase)

    def _validate_case_and_run(
        self, cur: Any, prepared: Any, binding: Any, *, now: datetime
    ) -> None:
        tenant_id = str(prepared["tenant_id"])
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s AND store_id=%s",
            (tenant_id, prepared["case_id"], prepared["store_id"]),
        )
        case_row = cur.fetchone()
        if case_row is None:
            raise ManagerContractConflict("staff contact Case is unavailable")
        if (
            case_row["feature_id"] != "F03"
            or case_row["primary_capability_id"] != "peo01"
            or case_row["owner_kind"] != "agent"
            or case_row["lifecycle"]
            not in {"detected", "assessing", "planned", "executing", "monitoring"}
        ):
            raise ManagerContractConflict("staff contact Case is no longer agent-owned active work")
        # A Case that changed outside this Case's own non-terminal agent receipts is a different
        # state than the one the owner reviewed. Receipts are immutable agent tool evidence.
        cur.execute(
            "SELECT before_version,after_version,terminal FROM agent_manager_case_tool_receipts "
            "WHERE tenant_id=%s AND case_id=%s AND before_version>=%s ORDER BY before_version",
            (tenant_id, prepared["case_id"], prepared["case_version"]),
        )
        cursor = int(prepared["case_version"])
        for receipt in cur.fetchall():
            if receipt["terminal"] or receipt["before_version"] != cursor:
                break
            cursor = int(receipt["after_version"])
        if cursor != int(case_row["version"]):
            raise ManagerContractConflict("staff contact Case version changed after preparation")
        cur.execute(
            "SELECT status,stop_requested_at,runtime_identity FROM graph_runs "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, prepared["run_id"]),
        )
        run = cur.fetchone()
        if (
            run is None
            or run["stop_requested_at"] is not None
            or run["status"]
            in {"failed", "timed_out", "budget_exhausted", "cancelled", "cancelling"}
            or str(run["runtime_identity"].get("actor_id")) != str(prepared["requester_actor_id"])
        ):
            raise ManagerContractConflict("staff contact producer run is no longer valid")
        service = resolve_platform_service_principal_from_cursor(cur, tenant_id)
        if service.principal_id != str(prepared["requester_actor_id"]):
            raise PermissionDenied("staff contact service principal changed")

    def _validate_acceptor(self, cur: Any, prepared: Any, binding: Any, *, now: datetime) -> None:
        tenant_id = str(prepared["tenant_id"])
        cur.execute(
            "SELECT id,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "AND (role IN ('owner','hq_admin') OR store_id=%s) ORDER BY id LIMIT 1 FOR SHARE",
            (tenant_id, binding.acting_for_actor_id, binding.acting_for_role, prepared["store_id"]),
        )
        member = cur.fetchone()
        if member is None:
            raise PermissionDenied("staff contact acceptor's current membership is unavailable")
        # Source validation reads schedule data as the accepting human.
        self._access.bind_in_transaction(
            cur,
            ManagerWorkScope(tenant_id, str(prepared["store_id"])),
            ManagerRepositoryActor(
                tenant_id,
                binding.acting_for_actor_id,
                "human",
                f"membership:{member['id']}",
                member["authenticated_at"],
                0,
            ),
        )
        cur.execute(
            "SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=%s "
            "AND s.snapshot_id=%s AND s.case_id=%s AND s.store_id=%s AND s.accepted_by=%s "
            "AND s.expires_at>clock_timestamp()",
            (
                tenant_id,
                binding.accepted_snapshot_id,
                binding.case_id,
                prepared["store_id"],
                binding.acting_for_actor_id,
            ),
        )
        if cur.fetchone() is None:
            raise ManagerContractConflict("staff contact accepted source is unavailable or expired")

    def _validate_schedule(
        self, cur: Any, prepared: Any, binding: Any, public: Any, *, phase: str
    ) -> None:
        tenant_id, store_id = str(prepared["tenant_id"]), str(prepared["store_id"])
        cur.execute(
            "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (tenant_id, store_id, prepared["vacancy_id"]),
        )
        vacancy = cur.fetchone()
        if vacancy is None or vacancy["payload_hash"] != prepared["vacancy_payload_hash"]:
            raise ManagerContractConflict("staff contact preparation schedule inputs changed")
        cycle = self._lock_cycle(cur, tenant_id, store_id, vacancy)
        if (
            str(cycle["id"]) != str(prepared["cycle_id"])
            or cycle["current_draft_version"] != prepared["cycle_version"]
            or cycle["confirmed_version"] != prepared["confirmed_version"]
        ):
            raise ManagerContractConflict("staff contact preparation schedule inputs changed")
        cur.execute(
            "SELECT business_date FROM agent_manager_case_run_bindings WHERE tenant_id=%s "
            "AND run_id=%s AND case_id=%s",
            (tenant_id, prepared["run_id"], prepared["case_id"]),
        )
        bound = cur.fetchone()
        if bound is None or bound["business_date"] is None:
            raise ManagerContractConflict("staff contact reviewed date is unavailable")
        self._require_period(cur, bound["business_date"], cycle, vacancy)
        owner = ProductIdentity(
            tenant_id, binding.acting_for_actor_id, binding.acting_for_role, store_id
        )
        watermark = self._require_recipients(
            cur,
            owner,
            tuple(public.contact.recipient_ids),
            vacancy,
            str(prepared["vacancy_id"]),
            allow_replied=phase == "dispatch",
        )
        if watermark != prepared["candidate_input_watermark"]:
            raise ManagerContractConflict("staff contact preparation schedule inputs changed")


if TYPE_CHECKING:

    def _fits(driver: PostgresManagerStaffContacts) -> ManagerStaffContactPort:
        return driver


__all__ = [
    "PostgresManagerStaffContacts",
    "PreparedStaffContact",
    "StaffContactRequest",
]
