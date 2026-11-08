"""Due repeating promise -> one round Case, one witness, one scoped service run.

PLAN_70 Phase 7.2. Everything below happens in the original acceptor's own transaction:
parent (exclusive) -> claimed promise and claim -> new child Case -> immutable round witness ->
service run, wake and binding -> claim link -> next promise (or consume) -> parent activity version.
A stop that committed first leaves the parent stopped, so no Case, witness or run is created.
The old PLAN68 round stack (frozen plan, signed decision, round consumer) is not involved.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, open_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_native_responsibility import (
    NativeResponsibility,
    NativeResponsibilityRound,
    NativeResponsibilityState,
    admit_native_round,
    plan_native_round,
)
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.entities.wakeup_claim import complete_claim, link_claim_run, release_claim
from src.domain.entities.wakeup_commitment import (
    RESPONSIBILITY_ROUND,
    WakeupStatus,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.interfaces.ports.manager_native_responsibility import NativeRoundResult
from src.domain.interfaces.ports.manager_wakeups import DueWakeup
from src.domain.services.capability_catalog import require_runtime_capability
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_interaction import initialize_child_task_interaction
from src.infrastructure.persistence.manager_native_responsibilities import (
    PARENT_COLUMNS,
    decode_native_responsibility,
)
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction
from src.infrastructure.persistence.wakeup_claim_repository import PostgresWakeupClaims, db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_native_responsibility import ManagerNativeRoundsPort


class PostgresManagerNativeRounds:
    def __init__(
        self,
        sources: PostgresManagerAgentOperationalSources,
        runs: PostgresAgentRunFactory,
        *,
        claims: PostgresWakeupClaims | None = None,
        ledger: PostgresWakeupLedger | None = None,
    ) -> None:
        self._sources, self._runs = sources, runs
        self._claims = claims or PostgresWakeupClaims()
        self._ledger = ledger or PostgresWakeupLedger(sources._connect)
        self._cases = PostgresManagerCaseRepository(sources._connect)

    def _access(self, tenant_id: str, responsibility_id: str) -> ConversationAccess:
        """Worker metadata names the acceptor; the current membership is resolved again."""
        with tenant_transaction(self._sources._connect, tenant_id) as cur:
            cur.execute(
                "SELECT * FROM app.native_responsibility_target(%s,%s)",
                (tenant_id, responsibility_id),
            )
            row = cur.fetchone()
        if row is None:
            raise PermissionDenied("responsibility has no current active acceptor")
        return self._sources._access.resolve(
            SimpleNamespace(
                tenant_id=tenant_id,
                actor_id=str(row["accepted_by"]),
                role=row["acting_for_role"],
                store_id=None,
            )
        )

    def ensure_due(self, due: DueWakeup, *, owner: str, salt_version: str) -> NativeRoundResult:
        commitment = due.commitment
        if (
            commitment.purpose != RESPONSIBILITY_ROUND
            or commitment.subject_kind is not WakeupSubjectKind.RESPONSIBILITY
            or commitment.store_id is None
        ):
            raise PermissionDenied("native round input requires its responsibility promise")
        access = self._access(commitment.tenant_id, commitment.subject_id)
        with self._sources.session(access, commitment.store_id) as cur:
            # 1. parent (exclusive): a stop and a round never both win the same observed head.
            cur.execute(
                f"SELECT {PARENT_COLUMNS} FROM agent_manager_native_responsibilities "
                "WHERE tenant_id=%s AND responsibility_id=%s FOR UPDATE",
                (commitment.tenant_id, commitment.subject_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("responsibility parent is unavailable")
            parent = decode_native_responsibility(row)
            if (
                parent.store_id != commitment.store_id
                or parent.accepted_by != access.actor_id
                or parent.acting_for_role != access.role
            ):
                raise PermissionDenied("responsibility acceptor or store changed")
            # 2. promise and claim.
            current = self._ledger.get_in_transaction(
                cur, commitment.tenant_id, commitment.commitment_id, lock=True
            )
            cur.execute(
                "SELECT commitment_id FROM agent_wakeup_claims WHERE tenant_id=%s "
                "AND commitment_id=%s FOR UPDATE",
                (commitment.tenant_id, commitment.commitment_id),
            )
            claimed = self._claims.get_in_transaction(
                cur, commitment.tenant_id, commitment.commitment_id
            )
            now = db_now(cur)
            if (
                parent.state is NativeResponsibilityState.STOPPED
                and current is not None
                and current.commitment_id == commitment.commitment_id
                and current.status is WakeupStatus.CANCELLED
                and current.reason_code == "responsibility_stopped"
                and claimed is not None
                and claimed.version == due.version
                and claimed.claim == due.claim
            ):
                # The stop won the parent lock first and already cancelled this very promise.
                return self._close_without_round(cur, parent, current, claimed, due, owner, now)
            if (
                current != commitment
                or current.status is not WakeupStatus.ACTIVE
                or current.due_at > now
                or claimed is None
                or claimed.version != due.version
                or claimed.claim != due.claim
            ):
                raise PermissionDenied("due promise or claim CAS changed")
            planned = plan_native_round(parent, now=now)
            if planned is None:
                return self._close_without_round(cur, parent, current, claimed, due, owner, now)
            return self._open_round(
                cur, access, parent, planned, current, claimed, due, owner, salt_version, now
            )

    def _close_without_round(
        self,
        cur: Any,
        parent: NativeResponsibility,
        current: Any,
        claimed: Any,
        due: DueWakeup,
        owner: str,
        now: datetime,
    ) -> NativeRoundResult:
        """A wake after the reviewed window (or a stop) consumes its promise and opens nothing."""
        if parent.state is NativeResponsibilityState.ACTIVE:
            self._ledger.consume_in_transaction(cur, current, now=now)
        released = release_claim(
            due.claim,
            owner=owner,
            generation=due.claim.claim_generation,
            now=now,
            error_code="round_window_ended"
            if parent.state is NativeResponsibilityState.ACTIVE
            else "responsibility_stopped",
        )
        self._claims.save_in_transaction(cur, released, claimed)
        return NativeRoundResult("closed", responsibility_id=parent.responsibility_id)

    def _open_round(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        parent: NativeResponsibility,
        planned: NativeResponsibilityRound,
        current: Any,
        claimed: Any,
        due: DueWakeup,
        owner: str,
        salt_version: str,
        now: datetime,
    ) -> NativeRoundResult:
        require_runtime_capability("mgr01", staged_admission=self._runs._staged_admission)
        cur.execute(
            "SELECT review_hash,retention_policy_ref FROM agent_accepted_intent_snapshots "
            "WHERE tenant_id=%s AND snapshot_id=%s AND accepted_by=%s",
            (parent.tenant_id, parent.snapshot_id, access.actor_id),
        )
        snapshot = cur.fetchone()
        cur.execute(
            "SELECT feature_id,primary_capability_id,goal_ref FROM manager_cases "
            "WHERE tenant_id=%s AND case_id=%s AND store_id=%s",
            (parent.tenant_id, parent.origin_case_id, parent.store_id),
        )
        origin = cur.fetchone()
        if snapshot is None or origin is None:
            raise PermissionDenied("responsibility acceptance or origin Case is unavailable")
        principal = resolve_platform_service_principal_from_cursor(cur, parent.tenant_id)
        child = self._create_child(cur, access, parent, planned, origin, principal, now)
        next_commitment_id = planned.next_commitment_id
        cur.execute(
            "INSERT INTO agent_manager_native_rounds(tenant_id,round_id,responsibility_id,"
            "snapshot_id,store_id,stop_epoch,ordinal,slot_at,business_date,child_case_id,"
            "commitment_id,next_commitment_id,admitted_version,acting_for_actor_id,"
            "acting_for_role,created_at,expires_at) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                parent.tenant_id,
                planned.round_id,
                parent.responsibility_id,
                parent.snapshot_id,
                parent.store_id,
                planned.stop_epoch,
                planned.ordinal,
                planned.slot_at,
                planned.business_date,
                child.case_id,
                current.commitment_id,
                next_commitment_id,
                parent.version + 1,
                access.actor_id,
                access.role,
                now,
                parent.expires_at,
            ),
        )
        initialize_child_task_interaction(
            cur,
            access,
            store_id=parent.store_id,
            parent_case_id=parent.origin_case_id,
            child_case_id=child.case_id,
            expires_at=parent.expires_at,
        )
        origin_hash = source_payload_hash(
            {
                "commitment_id": current.commitment_id,
                "ordinal": planned.ordinal,
                "round_id": planned.round_id,
                "snapshot_id": parent.snapshot_id,
                "stop_epoch": planned.stop_epoch,
            }
        )
        digest = source_payload_hash(
            {
                "case_id": child.case_id,
                "snapshot_id": parent.snapshot_id,
                "review_hash": snapshot["review_hash"],
                "source_hash": origin_hash,
                "business_date": planned.business_date.isoformat(),
            }
        )
        wake = ManagerAgentWakeup(
            access.tenant_id,
            ManagerAgentWakeupKind.RESPONSIBILITY_ROUND,
            planned.round_id,
            access.actor_id,
            access.role,
            parent.store_id,
            digest,
            now,
            min(now + timedelta(seconds=self._sources._input_ttl_seconds), parent.expires_at),
            subject_id=child.case_id,
            occurrence_key=f"r{planned.ordinal}",
        )
        created = self._runs._create_live_from_cursor(
            cur,
            tenant_id=access.tenant_id,
            run_id=wake.run_id,
            store_id=parent.store_id,
            actor_id=principal.principal_id,
            actor_role="platform_service_account",
            session_id=f"manager-case:{child.case_id}",
            event_id=f"manager-responsibility_round:{planned.round_id}",
            capability="mgr01",
            idempotency_key=wake.idempotency_key,
            salt_version=salt_version,
            auth_type="platform_service_account",
            caller_actor_id=access.actor_id,
            authority_context=self._sources.authority(
                wake, principal, child.version, planned.business_date
            ),
        )
        cur.execute(
            "INSERT INTO agent_manager_wakeups(tenant_id,kind,source_id,subject_id,occurrence_key,"
            "store_id,acting_for_actor_id,acting_for_role,source_sha256,prepared_at,expires_at,"
            "idempotency_key,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.kind.value,
                wake.source_id,
                child.case_id,
                wake.occurrence_key,
                parent.store_id,
                access.actor_id,
                access.role,
                digest,
                wake.prepared_at,
                wake.expires_at,
                wake.idempotency_key,
                wake.run_id,
            ),
        )
        cur.execute(
            "INSERT INTO agent_manager_case_run_bindings(tenant_id,run_id,case_id,store_id,"
            "round_id,frozen_case_version,business_date,source_payload_sha256,"
            "retention_policy_ref,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.run_id,
                child.case_id,
                parent.store_id,
                planned.round_id,
                child.version,
                planned.business_date,
                origin_hash,
                snapshot["retention_policy_ref"],
                wake.expires_at,
            ),
        )
        linked = self._claims.save_in_transaction(
            cur,
            link_claim_run(
                due.claim,
                owner=owner,
                generation=due.claim.claim_generation,
                now=now,
                run_id=wake.run_id,
            ),
            claimed,
        )
        self._claims.save_in_transaction(
            cur, complete_claim(linked.claim, run_id=wake.run_id), linked
        )
        if next_commitment_id is None:
            self._ledger.consume_in_transaction(cur, current, now=now)
        else:
            self._ledger._apply(
                cur,
                schedule_wakeup(
                    current=current,
                    tenant_id=parent.tenant_id,
                    commitment_id=next_commitment_id,
                    subject_kind=WakeupSubjectKind.RESPONSIBILITY,
                    subject_id=parent.responsibility_id,
                    store_id=parent.store_id,
                    purpose=RESPONSIBILITY_ROUND,
                    due_at=planned.next_due_at,  # type: ignore[arg-type]
                    recurrence_seconds=parent.schedule.recurrence_seconds,
                    source_ref=planned.next_source_ref or "",
                    reason_code="native_responsibility_round_opened",
                    created_by=access.actor_id,
                    now=now,
                ),
            )
        advanced = admit_native_round(parent)
        cur.execute(
            "UPDATE agent_manager_native_responsibilities SET version=%s,updated_at=%s "
            "WHERE tenant_id=%s AND responsibility_id=%s AND version=%s AND state='active'",
            (advanced.version, now, parent.tenant_id, parent.responsibility_id, parent.version),
        )
        if cur.rowcount != 1:
            raise PermissionDenied("responsibility head changed while opening its round")
        if db_now(cur) >= wake.expires_at:
            raise PermissionDenied("round retention expired during run admission")
        return NativeRoundResult(
            "created" if created.created else "existing",
            run_id=wake.run_id,
            round_id=planned.round_id,
            child_case_id=child.case_id,
            responsibility_id=parent.responsibility_id,
        )

    def _create_child(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        parent: NativeResponsibility,
        planned: NativeResponsibilityRound,
        origin: Any,
        principal: Any,
        now: datetime,
    ) -> Any:
        """A new agent-owned, read-only Case per round; the origin acceptance Case stays as is."""
        key = planned.key
        change = open_manager_case(
            case_id=planned.case_id,
            tenant_id=parent.tenant_id,
            store_id=parent.store_id,
            kind=ManagerCaseKind.TASK,
            feature_id=origin["feature_id"],
            primary_capability_id=origin["primary_capability_id"],
            contributing_capability_refs=(),
            source_type="manager_native_round",
            source_ref=key,
            source_fingerprint=source_payload_hash({"round": key}),
            goal_ref=origin["goal_ref"],
            title="맡긴 반복 업무",
            severity=CaseSeverity.INFO,
            user_attention=UserAttention.NONE,
            next_user_action=None,
            owner_kind=CaseOwnerKind.AGENT,
            owner_ref="manager",
            due_at=None,
            next_check_at=None,
            confidence=1.0,
            confidence_basis="human_reviewed_recurring_declaration",
            freshness=CaseFreshness(now, key, parent.expires_at),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            effect_capability=EffectCapability.READ_ONLY,
            canonical_refs=(origin["goal_ref"],),
            run_refs=(),
            approval_refs=(),
            outbox_refs=(),
            receipt_refs=(),
            evidence_refs=(key, f"native-responsibility:{parent.responsibility_id}"),
            opened_at=now,
            event_id=planned.round_id,
            idempotency_key=key,
            actor_type="platform_service_account",
            actor_ref=principal.principal_id,
        )
        service = ManagerRepositoryActor(
            parent.tenant_id,
            principal.principal_id,
            "service",
            f"proactive-credential:{principal.credential_version}",
            now,
            principal.revocation_epoch,
        )
        # The service creates the Case; the acceptor's binding is restored for everything else.
        self._sources._metadata.bind_in_transaction(
            cur, ManagerWorkScope(parent.tenant_id, parent.store_id), service
        )
        created = self._cases.create_in_transaction(
            cur,
            change,
            SimpleNamespace(tenant_id=parent.tenant_id),
            store_id=parent.store_id,
        )
        bind_operational_actor(cur, access, parent.store_id, self._sources._metadata)
        return created


if TYPE_CHECKING:

    def _rounds_conformance(adapter: PostgresManagerNativeRounds) -> ManagerNativeRoundsPort:
        return adapter
