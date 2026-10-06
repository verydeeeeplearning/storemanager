"""Restore canonical source/evidence/preview from an actual frozen planning request."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, cast

from psycopg.types.json import Jsonb

from src.application.run_context import RunContextResolver
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerPlanSourcePort, RunContext, TenantScope
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.manager_work_evidence import _decode
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_instructions import (
    manager_instruction,
    require_manager_preview_policy,
    require_private_plan_context,
)
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer


class PostgresManagerPlanSource(ManagerPlanSourcePort):
    def __init__(
        self,
        preparer: PostgresManagerPlanPreparer,
        producer: PostgresManagerRunProducer,
        references: RunContextResolver,
    ) -> None:
        self._preparer, self._producer, self._references = preparer, producer, references

    def _fence(
        self,
        cur: Any,
        context: RunContext,
        access: ConversationAccess,
        *,
        allow_completed: bool = False,
    ) -> None:
        require_private_plan_context(context)
        identity, policy = context.identity, context.policy
        authority = identity.authority_context
        feature = authority.get("manager_feature_id")
        if (
            context.capability != "mgr01"
            or context.workflow is not None
            or authority.get("manager_stage") != "plan"
            or authority.get("manager_instruction_ref")
            != manager_instruction("plan", feature).reference
            or authority.get("manager_subject_kind") != "intent_draft"
            or identity.auth_type != "on_behalf_of"
            or identity.tenant_id != access.tenant_id
            or identity.actor_id != access.actor_id
            or identity.caller_actor_id != access.actor_id
            or identity.actor_role != access.role
            or policy.data_classification_policy_ref != "manager-dc-v1"
            or policy.trace_policy_ref != "metrics-only-v1"
            or (not context.lease_owner and not allow_completed)
            or type(context.run_version) is not int
        ):
            raise PermissionDenied("planning source is outside its frozen private context")
        require_manager_preview_policy(dict(authority), policy)
        cur.execute(
            # A factory run stays 'created' while the tick drives its first step (0142).
            "SELECT run_id FROM graph_runs WHERE tenant_id=%s AND run_id=%s AND c"
            "apability='mgr01' AND run_version=%s AND ("
            "(status IN ('created','context_loading','planning','running','resuming') "
            "AND lease_owner=%s AND lease_expires_at>clock_timestamp()) OR (%s AND "
            "status='completed' AND termination_reason='completed' AND lease_owner IS NULL "
            "AND lease_expires_at IS NULL)) AND "
            "stop_requested_at IS NULL AND snapshot_schema_version=%s AND runtime"
            "_identity=%s AND policy_snapshot=%s FOR SHARE",
            (
                access.tenant_id,
                identity.run_id,
                context.run_version,
                context.lease_owner,
                allow_completed and context.lease_owner is None,
                ACTIVE_SNAPSHOT_SCHEMA_VERSION,
                Jsonb(asdict(identity)),
                Jsonb(asdict(policy)),
            ),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("planning source producer claim is stale")

    def validate_input(
        self, context: RunContext, access: ConversationAccess, value: ManagerIntelligenceInput
    ) -> datetime:
        prepared, checked_at = self._restore(context, access, allow_completed=False)
        if prepared.input != value:
            raise InvalidValue("planning model source differs from its frozen preparation")
        return checked_at

    def restore(self, context: RunContext, access: ConversationAccess) -> ManagerPlanPreparation:
        return self._restore(context, access, allow_completed=False)[0]

    def for_publication(
        self, context: RunContext, access: ConversationAccess
    ) -> ManagerPlanPreparation:
        return self._restore(context, access, allow_completed=True)[0]

    def _restore(
        self, context: RunContext, access: ConversationAccess, *, allow_completed: bool
    ) -> tuple[ManagerPlanPreparation, datetime]:
        repository = self._preparer._work._interpretations
        with repository._processing._session(access) as cur:
            self._fence(cur, context, access, allow_completed=allow_completed)
        authority = context.identity.authority_context
        parent_id = authority.get("manager_interpretation_run_id")
        evidence_id = authority.get("manager_evidence_id")
        if not isinstance(parent_id, str) or not isinstance(evidence_id, str):
            raise PermissionDenied("planning source requires original private provenance")
        scope = cast(TenantScope, GucTenantScope(access.tenant_id, access.actor_id, access.role))
        reference = self._references.resolve_reference(parent_id, scope)
        original = self._producer.restore_interpretation(reference, access)
        if (
            original.digest != authority.get("manager_source_input_sha256")
            or original.message_id != authority.get("manager_message_id")
            or original.claim_generation != authority.get("manager_claim_generation")
            or reference.identity.authority_context.get("manager_processor_owner")
            != authority.get("manager_processor_owner")
            or original.conversation_id != context.identity.session_id
        ):
            raise PermissionDenied("planning source original message was rebound")
        with repository._processing._session(access) as cur:
            repository._fence(
                cur, original, reference, access, datetime.now(UTC), allow_completed=True
            )
            self._fence(cur, context, access, allow_completed=allow_completed)
            cur.execute(
                "SELECT payload FROM agent_manager_work_evidence WHERE tenant_id=%s A"
                "ND evidence_id=%s",
                (access.tenant_id, evidence_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("planning evidence is unavailable")
            evidence = _decode(row["payload"])
        prepared = self._preparer.prepare(evidence, original, reference, access)
        if prepared is None or (
            evidence.version != authority.get("manager_evidence_version")
            or evidence.source_sha256 != authority.get("manager_evidence_sha256")
            or evidence.scope.store_id != context.identity.store_id
            or prepared.input.digest != authority.get("manager_input_sha256")
            or prepared.preview_hash != authority.get("manager_draft_preview_hash")
            or prepared.draft.intent_id != authority.get("manager_subject_id")
            or prepared.draft.payload.feature_id != authority.get("manager_feature_id")
            or (evidence.business_date.isoformat() if evidence.business_date else None)
            != authority.get("manager_business_date")
        ):
            raise ManagerContractConflict(
                "current planning material differs from its frozen preview"
            )
        if any(
            authority.get(key) != value for key, value in prepared.expected_policy_authority.items()
        ):
            raise ManagerContractConflict("current planning policy differs from its frozen preview")
        with repository._processing._session(access) as cur:
            self._fence(cur, context, access, allow_completed=allow_completed)
            checked_at = self._preparer._work._validate_current_source(
                cur, original, reference, access
            )
        return prepared, checked_at
