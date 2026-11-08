"""Atomic due/receipt -> service mgr01 run, bound to one current operational Case."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_agent_followup import (
    CASE_AGENT_FOLLOWUP,
    require_manager_case_for_agent,
)
from src.domain.entities.manager_agent_input_report import ManagerAgentCaseWakeupResult
from src.domain.entities.manager_agent_operational_input import receipt_query_date
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, open_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_derived_task import derived_origin_hash
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import (
    SourceEventReceipt,
    SourceReceiptStatus,
    complete_receipt,
    defer_receipt,
    is_supported_receipt_source,
    quarantine_receipt,
    source_payload_hash,
)
from src.domain.entities.wakeup_claim import link_claim_run, release_claim
from src.domain.entities.wakeup_commitment import WakeupStatus
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.interfaces.ports import ManagerAgentWakeupResult, ManagerRepositoryActor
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
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
    _decode_case,
)
from src.infrastructure.persistence.manager_source_receipts import (
    decode_source_receipt as decode_receipt,
)
from src.infrastructure.persistence.manager_source_receipts import (
    source_mismatch_in_transaction,
)
from src.infrastructure.persistence.manager_source_receipts import (
    write_source_receipt as write_receipt,
)
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction
from src.infrastructure.persistence.wakeup_claim_repository import PostgresWakeupClaims, db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_agent_followup import ManagerAgentCaseWakeupsPort


class PostgresManagerAgentCaseWakeups:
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

    def _access(self, metadata: Any, tenant_id: str) -> ConversationAccess:
        return self._sources._access.resolve(
            SimpleNamespace(
                tenant_id=tenant_id,
                actor_id=str(metadata["accepted_by"]),
                role=metadata["acting_for_role"],
                store_id=None,
            )
        )

    @staticmethod
    def _metadata(cur: Any, tenant_id: str, case_id: str) -> Any:
        cur.execute(
            "SELECT * FROM app.manager_agent_operational_target(%s,%s)", (tenant_id, case_id)
        )
        row = cur.fetchone()
        if row is None:
            row = cur.execute(
                "SELECT * FROM app.manager_native_round_target(%s,%s)", (tenant_id, case_id)
            ).fetchone()
        if row is None:
            row = cur.execute(
                "SELECT * FROM app.manager_derived_task_target(%s,%s)", (tenant_id, case_id)
            ).fetchone()
        if row is None:
            raise PermissionDenied("Case has no current retained operational target")
        return row

    @staticmethod
    def _derived_metadata(cur: Any, tenant_id: str, case_id: str) -> Any:
        return cur.execute(
            "SELECT task_id AS derived_task_id,parent_run_id,acting_for_actor_id AS accepted_by,"
            "acting_for_role,business_date,expires_at,retention_policy_ref,"
            "NULL::uuid AS snapshot_id,NULL::text AS review_hash "
            "FROM agent_manager_derived_tasks WHERE tenant_id=%s AND child_case_id=%s "
            "AND expires_at>clock_timestamp()",
            (tenant_id, case_id),
        ).fetchone()

    def ensure_due(
        self, due: DueWakeup, *, owner: str, salt_version: str
    ) -> ManagerAgentWakeupResult:
        commitment = due.commitment
        if commitment.purpose != CASE_AGENT_FOLLOWUP or commitment.store_id is None:
            raise PermissionDenied("native due input requires its followup promise")
        with tenant_transaction(self._sources._connect, commitment.tenant_id) as cur:
            metadata = self._metadata(cur, commitment.tenant_id, commitment.subject_id)
        access = self._access(metadata, commitment.tenant_id)
        with self._sources.session(access, commitment.store_id) as cur:
            if metadata.get("responsibility_id") is not None:
                # Match round admission/stop lock order: parent before child Case.
                cur.execute(
                    "SELECT responsibility_id FROM agent_manager_native_responsibilities "
                    "WHERE tenant_id=%s AND responsibility_id=%s FOR SHARE",
                    (access.tenant_id, metadata["responsibility_id"]),
                )
            case = self._locked_case(cur, access, commitment.subject_id, commitment.store_id)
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
                current != commitment
                or current.status is not WakeupStatus.ACTIVE
                or current.due_at > now
                or case.next_check_at != current.due_at
                or claimed is None
                or claimed.version != due.version
                or claimed.claim != due.claim
            ):
                raise PermissionDenied("due promise, Case projection or claim CAS changed")
            metadata = self._accepted(cur, access, case.case_id)
            derived_id = metadata.get("derived_task_id")
            round_id = metadata.get("round_id")
            source_hash = (
                derived_origin_hash(
                    task_id=str(derived_id),
                    parent_run_id=str(metadata["parent_run_id"]),
                    business_date=metadata["business_date"],
                )
                if derived_id is not None
                else source_payload_hash(
                    {
                        "commitment_id": commitment.commitment_id,
                        "due_at": commitment.due_at.astimezone(UTC).isoformat(
                            timespec="microseconds"
                        ),
                        "source_ref": commitment.source_ref,
                    }
                )
            )
            if round_id is not None:
                source_hash = self._sources._round_origin(
                    self._sources._round_source(
                        cur, {"tenant_id": access.tenant_id, "round_id": round_id}, case.case_id
                    )
                )
            source_id = round_id or derived_id
            value = self._allocate(
                cur,
                access,
                case,
                metadata,
                kind=ManagerAgentWakeupKind.RESPONSIBILITY_ROUND
                if round_id
                else ManagerAgentWakeupKind.DERIVED_TASK
                if derived_id
                else ManagerAgentWakeupKind.SCHEDULED,
                source_id=str(source_id) if source_id else commitment.commitment_id,
                occurrence_key=f"followup:{commitment.commitment_id}" if source_id else "once",
                source_hash=source_hash,
                business_date=metadata["business_date"],
                salt_version=salt_version,
            )
            now = db_now(cur)
            if value.status == "waiting":
                next_claim = release_claim(
                    due.claim,
                    owner=owner,
                    generation=due.claim.claim_generation,
                    now=now,
                    error_code="case_run_in_progress",
                )
            else:
                assert value.run_id is not None
                next_claim = link_claim_run(
                    due.claim,
                    owner=owner,
                    generation=due.claim.claim_generation,
                    now=now,
                    run_id=value.run_id,
                )
            self._claims.save_in_transaction(cur, next_claim, claimed)
            return value

    @staticmethod
    def _locked_case(cur: Any, access: ConversationAccess, case_id: str, store_id: str) -> Any:
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s AND "
            "store_id=%s FOR UPDATE",
            (access.tenant_id, case_id, store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("operational Case is unavailable")
        case = _decode_case(row)
        try:
            require_manager_case_for_agent(case, tenant_id=access.tenant_id, store_id=store_id)
        except IllegalTransition as exc:
            raise PermissionDenied("operational Case is no longer active") from exc
        return case

    @staticmethod
    def _accepted(cur: Any, access: ConversationAccess, case_id: str) -> Any:
        cur.execute(
            "SELECT s.snapshot_id,s.review_hash,s.expires_at,s.retention_policy_ref,"
            "s.payload->'reviewed_payload'->'tool_arguments'->"
            "'autonomous_declaration'->>'business_date' AS day "
            "FROM agent_accepted_intent_snapshots s JOIN agent_accepted_intent_links l "
            "ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
            "AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id "
            "WHERE s.tenant_id=%s AND s.case_id=%s AND s.accepted_by=%s "
            "AND s.expires_at>clock_timestamp() AND s.producer_kind='agent'",
            (access.tenant_id, case_id, access.actor_id),
        )
        row = cur.fetchone()
        if row is None:
            row = cur.execute(
                "SELECT o.round_id,n.accepted_by,n.acting_for_role,o.business_date,"
                "s.snapshot_id,s.review_hash,s.retention_policy_ref,"
                "LEAST(s.expires_at,n.expires_at,o.expires_at) AS expires_at "
                "FROM agent_manager_native_rounds o JOIN agent_manager_native_responsibilities n "
                "ON n.tenant_id=o.tenant_id AND n.responsibility_id=o.responsibility_id "
                "JOIN agent_accepted_intent_snapshots s ON s.tenant_id=o.tenant_id "
                "AND s.snapshot_id=o.snapshot_id WHERE o.tenant_id=%s AND o.child_case_id=%s "
                "AND n.state='active' AND n.stop_epoch=o.stop_epoch AND n.accepted_by=%s "
                "AND n.acting_for_role=%s "
                "AND LEAST(s.expires_at,n.expires_at,o.expires_at)>clock_timestamp()",
                (access.tenant_id, case_id, access.actor_id, access.role),
            ).fetchone()
            if row is not None:
                return row
            row = PostgresManagerAgentCaseWakeups._derived_metadata(cur, access.tenant_id, case_id)
            if (
                row is None
                or str(row["accepted_by"]) != access.actor_id
                or row["acting_for_role"] != access.role
            ):
                raise PermissionDenied("retained operational witness is unavailable")
            return row
        # Dates are query conditions from the exact reviewed declaration, not deadlines.
        raw = row.pop("day")
        row["business_date"] = date.fromisoformat(raw) if raw else None
        return row

    def _allocate(
        self,
        cur: Any,
        access: ConversationAccess,
        case: Any,
        metadata: Any,
        *,
        kind: ManagerAgentWakeupKind,
        source_id: str,
        source_hash: str,
        business_date: date | None,
        salt_version: str,
        occurrence_key: str | None = None,
        grant_alert_id: str | None = None,
    ) -> ManagerAgentWakeupResult:
        require_runtime_capability("mgr01", staged_admission=self._runs._staged_admission)
        now = db_now(cur)
        digest = source_payload_hash(
            {
                "case_id": case.case_id,
                "snapshot_id": str(metadata["snapshot_id"]) if metadata["snapshot_id"] else None,
                "review_hash": metadata["review_hash"],
                "source_hash": source_hash,
                "business_date": business_date.isoformat() if business_date else None,
            }
        )
        wake = ManagerAgentWakeup(
            access.tenant_id,
            kind,
            source_id,
            access.actor_id,
            access.role,
            case.store_id,
            digest,
            now,
            min(now + timedelta(seconds=self._sources._input_ttl_seconds), metadata["expires_at"]),
            subject_id=case.case_id,
            occurrence_key=occurrence_key,
        )
        cur.execute(
            "SELECT w.* FROM agent_manager_wakeups w WHERE tenant_id=%s AND idempotency_key=%s",
            (access.tenant_id, wake.idempotency_key),
        )
        existing = cur.fetchone()
        if existing is not None:
            old = self._sources_wakeup(existing)
            if replace(wake, prepared_at=old.prepared_at, expires_at=old.expires_at) != old:
                raise PermissionDenied("operational replay changed its frozen source")
            return ManagerAgentCaseWakeupResult("existing", old.run_id, old, case.case_id)
        cur.execute(
            "SELECT r.run_id FROM agent_manager_case_run_bindings b JOIN graph_runs r "
            "ON r.tenant_id=b.tenant_id AND r.run_id=b.run_id WHERE b.tenant_id=%s AND "
            "b.case_id=%s "
            "AND NOT (r.status=ANY(%s)) LIMIT 1",
            (access.tenant_id, case.case_id, [value.value for value in TERMINAL_STATES]),
        )
        if cur.fetchone() is not None:
            return ManagerAgentCaseWakeupResult("waiting", subject_id=case.case_id)
        principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        created = self._runs._create_live_from_cursor(
            cur,
            tenant_id=access.tenant_id,
            run_id=wake.run_id,
            store_id=case.store_id,
            actor_id=principal.principal_id,
            actor_role="platform_service_account",
            session_id=f"manager-case:{case.case_id}",
            event_id=f"manager-{kind.value}:{source_id}",
            capability="mgr01",
            idempotency_key=wake.idempotency_key,
            salt_version=salt_version,
            auth_type="platform_service_account",
            caller_actor_id=access.actor_id,
            authority_context=self._sources.authority(wake, principal, case.version, business_date),
        )
        cur.execute(
            "INSERT INTO agent_manager_wakeups(tenant_id,kind,source_id,subject_id,occurrence_key,"
            "store_id,acting_for_actor_id,acting_for_role,source_sha256,prepared_at,expires_at,"
            "idempotency_key,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                kind.value,
                source_id,
                case.case_id,
                occurrence_key,
                case.store_id,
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
            "accepted_snapshot_id,grant_alert_id,frozen_case_version,business_date,"
            "source_payload_sha256,retention_policy_ref,expires_at,derived_task_id,"
            "derived_occurrence_key,round_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.run_id,
                case.case_id,
                case.store_id,
                None if metadata.get("round_id") else metadata["snapshot_id"],
                grant_alert_id,
                case.version,
                business_date,
                source_hash,
                metadata["retention_policy_ref"],
                wake.expires_at,
                metadata.get("derived_task_id"),
                occurrence_key if metadata.get("derived_task_id") else None,
                metadata.get("round_id"),
            ),
        )
        if db_now(cur) >= wake.expires_at:
            raise PermissionDenied("operational retention expired during run admission")
        return ManagerAgentCaseWakeupResult(
            "created" if created.created else "existing", wake.run_id, wake, case.case_id
        )

    @staticmethod
    def _sources_wakeup(row: Any) -> ManagerAgentWakeup:
        from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups

        return PostgresManagerAgentWakeups._wakeup(row)

    def ensure_source(
        self, receipt: SourceEventReceipt, *, owner: str, salt_version: str
    ) -> tuple[ManagerAgentWakeupResult, ...]:
        with tenant_transaction(self._sources._connect, receipt.tenant_id) as cur:
            # Source support/mismatch precedes target lookup, including direct port calls.
            mismatch = (
                "unsupported_source"
                if not is_supported_receipt_source(receipt.source)
                else source_mismatch_in_transaction(cur, receipt)
            )
            if mismatch is not None:
                self._close_receipt(cur, receipt, owner, error=mismatch)
                return ()
            # Verify the automatic actor before fallback can create a Case/event.
            principal = resolve_platform_service_principal_from_cursor(cur, receipt.tenant_id)
            actor = ManagerRepositoryActor(
                receipt.tenant_id,
                principal.principal_id,
                "service",
                f"proactive-credential:{principal.credential_version}",
                db_now(cur),
                principal.revocation_epoch,
            )
            cur.execute(
                "SELECT * FROM app.manager_agent_receipt_targets(%s,%s)",
                (receipt.tenant_id, receipt.receipt_id),
            )
            targets = cur.fetchall()
            if not targets and receipt.source == "grant.deadline_alerts":
                target = self._deadline_fallback(cur, receipt, actor=actor)
                targets = [target] if target else []
            self._sources._metadata.bind_in_transaction(
                cur, ManagerWorkScope(receipt.tenant_id, receipt.store_id), actor
            )
            # A Case lock prefix for ALL targets prevents cross-target/receipt deadlocks.
            cur.execute(
                "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=ANY(%s::uuid[]) "
                "AND store_id=%s ORDER BY case_id FOR UPDATE",
                (receipt.tenant_id, [str(t["case_id"]) for t in targets], receipt.store_id),
            )
            cases = {str(row["case_id"]): _decode_case(row) for row in cur.fetchall()}
            cur.execute(
                "SELECT * FROM agent_source_event_receipts WHERE tenant_id=%s AND "
                "receipt_id=%s FOR UPDATE",
                (receipt.tenant_id, receipt.receipt_id),
            )
            row = cur.fetchone()
            if row is None or decode_receipt(row) != receipt or receipt.lease_owner != owner:
                raise PermissionDenied("source receipt lease/CAS changed")
            values = []
            for target in targets:
                if target["owner_kind"] != "agent" or target["lifecycle"] not in {
                    "detected",
                    "assessing",
                    "planned",
                    "executing",
                    "monitoring",
                }:
                    continue
                access = self._access(target, receipt.tenant_id)
                bind_operational_actor(cur, access, receipt.store_id, self._sources._metadata)
                if source_mismatch_in_transaction(cur, receipt) is not None:
                    raise PermissionDenied("canonical source changed under Case lock")
                case = cases.get(str(target["case_id"]))
                if case is None:
                    raise PermissionDenied("receipt target disappeared")
                require_manager_case_for_agent(
                    case, tenant_id=receipt.tenant_id, store_id=receipt.store_id
                )
                if target.get("grant_alert_id") is not None:
                    metadata = {
                        "snapshot_id": None,
                        "review_hash": None,
                        "expires_at": target["expires_at"],
                        "retention_policy_ref": target["retention_policy_ref"],
                    }
                else:
                    metadata = self._accepted(cur, access, case.case_id)
                query_date = receipt_query_date(
                    case.feature_id, metadata.get("business_date"), receipt.business_date
                )
                values.append(
                    self._allocate(
                        cur,
                        access,
                        case,
                        metadata,
                        kind=ManagerAgentWakeupKind.SOURCE_RECEIPT,
                        source_id=receipt.receipt_id,
                        source_hash=receipt.payload_hash,
                        business_date=query_date,
                        salt_version=salt_version,
                        grant_alert_id=target.get("grant_alert_id"),
                    )
                )
            self._close_receipt(
                cur, receipt, owner, waiting=any(v.status == "waiting" for v in values)
            )
            return tuple(values)

    def _deadline_fallback(
        self, cur: Any, receipt: SourceEventReceipt, *, actor: ManagerRepositoryActor
    ) -> Any:
        cur.execute(
            "SELECT * FROM app.manager_agent_deadline_owner(%s,%s)",
            (receipt.tenant_id, receipt.store_id),
        )
        owner = cur.fetchone()
        if owner is None:
            return None  # The already committed plain alert remains visible.
        access = self._access(owner, receipt.tenant_id)
        bind_operational_actor(cur, access, receipt.store_id, self._sources._metadata)
        cur.execute(
            "SELECT * FROM agent_manager_deadline_sources WHERE tenant_id=%s AND source_id=%s "
            "AND store_id=%s AND expires_at>clock_timestamp()",
            (receipt.tenant_id, receipt.source_row_id, receipt.store_id),
        )
        deadline = cur.fetchone()
        if deadline is None:
            raise PermissionDenied("deadline source retention expired")
        # The alert key serializes creation even before the Case exists.
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"manager-deadline:{receipt.tenant_id}:{receipt.source_row_id}",),
        )
        now, source_id = db_now(cur), receipt.source_row_id
        case_id = str(
            uuid5(NAMESPACE_URL, f"store-os:deadline-case:{receipt.tenant_id}:{source_id}")
        )
        ref = f"grant-deadline:{source_id}"
        # The owner is a current acting_for target; the service performs creation.
        self._sources._metadata.bind_in_transaction(
            cur, ManagerWorkScope(receipt.tenant_id, receipt.store_id), actor
        )
        change = open_manager_case(
            case_id=case_id,
            tenant_id=receipt.tenant_id,
            store_id=receipt.store_id,
            kind=ManagerCaseKind.TASK,
            feature_id="F06",
            primary_capability_id="mgr01",
            contributing_capability_refs=(),
            source_type="grant_deadline",
            source_ref=ref,
            source_fingerprint=source_payload_hash({"deadline_source": source_id}),
            goal_ref=f"goal:grant-deadline:{source_id}",
            title="지원사업 마감 확인",
            severity=CaseSeverity.ATTENTION,
            user_attention=UserAttention.DIGEST,
            next_user_action=None,
            owner_kind=CaseOwnerKind.AGENT,
            owner_ref="agent:manager",
            due_at=None,
            next_check_at=None,
            confidence=0.0,
            confidence_basis="exact-deadline-source:readiness-unknown",
            freshness=CaseFreshness(
                now, ref, min(now + timedelta(hours=1), deadline["expires_at"])
            ),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            effect_capability=EffectCapability.READ_ONLY,
            canonical_refs=(f"grant:{deadline['grant_id']}",),
            run_refs=(),
            approval_refs=(),
            outbox_refs=(),
            receipt_refs=(f"source-receipt:{receipt.receipt_id}",),
            evidence_refs=(ref,),
            opened_at=now,
            event_id=str(
                uuid5(
                    NAMESPACE_URL, f"store-os:deadline-case-event:{receipt.tenant_id}:{source_id}"
                )
            ),
            idempotency_key=f"deadline-case:{source_id}",
            actor_type="platform_service_account",
            actor_ref=actor.principal_id,
        )
        scope = SimpleNamespace(tenant_id=receipt.tenant_id)
        case = PostgresManagerCaseRepository(self._sources._connect).create_in_transaction(
            cur, change, scope, store_id=receipt.store_id
        )
        return {
            "case_id": case.case_id,
            "accepted_by": access.actor_id,
            "acting_for_role": access.role,
            "owner_kind": case.owner_kind.value,
            "lifecycle": case.lifecycle.value,
            "grant_alert_id": source_id,
            "expires_at": deadline["expires_at"],
            "retention_policy_ref": deadline["retention_policy_ref"],
        }

    @staticmethod
    def _close_receipt(
        cur: Any,
        receipt: SourceEventReceipt,
        owner: str,
        *,
        waiting: bool = False,
        error: str | None = None,
    ) -> None:
        cur.execute(
            "SELECT * FROM agent_source_event_receipts WHERE tenant_id=%s AND "
            "receipt_id=%s FOR UPDATE",
            (receipt.tenant_id, receipt.receipt_id),
        )
        row = cur.fetchone()
        if row is None or decode_receipt(row) != receipt:
            raise PermissionDenied("source receipt changed before completion")
        now = db_now(cur)
        if (
            receipt.status is not SourceReceiptStatus.PROCESSING
            or receipt.lease_owner != owner
            or receipt.lease_until is None
            or receipt.lease_until <= now
        ):
            raise PermissionDenied("source receipt worker lease expired")
        if error:
            next_receipt = quarantine_receipt(receipt, error_code=error)
        elif waiting:
            next_receipt = defer_receipt(
                receipt,
                owner=owner,
                generation=receipt.claim_generation,
                now=now,
                retry_after=timedelta(seconds=30),
                reason_code="case_run_in_progress",
            )
        else:
            next_receipt = complete_receipt(
                receipt,
                owner=owner,
                generation=receipt.claim_generation,
                now=now,
                outcome="native_runs_admitted",
            )
        write_receipt(cur, next_receipt, receipt)


if TYPE_CHECKING:

    def _case_wakeups_conformance(
        adapter: PostgresManagerAgentCaseWakeups,
    ) -> ManagerAgentCaseWakeupsPort:
        return adapter
