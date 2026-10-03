"""Canonical saved plan -> initial private Decision and existing atomic publication."""

import json
from datetime import datetime
from hashlib import sha256
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import ConversationAccess, ConversationMessage
from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_intent import ManagerIntentDraft
from src.domain.entities.manager_next_action import (
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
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

    def _publish(
        self,
        contexts: tuple[RunContext, ...],
        access: ConversationAccess,
        result: ConversationMessage | str,
        *,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        if not isinstance(contexts, tuple) or not 1 <= len(contexts) <= 20:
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

        def guard(cur: Any) -> None:
            first = snapshots[0][0]
            cur.execute(
                "SELECT payload,input_sha256 FROM agent_message_interpretations "
                "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s",
                (access.tenant_id, first.input.message_id, first.input.claim_generation),
            )
            interpretation = cur.fetchone()
            if (
                interpretation is None
                or interpretation["input_sha256"] != first.source_input_sha256
                or len(interpretation["payload"]["items"]) != len(drafts)
                or any(item["kind"] != "task" for item in interpretation["payload"]["items"])
            ):
                raise ManagerContractConflict(
                    "publication must account for every interpretation item"
                )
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

        if isinstance(result, str):
            return self._intents.publish_text(
                drafts,
                tuple(decisions),
                tuple(events),
                result,
                access,
                processor_owner=str(
                    contexts[0].identity.authority_context["manager_processor_owner"]
                ),
                expected_generation=drafts[0].source_claim_generation,
                now=now,
                before_publish=guard,
            )
        return self._intents.publish(
            drafts,
            tuple(decisions),
            tuple(events),
            result,
            access,
            processor_owner=str(contexts[0].identity.authority_context["manager_processor_owner"]),
            expected_generation=drafts[0].source_claim_generation,
            now=now,
            before_publish=guard,
        )
