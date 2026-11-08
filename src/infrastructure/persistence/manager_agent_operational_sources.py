"""Current operational authority without reading a private conversation/message."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from psycopg.rows import dict_row

from src.domain.entities.manager_agent_attestation import ManagerAgentHumanAttestation
from src.domain.entities.manager_agent_operational_input import (
    ManagerAgentCaseVersionReceipt,
    ManagerAgentDerivedSource,
    ManagerAgentMorningSource,
    ManagerAgentOperationalSource,
    ManagerAgentRoundSource,
    require_owned_case_version,
)
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeupKind
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_derived_task import derived_origin_hash, derived_source_ref
from src.domain.entities.manager_morning_check import morning_source_ref
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import (
    MANAGER_COMPLETION_CONFIRMATION_SOURCE,
    source_payload_hash,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerConversationAccessPort,
    ManagerRepositoryActor,
    RunContext,
)
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_case_repository import _decode_case
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.manager_source_receipts import (
    decode_source_receipt,
    source_mismatch_in_transaction,
)
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_agent_operational_sources import (
        ManagerAgentOperationalSourcesPort,
    )


def bind_operational_actor(
    cur: Any, access: ConversationAccess, store_id: str, metadata: PostgresManagerRepositoryAccess
) -> None:
    """Use the canonical metadata binding and current matching store membership."""
    cur.execute(
        "SELECT id::text FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
        "AND role=%s AND status='active' "
        "AND (role IN ('owner','hq_admin') OR store_id=%s) "
        "ORDER BY id LIMIT 1 FOR SHARE",
        (access.tenant_id, access.actor_id, access.role, store_id),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("operational acceptor has no current store membership")
    actor = ManagerRepositoryActor(
        access.tenant_id, access.actor_id, "human", f"membership:{row['id']}", db_now(cur), 0
    )
    metadata.bind_in_transaction(cur, ManagerWorkScope(access.tenant_id, store_id), actor)


class PostgresManagerAgentOperationalSources:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        access_resolver: ManagerConversationAccessPort,
        input_ttl_seconds: int = 300,
    ) -> None:
        if type(input_ttl_seconds) is not int or not 30 <= input_ttl_seconds <= 3600:
            raise InvalidValue("operational input TTL must be between 30 and 3600 seconds")
        self._connect, self._access = conn_factory, access_resolver
        self._input_ttl_seconds = input_ttl_seconds
        self._metadata = PostgresManagerRepositoryAccess(conn_factory)

    @contextmanager
    def session(self, access: ConversationAccess, store_id: str) -> Iterator[Any]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                bind_operational_actor(cur, access, store_id, self._metadata)
                yield cur

    def resolve_access(self, context: RunContext) -> ConversationAccess:
        identity, authority = context.identity, context.identity.authority_context
        if (
            context.capability != "mgr01"
            or context.workflow is not None
            or identity.store_id is None
            or authority.get("manager_stage") != "agent"
            or authority.get("manager_wakeup_kind")
            not in {
                "scheduled",
                "source_receipt",
                "responsibility_round",
                "morning_check",
                "derived_task",
            }
        ):
            raise PermissionDenied("operational authority requires its autonomous scoped run")
        actor, role = authority.get("acting_for_actor_id"), authority.get("acting_for_role")
        if not isinstance(actor, str) or not isinstance(role, str):
            raise PermissionDenied("operational acting_for identity is unavailable")
        return self._access.resolve(
            SimpleNamespace(tenant_id=identity.tenant_id, actor_id=actor, role=role, store_id=None)
        )

    @staticmethod
    def authority(
        value: Any, principal: Any, frozen_case_version: int, business_date: date | None
    ) -> dict[str, str | int]:
        authority = {
            "manager_stage": "agent",
            "manager_instruction_ref": "manager.agent.v1",
            "manager_wakeup_kind": value.kind.value,
            "manager_case_id": value.subject_id,
            "manager_source_id": value.source_id,
            "manager_case_version": frozen_case_version,
            "manager_input_sha256": value.source_sha256,
            "manager_input_prepared_at": value.prepared_at.isoformat(),
            "manager_input_expires_at": value.expires_at.isoformat(),
            "acting_for_actor_id": value.acting_for_actor_id,
            "acting_for_role": value.acting_for_role,
            "service_credential_version": principal.credential_version,
            "service_revocation_epoch": principal.revocation_epoch,
        }
        if business_date is not None:
            authority["manager_business_date"] = business_date.isoformat()
        return authority

    def lock_round_parent_in_transaction(
        self, cur: Any, access: ConversationAccess, context: RunContext
    ) -> None:
        """Lock order is parent first: a round run takes its parent before any child Case.

        A responsibility stop takes the parent exclusively and then the child Cases, so a tool
        that took the Case first and the parent second could deadlock with it.
        """
        authority = context.identity.authority_context
        kind = authority.get("manager_wakeup_kind")
        if kind not in {"responsibility_round", "morning_check"}:
            return
        if context.identity.store_id is None:
            raise PermissionDenied("round run requires its actual store")
        bind_operational_actor(cur, access, context.identity.store_id, self._metadata)
        if kind == "morning_check":
            # The store's morning setting is this run's parent: shared here, exclusive when an
            # owner turns it off, and always taken before the child Case.
            cur.execute(
                "SELECT s.setting_id FROM agent_manager_morning_settings s "
                "JOIN agent_manager_morning_days d ON d.tenant_id=s.tenant_id "
                "AND d.setting_id=s.setting_id WHERE d.tenant_id=%s AND d.day_id=%s FOR SHARE OF s",
                (context.identity.tenant_id, authority.get("manager_source_id")),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("morning run has no readable store setting")
            return
        cur.execute(
            "SELECT n.responsibility_id FROM agent_manager_native_responsibilities n "
            "JOIN agent_manager_native_rounds o ON o.tenant_id=n.tenant_id "
            "AND o.responsibility_id=n.responsibility_id "
            "WHERE o.tenant_id=%s AND o.round_id=%s FOR SHARE OF n",
            (context.identity.tenant_id, authority.get("manager_source_id")),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("round run has no readable parent responsibility")

    def validate_in_transaction(
        self,
        cur: Any,
        access: ConversationAccess,
        context: RunContext,
        *,
        case_id: str,
        lock: bool = False,
    ) -> ManagerAgentOperationalSource:
        return self._validate(cur, access, context, case_id=case_id, lock=lock)

    def validate_for_finalize_in_transaction(
        self,
        cur: Any,
        access: ConversationAccess,
        context: RunContext,
        *,
        case_id: str,
        lock: bool = False,
    ) -> ManagerAgentOperationalSource:
        return self._validate(cur, access, context, case_id=case_id, lock=lock, finalize_only=True)

    def _validate(
        self,
        cur: Any,
        access: ConversationAccess,
        context: RunContext,
        *,
        case_id: str,
        lock: bool = False,
        finalize_only: bool = False,
    ) -> ManagerAgentOperationalSource:
        identity = context.identity
        if (
            identity.authority_context.get("manager_case_id") != case_id
            or identity.store_id is None
        ):
            raise PermissionDenied("run cannot choose another operational Case")
        bind_operational_actor(cur, access, identity.store_id, self._metadata)
        self.lock_round_parent_in_transaction(cur, access, context)
        # All writers/control take Case before source/receipt/run locks (a round's parent
        # comes first). This lock serializes stop with admission and each runtime mutation.
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s AND store_id=%s"
            + (" FOR UPDATE" if lock else ""),
            (identity.tenant_id, case_id, identity.store_id),
        )
        case_row = cur.fetchone()
        if case_row is None:
            raise PermissionDenied("current operational Case is unavailable")
        case = _decode_case(case_row)
        cur.execute(
            "SELECT w.*,b.accepted_snapshot_id,b.grant_alert_id,b.round_id,b.morning_day_id,"
            "b.derived_task_id,b.frozen_case_version,"
            "b.business_date,b.retention_policy_ref,b.source_payload_sha256 "
            "FROM agent_manager_wakeups w "
            "JOIN agent_manager_case_run_bindings b ON b.tenant_id=w.tenant_id AND "
            "b.run_id=w.run_id "
            "WHERE w.tenant_id=%s AND w.run_id=%s AND b.case_id=%s",
            (identity.tenant_id, identity.run_id, case_id),
        )
        binding = cur.fetchone()
        if binding is None:
            raise PermissionDenied("operational run has no exact source/Case binding")
        wake = PostgresManagerAgentWakeups._wakeup(binding)
        if wake.kind is ManagerAgentWakeupKind.MESSAGE:
            raise PermissionDenied("operational guard cannot restore a message wake")
        round_source: ManagerAgentRoundSource | None = None
        morning_source: ManagerAgentMorningSource | None = None
        derived_source: ManagerAgentDerivedSource | None = None
        if binding["round_id"] is not None:
            round_source = self._round_source(cur, binding, case_id)
            origin_hash, origin_grant_id = self._round_origin(round_source), None
        elif binding.get("morning_day_id") is not None:
            morning_source = self._morning_source(cur, binding, case_id)
            origin_hash, origin_grant_id = self._morning_origin(morning_source), None
        elif binding.get("derived_task_id") is not None:
            derived_source = self._derived_source(cur, access, binding, case_id)
            origin_hash, origin_grant_id = self._derived_origin(binding, derived_source), None
        else:
            origin_hash, origin_grant_id = (
                self._origin(cur, wake, finalize_only=True)
                if finalize_only
                else self._origin(cur, wake)
            )
        if origin_hash != binding["source_payload_sha256"]:
            raise PermissionDenied("operational source receipt/promise hash changed")
        snapshot, grant_id, source_retention_expires_at = None, None, None
        if round_source is not None:
            snapshot = self._round_snapshot(cur, access, identity, round_source)
        elif morning_source is not None:
            source_retention_expires_at = morning_source.expires_at
        elif derived_source is not None:
            source_retention_expires_at = derived_source.expires_at
        elif binding["accepted_snapshot_id"] is not None:
            cur.execute(
                "SELECT s.payload FROM agent_accepted_intent_snapshots s "
                "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
                "AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
                "AND l.command_receipt_id=s.command_receipt_id AND "
                "l.producer_run_id=s.producer_run_id "
                "JOIN agent_intent_commands c ON c.tenant_id=s.tenant_id "
                "AND c.command_receipt_id=s.command_receipt_id AND c.actor_id=s.accepted_by "
                "WHERE s.tenant_id=%s AND s.snapshot_id=%s AND s.case_id=%s AND s.store_id=%s "
                "AND s.accepted_by=%s AND s.expires_at>clock_timestamp()",
                (
                    identity.tenant_id,
                    binding["accepted_snapshot_id"],
                    case_id,
                    identity.store_id,
                    access.actor_id,
                ),
            )
            accepted = cur.fetchone()
            if accepted is None:
                raise PermissionDenied("accepted operational snapshot/link/command is unavailable")
            snapshot = decode_accepted_snapshot(accepted["payload"])
            self._require_confirmation_source(cur, wake, snapshot, finalize_only=finalize_only)
            grant_id = origin_grant_id
        else:
            cur.execute(
                "SELECT d.grant_id,d.expires_at FROM agent_manager_deadline_sources d "
                "JOIN grant_deadline_alerts a ON a.tenant_id=d.tenant_id AND a.store_id=d.store_id "
                "AND a.grant_id=d.grant_id AND a.alert_date=d.alert_date "
                "WHERE d.tenant_id=%s AND d.source_id=%s AND d.store_id=%s "
                "AND d.expires_at>clock_timestamp()",
                (identity.tenant_id, binding["grant_alert_id"], identity.store_id),
            )
            deadline = cur.fetchone()
            if deadline is None:
                raise PermissionDenied("deadline operational source is unavailable")
            grant_id = str(deadline["grant_id"])
            source_retention_expires_at = deadline["expires_at"]
        now = db_now(cur)
        expected_source_hash = source_payload_hash(
            {
                "case_id": case.case_id,
                "snapshot_id": snapshot.snapshot_id if snapshot else None,
                "review_hash": snapshot.review_hash if snapshot else None,
                "source_hash": origin_hash,
                "business_date": binding["business_date"].isoformat()
                if binding["business_date"]
                else None,
            }
        )
        if expected_source_hash != wake.source_sha256:
            raise PermissionDenied("operational binding differs from canonical current source")
        readiness = self._grant_readiness(cur, identity.tenant_id, identity.store_id, grant_id)
        source = ManagerAgentOperationalSource(
            wake,
            case,
            snapshot,
            case.feature_id,
            binding["business_date"],
            case.source_ref,
            grant_id,
            binding["retention_policy_ref"],
            readiness,
            source_retention_expires_at,
            round_source,
            morning_source,
            derived_source,
        )
        source.require_current(access, now=now, finalize_only=finalize_only)
        cur.execute(
            "SELECT run_id,case_id,before_version,after_version,terminal,created_at,expires_at "
            "FROM agent_manager_case_tool_receipts WHERE tenant_id=%s AND run_id=%s "
            "AND case_id=%s ORDER BY before_version",
            (identity.tenant_id, identity.run_id, case_id),
        )
        receipt_rows = cur.fetchall()
        if finalize_only and any(
            not wake.prepared_at <= row["created_at"] < wake.expires_at for row in receipt_rows
        ):
            raise PermissionDenied("terminal receipt was written outside original input authority")
        chain = tuple(
            ManagerAgentCaseVersionReceipt(
                str(r["run_id"]),
                str(r["case_id"]),
                r["before_version"],
                r["after_version"],
                r["terminal"],
                r["expires_at"],
            )
            for r in receipt_rows
        )
        require_owned_case_version(
            identity.run_id,
            case_id,
            binding["frozen_case_version"],
            case.version,
            chain,
            now=db_now(cur),
            finalize_only=finalize_only,
        )
        principal = resolve_platform_service_principal_from_cursor(cur, identity.tenant_id)
        cur.execute(
            "SELECT runtime_identity FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (identity.tenant_id, identity.run_id),
        )
        run = cur.fetchone()
        expected = self.authority(
            wake, principal, binding["frozen_case_version"], binding["business_date"]
        )
        if (
            run is None
            or run["runtime_identity"] != asdict(identity)
            or identity.authority_context != expected
            or identity.actor_id != principal.principal_id
            or identity.actor_role != "platform_service_account"
            or identity.auth_type != "platform_service_account"
            or identity.caller_actor_id != access.actor_id
            or wake.run_id != identity.run_id
        ):
            raise PermissionDenied("current operational service or frozen source identity changed")
        if db_now(cur) >= (source.operational_expires_at if finalize_only else wake.expires_at):
            raise PermissionDenied("operational input expired during current-source validation")
        self._owner_reply(cur, source)
        return source

    @staticmethod
    def _owner_reply(cur: Any, source: ManagerAgentOperationalSource) -> dict[str, str] | None:
        refs = [
            ref
            for ref in source.current_case.evidence_refs
            if ref.startswith("manager-owner-reply:")
        ]
        if not refs:
            return None
        ref = refs[-1]
        cur.execute(
            "SELECT q.body,q.content_sha256,n.body AS question,n.content_sha256 AS question_hash,"
            "n.note_id::text,n.question_purpose,f.value AS feedback "
            "FROM agent_manager_question_replies q JOIN agent_manager_case_notes n "
            "ON n.tenant_id=q.tenant_id AND n.note_id=q.note_id AND n.case_id=q.case_id "
            "AND n.store_id=q.store_id AND n.owner_actor_id=q.owner_actor_id AND n.kind='question' "
            "LEFT JOIN agent_store f ON f.tenant_id=n.tenant_id "
            "AND f.namespace=ARRAY['manager_task_feedback',n.owner_actor_id::text] "
            "AND f.key=n.note_id::text "
            "WHERE q.tenant_id=%s AND q.case_id=%s AND q.store_id=%s "
            "AND q.owner_actor_id=%s AND q.owner_role=%s "
            "AND 'manager-owner-reply:'||q.reply_id::text=%s AND q.expires_at>clock_timestamp() "
            "AND n.expires_at>clock_timestamp()",
            (
                source.wakeup.tenant_id,
                source.current_case.case_id,
                source.wakeup.store_id,
                source.wakeup.acting_for_actor_id,
                source.wakeup.acting_for_role,
                ref,
            ),
        )
        row = cur.fetchone()
        if (
            row is None
            or sha256(row["body"].encode()).hexdigest() != row["content_sha256"]
            or sha256(row["question"].encode()).hexdigest() != row["question_hash"]
            or (row["question_purpose"] == "feedback" and row["feedback"] is None)
        ):
            raise PermissionDenied("current owner answer is unavailable or changed")
        return {
            "response_ref": ref,
            "body": row["body"],
            "question_ref": f"manager-agent-case-question:{row['note_id']}",
            "question": row["question"],
            **(
                {
                    "purpose": "feedback",
                    "artifact_ref": row["feedback"]["artifact_ref"],
                    "interaction_version": str(row["feedback"]["interaction_version"]),
                }
                if row["feedback"] is not None
                else {}
            ),
        }

    @staticmethod
    def _round_source(cur: Any, binding: Any, case_id: str) -> ManagerAgentRoundSource:
        cur.execute(
            "SELECT o.round_id,o.snapshot_id,o.stop_epoch,o.ordinal,o.slot_at,o.business_date,"
            "o.child_case_id,o.commitment_id,n.state AS parent_state,"
            "n.stop_epoch AS parent_stop_epoch,n.responsibility_id "
            "FROM agent_manager_native_rounds o "
            "JOIN agent_manager_native_responsibilities n ON n.tenant_id=o.tenant_id "
            "AND n.responsibility_id=o.responsibility_id "
            "WHERE o.tenant_id=%s AND o.round_id=%s AND o.child_case_id=%s",
            (binding["tenant_id"], binding["round_id"], case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("round witness is unavailable for this run")
        from src.domain.entities.manager_native_responsibility import NativeResponsibilityRound

        key = NativeResponsibilityRound(
            tenant_id=str(binding["tenant_id"]),
            responsibility_id=str(row["responsibility_id"]),
            snapshot_id=str(row["snapshot_id"]),
            stop_epoch=row["stop_epoch"],
            ordinal=row["ordinal"],
            slot_at=row["slot_at"],
            next_due_at=None,
        ).key
        return ManagerAgentRoundSource(
            round_id=str(row["round_id"]),
            snapshot_id=str(row["snapshot_id"]),
            stop_epoch=row["stop_epoch"],
            ordinal=row["ordinal"],
            slot_at=row["slot_at"],
            business_date=row["business_date"],
            child_case_id=str(row["child_case_id"]),
            commitment_id=str(row["commitment_id"]),
            key=key,
            parent_active=row["parent_state"] == "active",
            parent_stop_epoch=row["parent_stop_epoch"],
        )

    @staticmethod
    def _morning_source(cur: Any, binding: Any, case_id: str) -> ManagerAgentMorningSource:
        cur.execute(
            "SELECT d.day_id,d.setting_id,d.epoch,d.business_date,d.child_case_id,d.expires_at,"
            "s.state AS setting_state,s.epoch AS setting_epoch "
            "FROM agent_manager_morning_days d JOIN agent_manager_morning_settings s "
            "ON s.tenant_id=d.tenant_id AND s.setting_id=d.setting_id "
            "WHERE d.tenant_id=%s AND d.day_id=%s AND d.child_case_id=%s AND d.outcome='opened' "
            "AND d.expires_at>clock_timestamp()",
            (binding["tenant_id"], binding["morning_day_id"], case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("morning day witness is unavailable for this run")
        return ManagerAgentMorningSource(
            day_id=str(row["day_id"]),
            setting_id=str(row["setting_id"]),
            epoch=row["epoch"],
            business_date=row["business_date"],
            child_case_id=str(row["child_case_id"]),
            key=morning_source_ref(str(row["setting_id"]), row["business_date"]),
            setting_on=row["setting_state"] == "on",
            setting_epoch=row["setting_epoch"],
            expires_at=row["expires_at"],
        )

    @staticmethod
    def _morning_origin(morning: ManagerAgentMorningSource) -> str:
        """The day witness is the origin, exactly as the binding trigger recomputes it."""
        return source_payload_hash(
            {
                "business_date": morning.business_date.isoformat(),
                "day_id": morning.day_id,
                "epoch": morning.epoch,
                "setting_id": morning.setting_id,
            }
        )

    @staticmethod
    def _derived_source(
        cur: Any, access: ConversationAccess, binding: Any, case_id: str
    ) -> ManagerAgentDerivedSource:
        cur.execute(
            "SELECT task_id,parent_case_id,parent_run_id,store_id,feature_id,work_summary,"
            "completion_conditions,delegation_action,child_case_id,business_date,expires_at,"
            "inventory_demand_id,inventory_target_quantity,inventory_received_at_open "
            "FROM agent_manager_derived_tasks WHERE tenant_id=%s AND task_id=%s "
            "AND child_case_id=%s AND expires_at>clock_timestamp()",
            (binding["tenant_id"], binding["derived_task_id"], case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("derived task witness is unavailable for this run")
        # 위임은 이 업무가 열린 뒤에도 철회될 수 있다. 읽을 때마다 현재 위임이 그 행동을 아직
        # 허용하는지 효과용 읽기로 확인하고, 철회가 확정됐으면 run은 현재가 아니다.
        current = (
            PostgresStandingDelegation()
            .read(
                cur,
                tenant_id=str(binding["tenant_id"]),
                store_id=str(row["store_id"]),
                feature_ids=(row["feature_id"],),
                now=db_now(cur),
            )
            .get(row["feature_id"])
        )
        action = row["delegation_action"]
        return ManagerAgentDerivedSource(
            task_id=str(row["task_id"]),
            parent_case_id=str(row["parent_case_id"]),
            parent_run_id=str(row["parent_run_id"]),
            feature_id=row["feature_id"],
            work_summary=row["work_summary"],
            completion_conditions=tuple(row["completion_conditions"]),
            delegation_action=action,
            child_case_id=str(row["child_case_id"]),
            key=derived_source_ref(str(row["task_id"])),
            business_date=row["business_date"],
            expires_at=row["expires_at"],
            delegation_current=(
                current is not None
                and action in current.allowed
                and action not in current.forbidden
            ),
            inventory_objective=(
                {
                    "demand_id": str(row["inventory_demand_id"]),
                    "target_received_quantity": str(row["inventory_target_quantity"]),
                    "received_at_open": str(row["inventory_received_at_open"]),
                    "completion": "verify_fulfillment_and_own_assignment_then_complete_case",
                }
                if row["inventory_demand_id"] is not None
                else None
            ),
        )

    @staticmethod
    def _derived_origin(binding: Any, derived: ManagerAgentDerivedSource) -> str:
        """The witness is the origin, exactly as the binding trigger recomputes it."""
        return derived_origin_hash(
            task_id=derived.task_id,
            parent_run_id=derived.parent_run_id,
            business_date=derived.business_date,
        )

    @staticmethod
    def _round_origin(round_source: ManagerAgentRoundSource) -> str:
        """The witness is the origin: the promise itself is superseded once the round opens."""
        return source_payload_hash(
            {
                "commitment_id": round_source.commitment_id,
                "ordinal": round_source.ordinal,
                "round_id": round_source.round_id,
                "snapshot_id": round_source.snapshot_id,
                "stop_epoch": round_source.stop_epoch,
            }
        )

    @staticmethod
    def _round_snapshot(
        cur: Any, access: ConversationAccess, identity: Any, round_source: ManagerAgentRoundSource
    ) -> Any:
        cur.execute(
            "SELECT s.payload FROM agent_accepted_intent_snapshots s "
            "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
            "AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
            "AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id "
            "JOIN agent_intent_commands c ON c.tenant_id=s.tenant_id "
            "AND c.command_receipt_id=s.command_receipt_id AND c.actor_id=s.accepted_by "
            "WHERE s.tenant_id=%s AND s.snapshot_id=%s AND s.store_id=%s AND s.accepted_by=%s "
            "AND s.expires_at>clock_timestamp()",
            (identity.tenant_id, round_source.snapshot_id, identity.store_id, access.actor_id),
        )
        accepted = cur.fetchone()
        if accepted is None:
            raise PermissionDenied("round parent acceptance/link/command is unavailable")
        return decode_accepted_snapshot(accepted["payload"])

    def _require_confirmation_source(
        self, cur: Any, wake: Any, snapshot: Any, *, finalize_only: bool
    ) -> ManagerAgentHumanAttestation | None:
        if wake.kind is not ManagerAgentWakeupKind.SOURCE_RECEIPT:
            return None
        cur.execute(
            "SELECT source,source_row_id FROM agent_source_event_receipts "
            "WHERE tenant_id=%s AND receipt_id=%s",
            (wake.tenant_id, wake.source_id),
        )
        receipt = cur.fetchone()
        if receipt is None:
            raise PermissionDenied("operational source receipt disappeared")
        if receipt["source"] != MANAGER_COMPLETION_CONFIRMATION_SOURCE:
            return None
        from src.domain.entities.manager_agent_attestation import manager_completion_contract_hash
        from src.infrastructure.persistence.manager_agent_attestations import (
            PostgresManagerAgentAttestations,
        )

        cur.execute(
            "SELECT * FROM app.manager_completion_confirmation_source(%s,%s,%s)",
            (wake.tenant_id, receipt["source_row_id"], wake.run_id if finalize_only else None),
        )
        row = cur.fetchone()
        contract_hash = manager_completion_contract_hash(snapshot)
        if (
            row is None
            or str(row["accepted_snapshot_id"]) != snapshot.snapshot_id
            or str(row["case_id"]) != wake.subject_id
            or str(row["actor_id"]) != snapshot.accepted_by
            or row["contract_hash"] != contract_hash
        ):
            raise PermissionDenied("confirmation source differs from exact accepted work")
        # Lock the actual latest record's membership after the Case lock. A newer
        # negative record or recorded-role revocation remains authoritative.
        proof = PostgresManagerAgentAttestations._latest(
            cur,
            tenant_id=wake.tenant_id,
            case_id=wake.subject_id,
            snapshot_id=snapshot.snapshot_id,
            contract_hash=contract_hash,
            case_version=row["case_version"],
        )
        if (
            proof is None
            or not proof.confirmed
            or proof.attestation_id != str(receipt["source_row_id"])
            or proof.expires_at > snapshot.expires_at
        ):
            raise PermissionDenied("confirmation source is no longer the current positive proof")
        return proof

    @staticmethod
    def _origin(cur: Any, wake: Any, *, finalize_only: bool = False) -> tuple[str, str | None]:
        if wake.kind is ManagerAgentWakeupKind.SCHEDULED:
            from datetime import UTC

            cur.execute(
                "SELECT commitment_id,due_at,source_ref FROM agent_wakeup_commitments "
                "WHERE tenant_id=%s AND commitment_id=%s AND subject_id=%s AND store_id=%s "
                "AND purpose='case_agent_followup'",
                (wake.tenant_id, wake.source_id, wake.subject_id, wake.store_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("operational promise tombstone is unavailable")
            digest = source_payload_hash(
                {
                    "commitment_id": str(row["commitment_id"]),
                    "due_at": row["due_at"].astimezone(UTC).isoformat(timespec="microseconds"),
                    "source_ref": row["source_ref"],
                }
            )
            return digest, None
        cur.execute(
            "SELECT * FROM agent_source_event_receipts WHERE tenant_id=%s AND receipt_id=%s "
            "AND store_id=%s AND status IN ('processing','pending','done')",
            (wake.tenant_id, wake.source_id, wake.store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("operational receipt is unavailable or quarantined")
        receipt = decode_source_receipt(row)
        if (
            source_mismatch_in_transaction(
                cur, receipt, finalize_run_id=wake.run_id if finalize_only else None
            )
            is not None
        ):
            raise PermissionDenied("operational receipt differs from current canonical source")
        grant_id = None
        if receipt.source == "grant.deadline_alerts":
            cur.execute(
                "SELECT grant_id FROM agent_manager_deadline_sources WHERE "
                "tenant_id=%s AND source_id=%s",
                (wake.tenant_id, receipt.source_row_id),
            )
            deadline = cur.fetchone()
            if deadline is None:
                raise PermissionDenied("operational deadline source is unavailable")
            grant_id = str(deadline["grant_id"])
        return receipt.payload_hash, grant_id

    @staticmethod
    def _grant_readiness(cur: Any, tenant_id: str, store_id: str, grant_id: str | None) -> str:
        if grant_id is None:
            return "unknown"
        from src.infrastructure.api.grants import PostgresGrantService, _version

        catalog = PostgresGrantService._catalog_row(cur, tenant_id, grant_id)
        if catalog is None:
            return "unknown"
        version = _version(catalog)
        cur.execute(
            "SELECT DISTINCT d.state,d.opportunity_version FROM grant_dossier_cases d "
            "JOIN current_consent_records consent ON consent.tenant_id=d.tenant_id "
            "AND consent.id=d.consent_record_id AND consent.purpose=d.purpose "
            "AND consent.channel='product' AND consent.status='granted' "
            "WHERE d.tenant_id=%s AND d.store_id=%s AND d.opportunity_id=%s "
            "AND d.retention_until>clock_timestamp() AND d.deadline>=clock_timestamp() "
            "AND d.state<>'cancelled'",
            (tenant_id, store_id, grant_id),
        )
        states = {row["state"] for row in cur.fetchall() if row["opportunity_version"] == version}
        return next(iter(states)) if len(states) == 1 else "unknown"

    def _current(
        self, context: RunContext, *, finalize_only: bool = False
    ) -> ManagerAgentOperationalSource:
        access = self.resolve_access(context)
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or context.identity.store_id is None:
            raise PermissionDenied("operational run has no bound Case")
        with self.session(access, context.identity.store_id) as cur:
            return self._validate(
                cur, access, context, case_id=case_id, lock=True, finalize_only=finalize_only
            )

    def assert_current(self, context: RunContext) -> None:
        self._current(context)

    def load_input(self, context: RunContext) -> str:
        access = self.resolve_access(context)
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or context.identity.store_id is None:
            raise PermissionDenied("operational input has no bound Case")
        with self.session(access, context.identity.store_id) as cur:
            source = self._validate(cur, access, context, case_id=case_id, lock=True)
            view = json.loads(source.model_input())
            objective = source.inventory_objective
            if source.feature_id == "F07" and objective is not None:
                spec = cur.execute(
                    "SELECT sku FROM inventory_demand_specs WHERE tenant_id=%s "
                    "AND store_id=%s AND demand_id=%s",
                    (access.tenant_id, context.identity.store_id, objective["demand_id"]),
                ).fetchone()
                if spec is None:
                    raise PermissionDenied("inventory objective has no current scoped item")
                view["inventory_demand_lookup"] = {"view": "demands", "sku": spec["sku"]}
            reply = self._owner_reply(cur, source)
            if reply is not None:
                view["owner_response"] = reply
            proof = (
                self._require_confirmation_source(
                    cur, source.wakeup, source.accepted_snapshot, finalize_only=False
                )
                if source.accepted_snapshot is not None
                else None
            )
            if proof is not None:
                view["source_event"] = MANAGER_COMPLETION_CONFIRMATION_SOURCE
                view["instruction"] = (
                    "점주가 이미 기록된 결과와 완료 조건을 확인해 재개한 업무입니다. "
                    "확인받은 업무 버전을 보존한 채 필요한 원천만 조회하고 complete_case로 "
                    "완료 조건을 재검증합니다. record_result로 같은 결과를 다시 기록하면 "
                    "업무 버전이 바뀌어 점주의 확인이 무효가 되므로 중복 기록하지 않습니다. "
                    "새 사실이 기존 결과와 다르면 완료를 주장하지 말고 차이를 알립니다."
                )
                view["completion_confirmation"] = {
                    "attestation_id": proof.attestation_id,
                    "contract_hash": proof.contract_hash,
                    "case_version": proof.case_version,
                    "confirmed": True,
                }
            return json.dumps(view, ensure_ascii=False, sort_keys=True)

    def terminal_finalize_source(self, context: RunContext) -> ManagerAgentOperationalSource:
        return self._current(context, finalize_only=True)


if TYPE_CHECKING:

    def _operational_source_conformance(
        adapter: PostgresManagerAgentOperationalSources,
    ) -> ManagerAgentOperationalSourcesPort:
        return adapter
