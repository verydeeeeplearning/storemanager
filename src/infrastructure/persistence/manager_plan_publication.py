"""Canonical saved plan -> initial private Decision and existing atomic publication."""

import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import ConversationAccess, ConversationMessage
from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_intent import ManagerIntentDraft, intent_json_metadata
from src.domain.entities.manager_message_item_result import ManagerMessageItemResult
from src.domain.entities.manager_next_action import (
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ResponsibilityPolicyBinding,
)
from src.domain.interfaces.ports import RunContext, TenantScope
from src.infrastructure.persistence.manager_decision_repository import decision_digest
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository
from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class PostgresManagerPlanPublication:
    def __init__(
        self, results: PostgresManagerPlanResults, intents: PostgresManagerIntentRepository
    ) -> None:
        self._results, self._intents = results, intents

    def publish(
        self,
        contexts: tuple[RunContext, ...],
        access: ConversationAccess,
        result: ConversationMessage,
        *,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        return self._publish(contexts, access, result, now=now)

    def publish_text(
        self,
        contexts: tuple[RunContext, ...],
        access: ConversationAccess,
        body: str,
        *,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        return self._publish(contexts, access, body, now=now)

    def publish_mixed_text(
        self,
        contexts: tuple[RunContext, ...],
        item_results: tuple[ManagerMessageItemResult, ...],
        access: ConversationAccess,
        body: str,
        *,
        processor_owner: str,
        now: datetime,
        validate_results: Callable[[Any], None],
    ) -> tuple[ManagerIntentDraft, ...]:
        """Supported plans and typed non-work item results in one private publication.

        🔒 `validate_results` re-checks every item result against its current private
        classification and evidence inside the publication transaction.
        """
        if not item_results:
            raise ManagerContractConflict("mixed publication requires item results")
        return self._publish(
            contexts,
            access,
            body,
            now=now,
            item_results=item_results,
            processor_owner=processor_owner,
            validate_results=validate_results,
        )

    def _publish(
        self,
        contexts: tuple[RunContext, ...],
        access: ConversationAccess,
        result: ConversationMessage | str,
        *,
        now: datetime,
        item_results: tuple[ManagerMessageItemResult, ...] = (),
        processor_owner: str | None = None,
        validate_results: Callable[[Any], None] | None = None,
    ) -> tuple[ManagerIntentDraft, ...]:
        if (
            not isinstance(contexts, tuple)
            or not 1 <= len(contexts) + len(item_results) <= 20
            or (item_results and (validate_results is None or not isinstance(result, str)))
            or (not contexts and processor_owner is None)
        ):
            raise ManagerContractConflict("publication requires bounded actual planning runs")
        snapshots = tuple(self._results.for_publication(ctx, access) for ctx in contexts)
        drafts = tuple(prepared.draft for prepared, _, _ in snapshots)
        decisions, events = [], []
        for context, (prepared, candidate, created) in zip(contexts, snapshots, strict=True):
            if type(context.run_version) is not int:
                raise ManagerContractConflict("initial decision requires actual producer version")
            binding = self._intents._decisions._runtime.resolve(
                context.identity, context.policy, capability="mgr01"
            )
            if candidate.tool_name and candidate.tool_name not in binding.allowed_tool_names:
                raise ManagerContractConflict(
                    "initial candidate tool is outside its actual artifact"
                )
            decision_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"manager-initial-decision:{access.tenant_id}:{prepared.draft.intent_id}",
                )
            )
            tool = candidate.action_kind in {NextActionKind.READ, NextActionKind.COMPUTE}
            action = ManagerNextAction(
                decision_id=decision_id,
                scope=prepared.input.scope,
                subject_kind=NextActionSubjectKind.INTENT_DRAFT,
                subject_id=prepared.draft.intent_id,
                subject_version=prepared.draft.version,
                decision_version=1,
                stop_epoch=0,
                action_kind=candidate.action_kind,
                capability_ref="mgr01",
                business_capability_ref=prepared.draft.payload.capability_ref,
                basis=prepared.draft.payload.basis,
                policy=prepared.draft.payload.policy,
                compiled_authorization_digest=context.policy.compiled_authorization_digest,
                toolset_digest=binding.toolset_digest,
                runtime_artifact_ref=binding.runtime_artifact_ref,
                producer_run_id=context.identity.run_id,
                producer_run_version=context.run_version,
                model_ref=binding.model_ref,
                prompt_ref=binding.prompt_ref,
                executable_digest=binding.executable_digest,
                created_at=created,
                expected_result_ref=candidate.expected_result_ref,
                reason_code=candidate.reason_code,
                confidence_basis=candidate.confidence_basis,
                tool_name=candidate.tool_name,
                arguments_ref=f"manager-plan-result:{context.identity.run_id}:arguments"
                if tool
                else None,
                arguments_hash=sha256(b"{}").hexdigest() if tool else None,
                missing_inputs=candidate.missing_inputs,
                wait_condition_ref=candidate.wait_condition,
                next_check_at=candidate.next_check_at,
            )
            decisions.append(action)
            events.append(
                ManagerEvent(
                    event_id=str(uuid5(NAMESPACE_URL, f"manager-initial-audit:{decision_id}")),
                    scope=action.scope,
                    source="manager.decisions",
                    source_event_id=f"{decision_id}:append",
                    event_type=ManagerEventType.DECISION_ACCEPTED,
                    schema_version=1,
                    aggregate_ref=f"decision:{decision_id}",
                    aggregate_version=1,
                    causation_id=f"manager-message:{prepared.input.message_id}",
                    correlation_ref=f"intent_draft:{action.subject_id}",
                    actor_kind="product_user",
                    actor_ref=access.actor_id,
                    payload_ref=f"decision:{decision_id}",
                    payload_hash=decision_digest(action),
                    evidence_refs=tuple(b.evidence_ref for b in action.basis),
                    occurred_at=created,
                    observed_at=created,
                    policy_ref=action.policy.policy_ref,
                )
            )

        keys = {
            (p.input.message_id, p.input.claim_generation, p.source_input_sha256)
            for p, *_ in snapshots
        } | {(r.message_id, r.claim_generation, r.input_sha256) for r in item_results}
        if len(keys) != 1:
            raise ManagerContractConflict("item results belong to another classification")
        ((message_id, generation, input_sha256),) = keys

        def guard(cur: Any) -> None:
            cur.execute(
                "SELECT payload,input_sha256 FROM agent_message_interpretations "
                "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s",
                (access.tenant_id, message_id, generation),
            )
            interpretation = cur.fetchone()
            items = interpretation["payload"]["items"] if interpretation else []
            if (
                interpretation is None
                or interpretation["input_sha256"] != input_sha256
                or len(items) != len(drafts) + len(item_results)
                or any(
                    items[draft.item_index]["kind"] != draft.payload.kind.value
                    or (
                        isinstance(draft.payload, ManagerRecurringIntentPayload)
                        and items[draft.item_index].get("schedule")
                        != json.loads(
                            json.dumps(asdict(draft.payload.schedule), default=intent_json_metadata)
                        )
                    )
                    for draft in drafts
                )
            ):
                raise ManagerContractConflict(
                    "publication must account for every interpretation item"
                )
            if validate_results is not None:
                validate_results(cur)
            for ctx, (prepared, candidate, _), action in zip(
                contexts, snapshots, decisions, strict=True
            ):
                self._results._claim(cur, prepared, ctx, access, allow_completed=True)
                if self._results._get(cur, prepared, ctx) != candidate:
                    raise ManagerContractConflict("initial candidate changed before publication")
                work = self._results._source._preparer._work
                cur.execute(
                    "SELECT evidence_id,payload FROM agent_manager_work_evidence "
                    "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s "
                    "AND item_index=%s "
                    "ORDER BY evidence_version DESC LIMIT 1",
                    (
                        access.tenant_id,
                        prepared.input.message_id,
                        prepared.input.claim_generation,
                        prepared.draft.item_index,
                    ),
                )
                evidence = cur.fetchone()
                projection = work._sources.read_from_cursor(
                    cur,
                    ctx.identity,
                    cast(
                        TenantScope, GucTenantScope(access.tenant_id, access.actor_id, access.role)
                    ),
                )
                if (
                    evidence is None
                    or str(evidence["evidence_id"]) != prepared.evidence_id
                    or json.dumps(
                        projection,
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                        allow_nan=False,
                    )
                    != evidence["payload"]["projection_json"]
                ):
                    raise ManagerContractConflict(
                        "initial work evidence changed before publication"
                    )
                policy, binding = self._intents._decisions.review_binding(
                    cur, ctx.identity, action.scope, prepared.draft.payload.feature_id, "mgr01"
                )
                if (
                    ResponsibilityPolicyBinding(
                        policy.delegation_policy_ref,
                        policy.delegation_policy_version,
                        policy.delegation_policy_hash,
                    )
                    != action.policy
                    or policy.compiled_authorization_digest != action.compiled_authorization_digest
                    or binding.toolset_digest != action.toolset_digest
                ):
                    raise ManagerContractConflict(
                        "initial preview policy changed before publication"
                    )

        owner = (
            str(contexts[0].identity.authority_context["manager_processor_owner"])
            if contexts
            else processor_owner
        )
        if owner is None or (processor_owner is not None and owner != processor_owner):
            raise ManagerContractConflict("publication processor owner differs")
        if isinstance(result, str):
            return self._intents.publish_text(
                drafts,
                tuple(decisions),
                tuple(events),
                result,
                access,
                processor_owner=owner,
                expected_generation=generation,
                now=now,
                before_publish=guard,
                item_results=item_results,
            )
        return self._intents.publish(
            drafts,
            tuple(decisions),
            tuple(events),
            result,
            access,
            processor_owner=owner,
            expected_generation=generation,
            now=now,
            before_publish=guard,
        )
