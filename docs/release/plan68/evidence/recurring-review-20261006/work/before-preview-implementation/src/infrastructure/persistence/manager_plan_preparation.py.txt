"""Current source and compiled delegation -> immutable private task preview material."""

from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
)
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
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
            if item.kind is not ManagerIntentKind.TASK or evidence.scope.store_id is None:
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
                ManagerIntentPayload(
                    item.kind,
                    evidence.scope,
                    evidence.feature_id,
                    MANAGER_WORKLOAD_ROUTES[evidence.feature_id].business_capability_ref,
                    f"private-conversation:{row['content_id']}",
                    item.target_refs,
                    value.basis,
                    item.ambiguity_codes,
                    item.due_at,
                    ResponsibilityPolicyBinding(
                        policy.delegation_policy_ref,
                        policy.delegation_policy_version,
                        policy.delegation_policy_hash,
                    ),
                    policy.compiled_authorization_digest,
                    item.work_summary,
                    # Assessment alone cannot prove an arbitrary user's business objective.
                    # K11 must supply objective-specific verification before removing this guard.
                    CompletionContract(
                        required_facts=frozenset(value.expected_result_refs),
                        human_attestation_required=True,
                    ),
                    f"manager-observation:{evidence.scope.store_id}:{evidence.feature_id}",
                    tool_arguments={},
                ),
                evidence.observed_at,
                value.expires_at,
            )
            return ManagerPlanPreparation(evidence.evidence_id, source.digest, value, draft)
