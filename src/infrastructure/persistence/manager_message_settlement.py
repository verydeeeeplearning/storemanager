"""Current linked interpretation and every successful plan -> atomic private publication."""

from datetime import UTC, datetime
from typing import cast
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_interpretation import ManagerMessageContinuation
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMessageSettlementPort, TenantScope
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_message_run_handoff import (
    PostgresManagerMessageRunHandoff,
)
from src.infrastructure.persistence.manager_plan_publication import PostgresManagerPlanPublication
from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_instructions import manager_instruction
from src.infrastructure.runtime.manager_review_answer import manager_review_answer


class PostgresManagerMessageSettlement(ManagerMessageSettlementPort):
    def __init__(
        self,
        handoff: PostgresManagerMessageRunHandoff,
        results: PostgresManagerPlanResults,
        publication: PostgresManagerPlanPublication,
        *,
        max_attempts: int,
    ) -> None:
        if type(max_attempts) is not int or not 1 <= max_attempts <= 20:
            raise InvalidValue("message settlement requires a bounded attempt limit")
        if (
            handoff._preparer is None
            or handoff._references is None
            or results._source._preparer is not handoff._preparer
            or results._source._producer is not handoff._producer
            or results._source._references is not handoff._references
            or publication._results is not results
            or publication._intents._processing is not handoff._inputs._processing
        ):
            raise InvalidValue("message settlement requires the same canonical source owners")
        self._handoff, self._results, self._publication = handoff, results, publication
        self._processing, self._max_attempts = handoff._inputs._processing, max_attempts

    def settle(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        planning_runs: tuple[tuple[int, str], ...],
        pending_items: tuple[int, ...],
        now: datetime,
    ) -> MessageProcessingReceipt | None:
        ManagerMessageContinuation(
            "items_pending" if pending_items else "plans_requested", planning_runs, pending_items
        )
        receipt = self._processing.processing_receipt(message_id, access, now=now)
        if receipt is None or receipt.claim_generation != generation:
            raise PermissionDenied("message settlement receipt is unavailable")
        if receipt.status in {MessageProcessingStatus.COMPLETED, MessageProcessingStatus.FAILED}:
            return receipt
        value = self._handoff.prepare(
            message_id, access, owner=owner, generation=generation, now=now
        )
        with self._processing._session(access) as cur:
            self._handoff._inputs.validate_interpretation_in_transaction(
                cur, value, access, processor_owner=owner, now=datetime.now(UTC)
            )
            request = self._handoff._get(cur, value)
            if request is None or request["run_id"] is None:
                raise PermissionDenied("message settlement requires its actual interpretation link")
            parent_id = str(request["run_id"])
        references = self._handoff._references
        preparer = self._handoff._preparer
        if references is None or preparer is None:
            raise InvalidValue("message settlement dependencies are unavailable")
        scope = cast(TenantScope, GucTenantScope(access.tenant_id, access.actor_id, access.role))
        parent = references.resolve_reference(parent_id, scope)
        if self._handoff._producer.restore_interpretation(parent, access) != value:
            raise PermissionDenied("message settlement original source was rebound")
        classification = preparer._work._interpretations.for_planning(value, parent, access)
        if classification is None or tuple(
            sorted([i for i, _ in planning_runs] + list(pending_items))
        ) != tuple(range(len(classification.items))):
            raise ManagerContractConflict("message settlement must account for every item")
        if pending_items:
            return None
        if tuple(i for i, _ in planning_runs) != tuple(range(len(classification.items))):
            raise ManagerContractConflict("message settlement plans must retain item order")
        failed, waiting = False, False
        with self._processing._session(access) as cur:
            for index, run_id in planning_runs:
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s "
                    "AND capability='mgr01' FOR SHARE",
                    (access.tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("message settlement plan is unavailable")
                identity = row["runtime_identity"] or {}
                authority = identity.get("authority_context") or {}
                subject_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"manager-intent:{access.tenant_id}:{message_id}:{generation}:{index}",
                    )
                )
                if (
                    row["snapshot_schema_version"] != ACTIVE_SNAPSHOT_SCHEMA_VERSION
                    or identity.get("actor_id") != access.actor_id
                    or identity.get("caller_actor_id") != access.actor_id
                    or identity.get("actor_role") != access.role
                    or identity.get("auth_type") != "on_behalf_of"
                    or identity.get("session_id") != value.conversation_id
                    or authority.get("manager_stage") != "plan"
                    or authority.get("manager_instruction_ref")
                    != manager_instruction("plan", authority.get("manager_feature_id")).reference
                    or authority.get("manager_message_id") != message_id
                    or authority.get("manager_claim_generation") != generation
                    or authority.get("manager_processor_owner") != owner
                    or authority.get("manager_interpretation_run_id") != parent_id
                    or authority.get("manager_source_input_sha256") != value.digest
                    or authority.get("manager_subject_kind") != "intent_draft"
                    or authority.get("manager_subject_id") != subject_id
                ):
                    raise PermissionDenied("message settlement plan item was rebound")
                failed |= row["stop_requested_at"] is not None or (
                    row["status"] in TERMINAL_STATES
                    and (row["status"], row["termination_reason"]) != ("completed", "completed")
                )
                waiting |= row["status"] not in TERMINAL_STATES
        if failed:
            return self._processing.fail(
                message_id,
                access,
                owner=owner,
                expected_generation=generation,
                now=datetime.now(UTC),
                error_code="manager_plan_failed",
                max_attempts=self._max_attempts,
            )
        if waiting:
            return None
        contexts, plans = [], []
        for index, run_id in planning_runs:
            context = references.resolve_reference(run_id, scope)
            prepared, candidate, _ = self._results.for_publication(context, access)
            if (
                prepared.input.message_id != message_id
                or prepared.input.claim_generation != generation
                or prepared.source_input_sha256 != value.digest
                or prepared.draft.item_index != index
            ):
                raise PermissionDenied("message settlement result was rebound")
            contexts.append(context)
            plans.append((prepared, candidate))
        self._publication.publish_text(
            tuple(contexts), access, manager_review_answer(tuple(plans)), now=datetime.now(UTC)
        )
        completed = self._processing.processing_receipt(message_id, access, now=datetime.now(UTC))
        if completed is None or completed.status is not MessageProcessingStatus.COMPLETED:
            raise ManagerContractConflict("message publication did not settle its durable receipt")
        return completed
