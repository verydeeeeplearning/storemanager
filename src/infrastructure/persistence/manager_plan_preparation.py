"""Current source and compiled delegation -> immutable private task preview material."""

from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentPayload,
)
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.entities.manager_recurring_intent import (
    ManagerRecurringIntentPayload,
    ManagerRecurringInterpretationItem,
    is_plannable_item,
)
from src.domain.entities.manager_responsibility import ResponsibilityPolicyBinding
from src.domain.entities.manager_work_evidence import ManagerWorkEvidenceSnapshot
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_work_evidence import PostgresManagerWorkEvidence
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerPlanPreparer:
    def __init__(self, work: PostgresManagerWorkEvidence) -> None:
        self._work = work

    def prepare(
        self,
        evidence: ManagerWorkEvidenceSnapshot,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerPlanPreparation | None:
        value = self._work.planning_input(evidence, source, context, access)
        repository = self._work._interpretations
        now = datetime.now(UTC)
        with repository._processing._session(access) as cur:
            version = repository._fence(cur, source, context, access, now, allow_completed=True)
            from dataclasses import replace

            classification = repository._get(cur, source, replace(context, run_version=version))
            if classification is None:
                raise PermissionDenied("plan preview classification is unavailable")
            item = classification.items[evidence.item_index]
            # Generic questions and controls are not silently converted into accepted tasks.
            if not is_plannable_item(item) or evidence.scope.store_id is None:
                return None
            self._work._validate_current_source(cur, source, context, access)
            policy = PostgresDelegationPolicyRepository.compile_from_cursor(
                cur,
                tenant_id=access.tenant_id,
                store_id=evidence.scope.store_id,
                feature_id=evidence.feature_id,
                now=db_now(cur),
            )
            cur.execute(
                "SELECT content_id FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND message_id=%s",
                (source.scope.tenant_id, source.message_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("plan preview source content is unavailable")
            payload_fields: dict[str, Any] = {
                "kind": item.kind,
                "scope": evidence.scope,
                "feature_id": evidence.feature_id,
                "capability_ref": MANAGER_WORKLOAD_ROUTES[
                    evidence.feature_id
                ].business_capability_ref,
                "objective_ref": f"private-conversation:{row['content_id']}",
                "target_refs": item.target_refs,
                "basis": value.basis,
                "ambiguity_codes": item.ambiguity_codes,
                "due_at": item.due_at,
                "policy": ResponsibilityPolicyBinding(
                    policy.delegation_policy_ref,
                    policy.delegation_policy_version,
                    policy.delegation_policy_hash,
                ),
                "compiled_authorization_digest": policy.compiled_authorization_digest,
                "work_summary": item.work_summary,
                # Assessment alone cannot prove an arbitrary business objective.
                # K11 needs objective-specific verification before removing this guard.
                "completion_contract": CompletionContract(
                    required_facts=frozenset(value.expected_result_refs),
                    human_attestation_required=True,
                ),
                "observation_scope_ref": (
                    f"manager-observation:{evidence.scope.store_id}:{evidence.feature_id}"
                ),
                "tool_arguments": {},
            }
            payload = (
                ManagerRecurringIntentPayload(**payload_fields, schedule=item.schedule)
                if isinstance(item, ManagerRecurringInterpretationItem)
                else ManagerIntentPayload(**payload_fields)
            )
            draft = ManagerIntentDraft(
                str(
                    uuid5(
                        NAMESPACE_URL,
                        f"manager-intent:{source.scope.tenant_id}:{source.message_id}:{source.claim_generation}:{evidence.item_index}",
                    )
                ),
                source.conversation_id,
                source.message_id,
                source.owner_actor_id,
                evidence.item_index,
                1,
                source.claim_generation,
                payload,
                evidence.observed_at,
                value.expires_at,
            )
            return ManagerPlanPreparation(evidence.evidence_id, source.digest, value, draft)
