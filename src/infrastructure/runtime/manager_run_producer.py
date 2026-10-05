"""Create the manager run through the existing canonical factory after source validation."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.manager_work_evidence import ManagerWorkEvidenceSnapshot
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerMessageInputSourcePort,
    ManagerWorkEvidencePort,
    RunContext,
)
from src.infrastructure.runtime.manager_instructions import (
    manager_instruction,
    require_private_interpretation_context,
)
from src.infrastructure.runtime.run_factory import CreatedAgentRun, PostgresAgentRunFactory


class PostgresManagerRunProducer:
    def __init__(
        self, inputs: ManagerMessageInputSourcePort, runs: PostgresAgentRunFactory
    ) -> None:
        self._inputs, self._runs = inputs, runs

    def create_plan(
        self,
        preparation: ManagerPlanPreparation,
        evidence: ManagerWorkEvidenceSnapshot,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        *,
        work: ManagerWorkEvidencePort,
        salt_version: str,
    ) -> CreatedAgentRun:
        value = work.planning_input(evidence, source, context, access)
        draft = preparation.draft
        snapshot = self._inputs.load_claimed(
            source.message_id,
            access,
            processor_owner=str(context.identity.authority_context["manager_processor_owner"]),
            generation=source.claim_generation,
            now=datetime.now(UTC),
        )
        expected_subject = str(
            uuid5(
                NAMESPACE_URL,
                f"manager-intent:{source.scope.tenant_id}:{source.message_id}:{source.claim_generation}:{evidence.item_index}",
            )
        )
        if (
            preparation.input != value
            or preparation.source_input_sha256 != source.digest
            or preparation.evidence_id != evidence.evidence_id
            or draft.payload.feature_id != evidence.feature_id
            or draft.payload.scope != evidence.scope
            or draft.item_index != evidence.item_index
            or draft.intent_id != expected_subject
            or draft.version != 1
            or draft.created_at != evidence.observed_at
            or draft.payload.objective_ref != snapshot.message.content.body_ref
        ):
            raise PermissionDenied("manager plan preview differs from current evidence")
        authority = {
            **preparation.expected_policy_authority,
            "manager_stage": "plan",
            "manager_instruction_ref": manager_instruction(
                "plan", draft.payload.feature_id
            ).reference,
            "manager_feature_id": draft.payload.feature_id,
            "manager_message_id": value.message_id,
            "manager_claim_generation": value.claim_generation,
            "manager_processor_owner": context.identity.authority_context[
                "manager_processor_owner"
            ],
            "manager_input_sha256": value.digest,
            "manager_input_prepared_at": value.now.isoformat(),
            "manager_input_expires_at": value.expires_at.isoformat(),
            "manager_source_input_sha256": source.digest,
            "manager_interpretation_run_id": context.identity.run_id,
            "manager_evidence_id": evidence.evidence_id,
            "manager_evidence_version": evidence.version,
            "manager_evidence_sha256": evidence.source_sha256,
            "manager_subject_kind": "intent_draft",
            "manager_subject_id": draft.intent_id,
            "manager_draft_preview_hash": preparation.preview_hash,
        }
        if evidence.business_date is not None:
            authority["manager_business_date"] = evidence.business_date.isoformat()
        return self._runs.create(
            tenant_id=value.scope.tenant_id,
            store_id=value.scope.store_id,
            actor_id=value.owner_actor_id,
            actor_role=access.role,
            session_id=value.conversation_id,
            capability="mgr01",
            idempotency_key=f"manager-message:{value.message_id}:{value.claim_generation}:plan:{draft.item_index}",
            salt_version=salt_version,
            authority_context=authority,
        )

    def create_interpretation(
        self,
        value: ManagerIntelligenceInput,
        access: ConversationAccess,
        *,
        processor_owner: str,
        salt_version: str,
    ) -> CreatedAgentRun:
        # Never hold a source transaction during the separately-owned run
        # creation transaction; crash/retry preserves this generation's key.
        self._inputs.validate_interpretation(
            value, access, processor_owner=processor_owner, now=datetime.now(UTC)
        )
        return self._runs.create(
            tenant_id=value.scope.tenant_id,
            store_id=value.scope.store_id,
            actor_id=value.owner_actor_id,
            actor_role=access.role,
            session_id=value.conversation_id,
            capability="mgr01",
            idempotency_key=f"manager-message:{value.message_id}:{value.claim_generation}:interpret",
            salt_version=salt_version,
            authority_context={
                "manager_stage": "interpret",
                "manager_instruction_ref": "manager.intake.v1",
                "manager_message_id": value.message_id,
                "manager_claim_generation": value.claim_generation,
                "manager_processor_owner": processor_owner,
                "manager_input_sha256": value.digest,
                "manager_input_prepared_at": value.now.isoformat(),
                "manager_input_expires_at": value.expires_at.isoformat(),
            },
        )

    def restore_interpretation(
        self, context: RunContext, access: ConversationAccess
    ) -> ManagerIntelligenceInput:
        """Rebuild the original input from immutable run metadata and current source.

        A restart stores no raw prompt in graph_runs. Alias/content/claim drift
        changes the input digest and requires a new verified generation.
        """
        require_private_interpretation_context(context)
        identity, authority = context.identity, context.identity.authority_context
        if (
            context.capability != "mgr01"
            or context.workflow is not None
            or authority.get("manager_stage") != "interpret"
            or authority.get("manager_instruction_ref") != "manager.intake.v1"
            or identity.tenant_id != access.tenant_id
            or identity.actor_id != access.actor_id
            or identity.caller_actor_id != access.actor_id
            or identity.actor_role != access.role
            or identity.auth_type != "on_behalf_of"
            or context.policy.data_classification_policy_ref != "manager-dc-v1"
        ):
            raise PermissionDenied("manager input restore is outside its frozen private context")
        now = datetime.now(UTC)
        try:
            prepared = datetime.fromisoformat(str(authority["manager_input_prepared_at"]))
            expiry = datetime.fromisoformat(str(authority["manager_input_expires_at"]))
            owner = authority["manager_processor_owner"]
            generation = authority["manager_claim_generation"]
            message = authority["manager_message_id"]
        except (KeyError, ValueError):
            raise InvalidValue("manager restore metadata is unavailable") from None
        if (
            prepared.tzinfo is None
            or expiry.tzinfo is None
            or not prepared < expiry
            or not isinstance(owner, str)
            or not isinstance(message, str)
            or type(generation) is not int
            or generation < 1
        ):
            raise InvalidValue("manager restore requires live canonical metadata")
        current = self._inputs.load_claimed(
            message, access, processor_owner=owner, generation=generation, now=now
        )
        if not prepared <= current.loaded_at < expiry:
            raise InvalidValue("manager restore requires live canonical metadata")
        if expiry > current.expires_at:
            raise PermissionDenied("manager input retention or lease was shortened")
        value = replace(current, loaded_at=prepared, expires_at=expiry).interpretation_input(
            scope=ManagerWorkScope(identity.tenant_id, identity.store_id)
        )
        if value.digest != authority.get("manager_input_sha256"):
            raise PermissionDenied("manager source changed since run creation")
        return value
