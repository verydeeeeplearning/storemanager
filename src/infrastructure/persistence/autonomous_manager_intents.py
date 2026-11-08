"""Private proposals and delegated or reviewed intake reuse retained intent and Case owners."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.types.json import Jsonb

from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
    ManagerGoalProposal,
    ManagerIntentPrivateReviewDetails,
    require_complete_goal_review,
    require_declaration_retention,
)
from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, open_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
    intent_json_metadata,
    intent_payload,
    intent_preview_hash,
    validate_intent_dismissal,
    validate_intent_review,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerAgentAcceptedIntentSnapshot,
    ManagerIntentAcceptedReview,
    ManagerIntentCommandReceipt,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentItemOutcome,
    ManagerIntentReview,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import PolicySnapshot, RunContext, TenantScope
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.manager_workload_catalog import MANAGER_RESULT_FACTS
from src.domain.services.standing_acceptance import (
    ACCEPT_ACTION_BY_FEATURE,
    AcceptanceBasis,
    FeatureDelegation,
    decide_standing_acceptance,
)
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.persistence.manager_accepted_snapshots import (
    decode_accepted_snapshot,
    decode_intent_dismissal,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_intent_codecs import (
    decode_intent_draft as decode_draft,
)
from src.infrastructure.persistence.manager_intent_codecs import (
    intent_review_items,
    message_intent_drafts,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources


def _json(value: Any) -> Any:
    return json.loads(json.dumps(value, default=intent_json_metadata))


def _declaration_values(item: AutonomousIntentDeclaration) -> dict[str, Any]:
    values = asdict(item)
    if item.inventory_demand_id is None:
        values.pop("inventory_demand_id")
    return values


def _hash(value: Any) -> str:
    return sha256(
        json.dumps(_json(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def _receipt(value: dict[str, Any]) -> ManagerIntentCommandReceipt:
    raw = dict(value)
    raw["created_at"] = datetime.fromisoformat(raw["created_at"])
    outcomes = []
    for saved in raw["outcomes"]:
        item = dict(saved)
        item["status"] = IntentAcceptanceStatus(item["status"])
        item["accepted_at"] = (
            datetime.fromisoformat(item["accepted_at"]) if item["accepted_at"] else None
        )
        outcomes.append(ManagerIntentItemOutcome(**item))
    return ManagerIntentCommandReceipt(**{**raw, "outcomes": tuple(outcomes)})


def _current(cur: Any, tenant_id: str, intent_id: str) -> ManagerIntentDraft:
    cur.execute(
        "SELECT r.payload FROM agent_intent_drafts d JOIN agent_intent_revisions r "
        "ON r.tenant_id=d.tenant_id AND r.intent_id=d.intent_id "
        "AND r.draft_version=d.current_version WHERE d.tenant_id=%s AND d.intent_id=%s",
        (tenant_id, intent_id),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("current private draft is unavailable")
    return decode_draft(row["payload"])


def _require_private_review_source(
    cur: Any, draft: ManagerIntentDraft, access: ConversationAccess
) -> None:
    cur.execute(
        "SELECT c.expires_at FROM agent_conversation_messages m "
        "JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id "
        "AND c.content_id=m.content_id WHERE m.tenant_id=%s AND m.conversation_id=%s "
        "AND m.message_id=%s AND m.role='user' AND c.owner_actor_id=%s",
        (access.tenant_id, draft.conversation_id, draft.source_message_id, access.actor_id),
    )
    source = cur.fetchone()
    if source is None or source["expires_at"] <= db_now(cur):
        raise PermissionDenied("private native review source retention expired")


class PostgresAutonomousManagerIntents:
    def __init__(  # noqa: PLR0913
        self,
        wakeups: PostgresManagerAgentWakeups,
        *,
        sources: PostgresManagerWorkSources,
        cases: PostgresManagerCaseRepository,
        current_policy: Callable[[Any, RunContext], PolicySnapshot],
        retention_policy_ref: str,
        retention_seconds: int,
        accepted_check_activation: Callable[[Any, str, ConversationAccess], Any] | None = None,
        standing_delegation: PostgresStandingDelegation | None = None,
    ) -> None:
        if not retention_policy_ref.strip() or not 0 < retention_seconds <= 31_536_000:
            raise InvalidValue("accepted work requires explicit operational retention")
        self._wakeups, self._processing = wakeups, wakeups._inputs._processing
        self._sources, self._cases, self._policy = sources, cases, current_policy
        self._retention_policy, self._retention_seconds = retention_policy_ref, retention_seconds
        self._metadata_access = PostgresManagerRepositoryAccess(self._processing._connect)
        self._accepted_check_activation = accepted_check_activation
        # 없으면 모든 제안이 옛 경로 그대로 검토 초안으로 남는다.
        self._standing_delegation = standing_delegation

    @staticmethod
    def _fence(cur: Any, access: ConversationAccess) -> None:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{access.tenant_id}:intent-confirm",),
        )

    def _bound(
        self, cur: Any, context: RunContext, access: ConversationAccess, *, live: bool
    ) -> Any:
        self._wakeups.validate_in_transaction(cur, access, context, lock=True)
        row = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, access.tenant_id, lock=True
        )
        if live:
            PostgresManagerAgentMessages._require_lease(cur, row, context)
        if context.policy.delegation_policy_ref != "manager-internal-v1":
            raise PermissionDenied("autonomous proposals require their actual internal policy")
        target = cur.execute(
            "SELECT target_case_id FROM agent_conversation_messages WHERE tenant_id=%s "
            "AND message_id=%s",
            (access.tenant_id, context.identity.authority_context["manager_message_id"]),
        ).fetchone()
        if target is not None and target["target_case_id"] is not None:
            raise InvalidValue("a targeted Task instruction cannot open new work")
        return row

    def _source(self, cur: Any, context: RunContext) -> Any:
        cur.execute(
            "SELECT m.*,c.expires_at AS content_expires_at,p.claim_generation,p.status "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "JOIN agent_message_processing p ON p.tenant_id=m.tenant_id AND "
            "p.message_id=m.message_id "
            "WHERE m.tenant_id=%s AND m.message_id=%s AND m.role='user'",
            (context.identity.tenant_id, context.identity.authority_context["manager_message_id"]),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("autonomous proposal private source is unavailable")
        return row

    def _draft(
        self,
        cur: Any,
        context: RunContext,
        access: ConversationAccess,
        source: Any,
        item: AutonomousIntentDeclaration,
        *,
        index: int,
        call_id: str,
        goal_id: str | None,
        now: datetime,
        expiry: datetime,
    ) -> ManagerIntentDraft:
        from src.domain.entities.manager_case import CompletionContract
        from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES

        scope = ManagerWorkScope(access.tenant_id, context.identity.store_id)
        identity = replace(
            context.identity,
            actor_id=access.actor_id,
            actor_role=access.role,
            auth_type="on_behalf_of",
            caller_actor_id=access.actor_id,
            authority_context={
                **context.identity.authority_context,
                "manager_feature_id": item.feature_id,
                **(
                    {
                        "manager_inventory_view": "demands",
                        "manager_inventory_demand_id": item.inventory_demand_id,
                    }
                    if item.inventory_demand_id
                    else {}
                ),
                **(
                    {"manager_business_date": item.business_date.isoformat()}
                    if item.business_date
                    else {}
                ),
            },
        )
        projection = self._sources.read_from_cursor(
            cur, identity, cast(TenantScope, GucTenantScope(access.tenant_id))
        )
        source_hash = _hash(projection)
        declarations = _json(_declaration_values(item))
        arguments = {
            "autonomous_declaration": declarations,
            "source_projection_json": json.dumps(
                _json(projection), sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ),
            "source_hash": source_hash,
        }
        if item.inventory_demand_id is not None:
            from src.infrastructure.persistence.demand_ledger import LedgerWriter
            from src.infrastructure.persistence.manager_inventory_goals import freeze_inventory_goal
            from src.infrastructure.persistence.stock_reservations import quantity_text

            inventory_goal = freeze_inventory_goal(
                cur,
                LedgerWriter(access.tenant_id, str(scope.store_id), access.actor_id),
                item.inventory_demand_id,
            )
            if inventory_goal is None:
                raise InvalidValue("inventory objective requires this store's unfulfilled demand")
            arguments["inventory_objective"] = {
                key: quantity_text(value) if key != "inventory_demand_id" else value
                for key, value in inventory_goal.items()
            }
        policy = context.policy
        payload_kwargs: dict[str, Any] = dict(
            kind=ManagerIntentKind.RESPONSIBILITY
            if item.kind is AutonomousIntentKind.RESPONSIBILITY
            else ManagerIntentKind.TASK,
            scope=scope,
            feature_id=item.feature_id,
            capability_ref=MANAGER_WORKLOAD_ROUTES[item.feature_id].business_capability_ref,
            objective_ref=f"private-conversation:{source['content_id']}",
            target_refs=(f"store:{scope.store_id}",),
            basis=(
                ManagerActionBasis(
                    f"manager-message:{source['message_id']}",
                    source["sequence"],
                    source["created_at"],
                    expiry,
                ),
                ManagerActionBasis(f"manager-agent-source:{source_hash}", 1, now, expiry),
            ),
            ambiguity_codes=(),
            due_at=item.due_at,
            policy=ResponsibilityPolicyBinding(
                policy.delegation_policy_ref,
                policy.delegation_policy_version,
                policy.delegation_policy_hash,
            ),
            compiled_authorization_digest=policy.compiled_authorization_digest,
            work_summary=item.work_summary,
            completion_contract=CompletionContract(
                required_facts=frozenset(
                    {
                        "inventory_target_received"
                        if item.inventory_demand_id
                        else MANAGER_RESULT_FACTS[item.feature_id]
                    }
                ),
                # A recurring round is complete when its child Case is resolved. The owner's stated
                # conditions stay as reviewed text, but no round waits for an owner confirmation.
                human_attestation_required=bool(item.completion_conditions)
                and item.schedule is None,
            ),
            observation_scope_ref=f"manager-observation:{scope.store_id}:{item.feature_id}",
            tool_arguments=arguments,
        )
        payload = (
            ManagerRecurringIntentPayload(**payload_kwargs, schedule=item.schedule)
            if item.schedule
            else ManagerIntentPayload(**payload_kwargs)
        )
        return ManagerIntentDraft(
            str(
                uuid5(
                    NAMESPACE_URL, f"manager-proposal:{context.identity.run_id}:{call_id}:{index}"
                )
            ),
            str(source["conversation_id"]),
            str(source["message_id"]),
            access.actor_id,
            index,
            1,
            source["claim_generation"],
            payload,
            now,
            expiry,
            goal_id=goal_id,
            producer_run_id=context.identity.run_id,
            producer_run_version=context.run_version,
        )

    def propose(
        self,
        context: RunContext,
        access: ConversationAccess,
        *,
        declarations: tuple[AutonomousIntentDeclaration, ...],
        goal_title: str | None,
        tool_call_id: str,
    ) -> ManagerGoalProposal:
        if not isinstance(declarations, tuple) or not 1 <= len(declarations) <= 20:
            raise InvalidValue("a proposal requires one to twenty declarations")
        if not isinstance(tool_call_id, str) or not 0 < len(tool_call_id) <= 200:
            raise InvalidValue("proposal requires its actual tool call identity")
        title = (
            normalize_summary_body(mask_identity_in_model_text(goal_title)) if goal_title else None
        )
        request_hash = _hash(
            {
                "declarations": [_declaration_values(item) for item in declarations],
                "goal_title": title,
            }
        )
        goal_id = (
            str(uuid5(NAMESPACE_URL, f"manager-goal:{context.identity.run_id}:{tool_call_id}"))
            if title
            else None
        )
        with self._processing._session(access) as cur:
            self._fence(cur, access)
            self._bound(cur, context, access, live=True)
            source = self._source(cur, context)
            cur.execute(
                "SELECT * FROM agent_manager_intent_proposals WHERE tenant_id=%s AND "
                "producer_run_id=%s AND tool_call_id=%s",
                (access.tenant_id, context.identity.run_id, tool_call_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                if prior["request_hash"] != request_hash:
                    raise ManagerContractConflict("proposal call changed its reviewed contents")
                drafts = tuple(
                    _current(cur, access.tenant_id, str(identifier))
                    for identifier in prior["intent_ids"]
                )
                return ManagerGoalProposal(
                    str(prior["goal_id"]) if prior["goal_id"] else None,
                    prior["goal_title"],
                    drafts,
                    self._standing_receipt(cur, context, access, tool_call_id),
                )
            cur.execute(
                "SELECT coalesce(max(item_index)+1,0) start FROM agent_intent_drafts WHERE "
                "tenant_id=%s AND source_message_id=%s",
                (access.tenant_id, source["message_id"]),
            )
            start = cur.fetchone()["start"]
            if start + len(declarations) > 20:
                raise InvalidValue("one private message may publish at most twenty proposals")
            now = db_now(cur)
            expiry = min(
                source["content_expires_at"],
                datetime.fromisoformat(
                    str(context.identity.authority_context["manager_input_expires_at"])
                ),
            )
            drafts = tuple(
                self._draft(
                    cur,
                    context,
                    access,
                    source,
                    item,
                    index=start + index,
                    call_id=tool_call_id,
                    goal_id=goal_id,
                    now=now,
                    expiry=expiry,
                )
                for index, item in enumerate(declarations)
            )
            cur.execute(
                "INSERT INTO agent_manager_intent_proposals(tenant_id,producer_run_id,"
                "tool_call_id,conversation_id,"
                "source_message_id,owner_actor_id,goal_id,goal_title,request_hash,intent_ids,"
                "created_at,expires_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    context.identity.run_id,
                    tool_call_id,
                    source["conversation_id"],
                    source["message_id"],
                    access.actor_id,
                    goal_id,
                    title,
                    request_hash,
                    [item.intent_id for item in drafts],
                    now,
                    expiry,
                ),
            )
            for draft in drafts:
                cur.execute(
                    "INSERT INTO agent_intent_drafts(tenant_id,intent_id,conversation_id,"
                    "owner_actor_id,"
                    "source_message_id,item_index,source_claim_generation,current_version,"
                    "created_at,expires_at,"
                    "producer_run_id,producer_run_version,producer_lease_owner,"
                    "producer_tool_call_id,goal_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        access.tenant_id,
                        draft.intent_id,
                        draft.conversation_id,
                        access.actor_id,
                        draft.source_message_id,
                        draft.item_index,
                        draft.source_claim_generation,
                        now,
                        expiry,
                        context.identity.run_id,
                        context.run_version,
                        context.lease_owner,
                        tool_call_id,
                        goal_id,
                    ),
                )
                cur.execute(
                    "INSERT INTO agent_intent_revisions(tenant_id,intent_id,draft_version,"
                    "payload,preview_hash) VALUES (%s,%s,1,%s,%s)",
                    (
                        access.tenant_id,
                        draft.intent_id,
                        Jsonb(intent_payload(draft)),
                        intent_preview_hash(draft),
                    ),
                )
            acceptance, refusal = self._accept_by_standing_delegation(
                cur, context, access, drafts, tool_call_id=tool_call_id, now=now
            )
            self._bound(cur, context, access, live=True)
            self._audit(
                cur, access, "manager_agent_propose", f"{context.identity.run_id}:{tool_call_id}"
            )
            return ManagerGoalProposal(goal_id, title, drafts, acceptance, refusal)

    @staticmethod
    def _standing_key(context: RunContext, tool_call_id: str) -> str:
        """같은 제안 호출은 항상 같은 접수 명령 키를 쓴다. 접수가 두 번 쌓이지 않게 한다."""

        digest = sha256(f"{context.identity.run_id}:{tool_call_id}".encode()).hexdigest()
        return f"standing-acceptance:{digest}"

    def _standing_receipt(
        self, cur: Any, context: RunContext, access: ConversationAccess, tool_call_id: str
    ) -> ManagerIntentCommandReceipt | None:
        cur.execute(
            "SELECT response FROM agent_intent_commands WHERE tenant_id=%s AND actor_id=%s "
            "AND idempotency_key=%s",
            (access.tenant_id, access.actor_id, self._standing_key(context, tool_call_id)),
        )
        row = cur.fetchone()
        return None if row is None else _receipt(row["response"])

    def _accept_by_standing_delegation(
        self,
        cur: Any,
        context: RunContext,
        access: ConversationAccess,
        drafts: tuple[ManagerIntentDraft, ...],
        *,
        tool_call_id: str,
        now: datetime,
    ) -> tuple[ManagerIntentCommandReceipt | None, str | None]:
        """방금 만든 초안 묶음이 현재 위임으로 모두 덮이면 같은 트랜잭션에서 접수한다.

        위임을 읽는 장치가 없으면 옛 경로 그대로 아무것도 접수하지 않는다. 일부라도 덮이지 않으면
        묶음 전체를 검토 초안으로 두고 이유를 돌려준다.
        """

        if self._standing_delegation is None:
            return None, None
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (
                access.tenant_id,
                ["manager_message_interaction", access.actor_id],
                drafts[0].source_message_id,
            ),
        )
        selection = cur.fetchone()
        if (
            selection is not None
            and selection["value"].get("choice_required")
            and not selection["value"].get("mode")
        ):
            return None, "interaction_choice_required"
        store_id = drafts[0].payload.scope.store_id
        if store_id is None:
            raise PermissionDenied("proposal has no bound store")
        features = [draft.payload.feature_id for draft in drafts]
        readings = self._standing_delegation.read(
            cur, tenant_id=access.tenant_id, store_id=store_id, feature_ids=features, now=now
        )
        decision = decide_standing_acceptance(
            features,
            allowed_by_feature={feature: item.allowed for feature, item in readings.items()},
            forbidden_by_feature={feature: item.forbidden for feature, item in readings.items()},
        )
        if not decision.accepted:
            assert decision.refusal is not None
            return None, decision.refusal.value
        saved = tuple(_current(cur, access.tenant_id, draft.intent_id) for draft in drafts)
        reviews = tuple(
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            )
            for draft in saved
        )
        receipt = self._accept_in_transaction(
            cur,
            access,
            saved,
            reviews,
            idempotency_key=self._standing_key(context, tool_call_id),
            request_hash=_hash(
                [
                    {
                        k: v
                        for k, v in asdict(value).items()
                        if k != "interaction_mode" or v is not None
                    }
                    for value in reviews
                ]
            ),
            delegation=readings,
        )
        return receipt, None

    def get(
        self, intent_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerIntentDraft | None:
        with self._processing._session(access) as cur:
            cur.execute(
                "SELECT conversation_id FROM agent_intent_drafts WHERE tenant_id=%s AND "
                "intent_id=%s",
                (access.tenant_id, intent_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            self._processing._load(cur, str(row["conversation_id"]), access, now=db_now(cur))
            return _current(cur, access.tenant_id, intent_id)

    def review_drafts(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> tuple[ManagerIntentReviewItem, ...] | None:
        with self._processing._session(access) as cur:
            cur.execute(
                "SELECT conversation_id FROM agent_conversation_messages WHERE tenant_id=%s "
                "AND message_id=%s",
                (access.tenant_id, message_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            self._processing._load(cur, str(row["conversation_id"]), access, now=db_now(cur))
            drafts = message_intent_drafts(cur, access.tenant_id, message_id)
            items = intent_review_items(cur, access.tenant_id, drafts)
            return tuple(
                replace(item, business_date=date.fromisoformat(day))
                if (
                    day := (item.draft.payload.tool_arguments or {})
                    .get("autonomous_declaration", {})
                    .get("business_date")
                )
                else item
                for item in items
            )

    @staticmethod
    def _inventory_effect(
        cur: Any,
        draft: ManagerIntentDraft,
        access: ConversationAccess,
        store_id: str | None,
        now: datetime,
    ) -> EffectCapability:
        from src.domain.entities.manager_inventory import (
            APPORTION_RECEIVED_STOCK_ACTION,
            REALLOCATE_PENDING_STOCK_ACTION,
        )
        from src.infrastructure.persistence.delegation_policy_repository import (
            PostgresDelegationPolicyRepository,
        )

        if draft.payload.feature_id != "F07" or not (draft.payload.tool_arguments or {}).get(
            "inventory_objective"
        ):
            return EffectCapability.PROPOSAL_ONLY
        policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
            cur,
            tenant_id=access.tenant_id,
            store_id=str(store_id),
            feature_id="F07",
            now=now,
        )
        if any(
            action in policy.allowed_a0_actions and action not in policy.forbidden_actions
            for action in (APPORTION_RECEIVED_STOCK_ACTION, REALLOCATE_PENDING_STOCK_ACTION)
        ):
            return EffectCapability.INTERNAL_WRITE
        return EffectCapability.PROPOSAL_ONLY

    @staticmethod
    def _audit(cur: Any, access: ConversationAccess, action: str, target: str) -> None:
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target) VALUES (%s,%s,%s,%s,%s)",
            (
                str(uuid5(NAMESPACE_URL, f"{access.tenant_id}:{action}:{target}")),
                access.tenant_id,
                access.actor_id,
                action,
                target,
            ),
        )

    def accepted_reviews(
        self, items: tuple[ManagerIntentReviewItem, ...], access: ConversationAccess
    ) -> tuple[ManagerIntentAcceptedReview, ...]:
        if not items:
            return ()
        with self._processing._session(access) as cur:
            output = []
            for item in items:
                self._processing._load(cur, item.draft.conversation_id, access, now=db_now(cur))
                if item.draft.payload.scope.store_id is None:
                    raise PermissionDenied("accepted review has no bound store")
                self._actor(cur, access, item.draft.payload.scope.store_id)
                cur.execute(
                    "SELECT c.response FROM agent_intent_commands c JOIN "
                    "agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND "
                    "s.command_receipt_id=c.command_receipt_id WHERE s.tenant_id=%s AND "
                    "s.intent_id=%s AND s.draft_version=%s AND s.review_hash=%s AND "
                    "s.accepted_by=%s AND s.expires_at>clock_timestamp()",
                    (
                        access.tenant_id,
                        item.draft.intent_id,
                        item.draft.version,
                        intent_preview_hash(item.draft),
                        access.actor_id,
                    ),
                )
                row = cur.fetchone()
                if row is not None:
                    receipt = _receipt(row["response"])
                    outcome = next(
                        value
                        for value in receipt.outcomes
                        if value.intent_id == item.draft.intent_id
                    )
                    output.append(ManagerIntentAcceptedReview(receipt.command_receipt_id, outcome))
            return tuple(output)

    def review_details(
        self, drafts: tuple[ManagerIntentDraft, ...], access: ConversationAccess, *, now: datetime
    ) -> Mapping[str, ManagerIntentPrivateReviewDetails]:
        output: dict[str, ManagerIntentPrivateReviewDetails] = {}
        with self._processing._session(access) as cur:
            for supplied in drafts:
                current = _current(cur, access.tenant_id, supplied.intent_id)
                if current.owner_actor_id != access.actor_id or intent_preview_hash(
                    current
                ) != intent_preview_hash(supplied):
                    raise PermissionDenied(
                        "private review metadata differs from its current owner/review"
                    )
                conversation = self._processing._load(
                    cur, current.conversation_id, access, now=db_now(cur), lock=True
                )
                if conversation.expires_at <= db_now(cur):
                    raise PermissionDenied("private native review conversation retention expired")
                store_id = current.payload.scope.store_id
                if store_id is None:
                    raise PermissionDenied("private native review has no bound store")
                self._actor(cur, access, store_id)
                if current.expires_at <= db_now(cur):
                    raise PermissionDenied("private native review has expired")
                if current.producer_run_id is None:
                    output[current.intent_id] = ManagerIntentPrivateReviewDetails()
                    continue
                _require_private_review_source(cur, current, access)
                payload = current.payload
                cur.execute(
                    "SELECT s.payload FROM agent_accepted_intent_snapshots s "
                    "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
                    "AND l.snapshot_id=s.snapshot_id AND l.command_receipt_id=s.command_receipt_id "
                    "AND l.case_id=s.case_id AND l.producer_run_id=s.producer_run_id "
                    "WHERE s.tenant_id=%s AND s.intent_id=%s AND s.draft_version=%s "
                    "AND s.accepted_by=%s AND s.producer_kind='agent' "
                    "AND s.expires_at>clock_timestamp()",
                    (access.tenant_id, current.intent_id, current.version, access.actor_id),
                )
                accepted = cur.fetchone()
                title = None
                if accepted is not None:
                    snapshot = decode_accepted_snapshot(accepted["payload"])
                    if (
                        snapshot.review_hash != intent_preview_hash(current)
                        or snapshot.scope != current.payload.scope
                        or snapshot.accepted_by != access.actor_id
                        or not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
                        or snapshot.goal_id != current.goal_id
                    ):
                        raise PermissionDenied(
                            "private accepted metadata differs from its reviewed snapshot"
                        )
                    payload = snapshot.reviewed_payload
                    if snapshot.goal_id is not None:
                        cur.execute(
                            "SELECT title FROM manager_goals WHERE tenant_id=%s AND goal_id=%s "
                            "AND store_id=%s AND accepted_by=%s AND command_receipt_id=%s "
                            "AND producer_run_id=%s AND expires_at>clock_timestamp()",
                            (
                                access.tenant_id,
                                snapshot.goal_id,
                                store_id,
                                access.actor_id,
                                snapshot.command_receipt_id,
                                snapshot.producer_run_id,
                            ),
                        )
                        goal = cur.fetchone()
                        if goal is None:
                            raise PermissionDenied("private accepted goal metadata is unavailable")
                        title = goal["title"]
                else:
                    cur.execute(
                        "SELECT p.goal_title FROM agent_manager_intent_proposals p "
                        "WHERE p.tenant_id=%s AND p.producer_run_id=%s AND p.owner_actor_id=%s "
                        "AND p.source_message_id=%s AND p.goal_id IS NOT DISTINCT FROM %s::uuid "
                        "AND %s::uuid=ANY(p.intent_ids) AND p.expires_at>clock_timestamp()",
                        (
                            access.tenant_id,
                            current.producer_run_id,
                            access.actor_id,
                            current.source_message_id,
                            current.goal_id,
                            current.intent_id,
                        ),
                    )
                    original = cur.fetchone()
                    if original is None:
                        raise PermissionDenied("private original proposal metadata is unavailable")
                    title = original["goal_title"]
                declaration = (payload.tool_arguments or {}).get("autonomous_declaration", {})
                conditions = declaration.get("completion_conditions")
                if not isinstance(conditions, list) or any(
                    not isinstance(value, str) for value in conditions
                ):
                    raise PermissionDenied("private declared completion conditions are unavailable")
                output[current.intent_id] = ManagerIntentPrivateReviewDetails(
                    title, tuple(conditions)
                )
            return output

    def _actor(self, cur: Any, access: ConversationAccess, store_id: str) -> Any:

        scope = ManagerWorkScope(access.tenant_id, store_id)
        cur.execute(
            "SELECT id::text,statement_timestamp() now FROM tenant_memberships WHERE "
            "tenant_id=%s AND user_id=%s AND role=%s AND status='active' ORDER BY id LIMIT 1 "
            "FOR SHARE",
            (access.tenant_id, access.actor_id, access.role),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("current human membership is unavailable")
        from src.domain.interfaces.ports import ManagerRepositoryActor

        actor = ManagerRepositoryActor(
            access.tenant_id, access.actor_id, "human", f"membership:{row['id']}", row["now"], 0
        )
        self._metadata_access.bind_in_transaction(cur, scope, actor)
        return actor

    def confirm(
        self,
        reviews: tuple[ManagerIntentReview, ...],
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt:
        if (
            not isinstance(reviews, tuple)
            or not 1 <= len(reviews) <= 20
            or len({r.intent_id for r in reviews}) != len(reviews)
        ):
            raise InvalidValue("acceptance requires one to twenty unique exact reviews")
        request_hash = _hash(
            [
                {k: v for k, v in asdict(value).items() if k != "interaction_mode" or v is not None}
                for value in reviews
            ]
        )
        with self._processing._session(access) as cur:
            self._fence(cur, access)
            cur.execute(
                "SELECT response,request_hash,signing_store_id FROM agent_intent_commands "
                "WHERE tenant_id=%s AND actor_id=%s AND idempotency_key=%s",
                (access.tenant_id, access.actor_id, idempotency_key),
            )
            prior = cur.fetchone()
            if prior is not None:
                self._actor(cur, access, str(prior["signing_store_id"]))
                if prior["request_hash"] != request_hash:
                    raise ManagerContractConflict("acceptance key changed its exact reviews")
                return _receipt(prior["response"])
            drafts = tuple(_current(cur, access.tenant_id, value.intent_id) for value in reviews)
            if (
                any(d.producer_run_id is None for d in drafts)
                or len({d.producer_run_id for d in drafts}) != 1
                or len({d.payload.scope.store_id for d in drafts}) != 1
            ):
                raise InvalidValue("autonomous acceptance requires one bound source run and store")
            return self._accept_in_transaction(
                cur,
                access,
                drafts,
                reviews,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                delegation=None,
            )

    def _accept_in_transaction(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        drafts: tuple[ManagerIntentDraft, ...],
        reviews: tuple[ManagerIntentReview, ...],
        *,
        idempotency_key: str,
        request_hash: str,
        delegation: Mapping[str, FeatureDelegation] | None,
    ) -> ManagerIntentCommandReceipt:
        """초안 묶음을 접수해 업무로 만든다. 사람의 검토 접수와 위임 접수가 같은 코드를 쓴다.

        `delegation`이 없으면 사람이 검토한 접수이고, 있으면 기능별 위임 근거를 snapshot에 남긴다.
        """

        store_id = drafts[0].payload.scope.store_id
        assert store_id is not None
        self._actor(cur, access, store_id)
        for goal_id in {draft.goal_id for draft in drafts if draft.goal_id is not None}:
            cur.execute(
                "SELECT intent_id::text FROM agent_intent_drafts WHERE tenant_id=%s AND "
                "goal_id=%s ORDER BY item_index",
                (access.tenant_id, goal_id),
            )
            required = tuple(row["intent_id"] for row in cur.fetchall())
            reviewed = tuple(d.intent_id for d in drafts if d.goal_id == goal_id)
            require_complete_goal_review(required, reviewed)
        cur.execute(
            "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (access.tenant_id, drafts[0].producer_run_id),
        )
        run_row = cur.fetchone()
        if run_row is None:
            raise PermissionDenied("accepted declarations have no source run")
        context = PostgresManagerAgentMessages._context(run_row)
        self._bound(cur, context, access, live=False)
        current = self._policy(cur, context)
        now = db_now(cur)
        for draft, review in zip(drafts, reviews, strict=True):
            self._processing._load(
                cur, draft.conversation_id, access, now=now, lock=True, write=True
            )
            validate_intent_review(
                draft,
                access=access,
                expected_version=review.expected_version,
                preview_hash=review.preview_hash,
                resolved_target_refs=review.resolved_target_refs,
                now=now,
            )
            if review.draft_version != draft.version:
                raise ManagerContractConflict("reviewed draft version changed")
            if (
                draft.payload.policy
                != ResponsibilityPolicyBinding(
                    current.delegation_policy_ref,
                    current.delegation_policy_version,
                    current.delegation_policy_hash,
                )
                or draft.payload.compiled_authorization_digest
                != current.compiled_authorization_digest
            ):
                raise ManagerContractConflict("current manager policy changed after review")
            identity = replace(
                context.identity,
                actor_id=access.actor_id,
                actor_role=access.role,
                auth_type="on_behalf_of",
                caller_actor_id=access.actor_id,
                authority_context={
                    **context.identity.authority_context,
                    "manager_feature_id": draft.payload.feature_id,
                    **(
                        {
                            "manager_inventory_view": "demands",
                            "manager_inventory_demand_id": (draft.payload.tool_arguments or {})[
                                "autonomous_declaration"
                            ]["inventory_demand_id"],
                        }
                        if (draft.payload.tool_arguments or {})
                        .get("autonomous_declaration", {})
                        .get("inventory_demand_id")
                        else {}
                    ),
                    **(
                        {
                            "manager_business_date": draft.payload.tool_arguments[
                                "autonomous_declaration"
                            ]["business_date"]
                        }
                        if draft.payload.tool_arguments
                        and draft.payload.tool_arguments["autonomous_declaration"].get(
                            "business_date"
                        )
                        else {}
                    ),
                },
            )
            projection = self._sources.read_from_cursor(
                cur, identity, cast(TenantScope, GucTenantScope(access.tenant_id))
            )
            if draft.payload.tool_arguments is None or _hash(
                projection
            ) != draft.payload.tool_arguments.get("source_hash"):
                raise ManagerContractConflict("reviewed source data changed before acceptance")
            cur.execute(
                "SELECT 1 FROM agent_intent_dismissals WHERE tenant_id=%s AND intent_id=%s",
                (access.tenant_id, draft.intent_id),
            )
            if cur.fetchone() is not None:
                raise ManagerContractConflict("a dismissed declaration cannot be accepted")
            cur.execute(
                "SELECT 1 FROM agent_accepted_intent_snapshots WHERE tenant_id=%s AND "
                "intent_id=%s AND draft_version=%s",
                (access.tenant_id, draft.intent_id, draft.version),
            )
            if cur.fetchone() is not None:
                raise ManagerContractConflict("declaration already belongs to another acceptance")
        receipt_id = str(
            uuid5(
                NAMESPACE_URL,
                f"manager-agent-confirm:{access.tenant_id}:{access.actor_id}:{idempotency_key}",
            )
        )
        expiry = now + timedelta(seconds=self._retention_seconds)
        for draft in drafts:
            require_declaration_retention(
                due_at=draft.payload.due_at,
                schedule=draft.payload.schedule
                if isinstance(draft.payload, ManagerRecurringIntentPayload)
                else None,
                accepted_at=now,
                expires_at=expiry,
            )
        outcomes = []
        for draft in drafts:
            assert draft.producer_run_version is not None
            snapshot_id = str(uuid5(UUID(draft.intent_id), f"agent-accepted:{draft.version}"))
            case_id = str(uuid5(UUID(snapshot_id), "case"))
            basis = self._acceptance_basis(delegation, draft)
            snapshot = ManagerAgentAcceptedIntentSnapshot(
                snapshot_id=snapshot_id,
                scope=draft.payload.scope,
                accepted_by=access.actor_id,
                command_receipt_id=receipt_id,
                intent_id=draft.intent_id,
                draft_version=draft.version,
                item_index=draft.item_index,
                source_message_tombstone_id=draft.source_message_id,
                review_hash=intent_preview_hash(draft),
                initial_decision_id=None,
                producer_run_id=context.identity.run_id,
                producer_run_version=draft.producer_run_version,
                case_id=case_id,
                accepted_at=now,
                expires_at=expiry,
                retention_policy_ref=self._retention_policy,
                reviewed_payload=draft.payload,
                goal_id=draft.goal_id,
                **basis,
            )
            ref = f"accepted-intent:{snapshot_id}"
            goal_ref = f"manager-goal:{draft.goal_id}" if draft.goal_id else ref
            change = open_manager_case(
                case_id=case_id,
                tenant_id=access.tenant_id,
                store_id=store_id,
                kind=ManagerCaseKind.TASK,
                feature_id=draft.payload.feature_id,
                primary_capability_id=draft.payload.capability_ref,
                contributing_capability_refs=(),
                source_type="manager_intent",
                source_ref=ref,
                source_fingerprint=sha256(ref.encode()).hexdigest(),
                goal_ref=goal_ref,
                title="맡긴 업무",
                severity=CaseSeverity.INFO,
                user_attention=UserAttention.NONE,
                next_user_action=None,
                owner_kind=CaseOwnerKind.AGENT,
                owner_ref="manager",
                due_at=draft.payload.due_at,
                next_check_at=None,
                confidence=1.0,
                confidence_basis="human_reviewed_declaration"
                if delegation is None
                else "standing_delegation_declaration",
                freshness=CaseFreshness(now, ref, expiry),
                delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
                data_source_mode=DataSourceMode.USER_INPUT,
                effect_capability=self._inventory_effect(cur, draft, access, store_id, now),
                canonical_refs=(ref,),
                run_refs=(),
                approval_refs=(),
                outbox_refs=(),
                receipt_refs=(),
                evidence_refs=(ref, f"intent-command:{receipt_id}"),
                opened_at=now,
                event_id=str(uuid5(UUID(case_id), "opened")),
                idempotency_key=ref,
                actor_type="product_user" if delegation is None else "standing_delegation",
                actor_ref=access.actor_id,
            )
            self._cases.create_in_transaction(
                cur, change, GucTenantScope(access.tenant_id), store_id=store_id
            )
            cur.execute(
                "INSERT INTO agent_accepted_intent_snapshots(tenant_id,snapshot_id,"
                "store_id,accepted_by,command_receipt_id,intent_id,draft_version,"
                "item_index,source_message_tombstone_id,review_hash,initial_decision_id,"
                "producer_run_id,producer_run_version,case_id,payload,accepted_at,"
                "expires_at,retention_policy_ref,producer_kind,goal_id,acceptance_basis,"
                "delegation_action,delegation_policy_refs,delegation_compiled_digest) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,'agent',%s,"
                "%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    snapshot_id,
                    store_id,
                    access.actor_id,
                    receipt_id,
                    draft.intent_id,
                    draft.version,
                    draft.item_index,
                    draft.source_message_id,
                    snapshot.review_hash,
                    context.identity.run_id,
                    draft.producer_run_version,
                    case_id,
                    Jsonb(_json(asdict(snapshot))),
                    now,
                    expiry,
                    self._retention_policy,
                    draft.goal_id,
                    snapshot.acceptance_basis,
                    snapshot.delegation_action,
                    list(snapshot.delegation_policy_refs)
                    if snapshot.delegation_policy_refs is not None
                    else None,
                    snapshot.delegation_compiled_digest,
                ),
            )
            from src.infrastructure.persistence.manager_interaction import (
                initialize_task_interaction,
            )

            initialize_task_interaction(
                cur,
                tenant_id=access.tenant_id,
                store_id=store_id,
                case_id=case_id,
                actor_id=access.actor_id,
                source_message_id=draft.source_message_id,
                now=now,
                expires_at=expiry,
                selected_mode=next(
                    review.interaction_mode
                    for review in reviews
                    if review.intent_id == draft.intent_id
                ),
            )
            outcomes.append(
                ManagerIntentItemOutcome(
                    draft.intent_id,
                    draft.version,
                    IntentAcceptanceStatus.ACCEPTED,
                    None,
                    snapshot_id,
                    case_id,
                    None,
                    now,
                    producer_run_id=context.identity.run_id,
                    goal_id=draft.goal_id,
                )
            )
        receipt = ManagerIntentCommandReceipt(
            receipt_id,
            access.tenant_id,
            access.actor_id,
            idempotency_key,
            request_hash,
            now,
            tuple(outcomes),
        )
        cur.execute(
            "INSERT INTO agent_intent_commands(tenant_id,command_receipt_id,actor_id,"
            "signing_store_id,idempotency_key,request_hash,response,created_at,"
            "producer_run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                receipt_id,
                access.actor_id,
                store_id,
                idempotency_key,
                request_hash,
                Jsonb(_json(asdict(receipt))),
                now,
                context.identity.run_id,
            ),
        )
        for index, outcome in enumerate(outcomes):
            cur.execute(
                "INSERT INTO agent_accepted_intent_links(tenant_id,command_receipt_id,"
                "outcome_index,snapshot_id,case_id,decision_id,producer_run_id) VALUES "
                "(%s,%s,%s,%s,%s,NULL,%s)",
                (
                    access.tenant_id,
                    receipt_id,
                    index,
                    outcome.snapshot_id,
                    outcome.case_id,
                    context.identity.run_id,
                ),
            )
        for goal_id in {d.goal_id for d in drafts if d.goal_id is not None}:
            cur.execute(
                "SELECT goal_title FROM agent_manager_intent_proposals WHERE tenant_id=%s "
                "AND goal_id=%s",
                (access.tenant_id, goal_id),
            )
            title = cur.fetchone()["goal_title"]
            count = sum(d.goal_id == goal_id for d in drafts)
            cur.execute(
                "INSERT INTO manager_goals(tenant_id,goal_id,store_id,accepted_by,title,"
                "command_receipt_id,producer_run_id,item_count,accepted_at,expires_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    goal_id,
                    store_id,
                    access.actor_id,
                    title,
                    receipt_id,
                    context.identity.run_id,
                    count,
                    now,
                    expiry,
                ),
            )
        if self._accepted_check_activation is not None:
            for outcome in outcomes:
                if outcome.snapshot_id is None:
                    raise InvalidValue("accepted check activation needs its real snapshot")
                self._accepted_check_activation(cur, outcome.snapshot_id, access)
        self._audit(
            cur,
            access,
            "manager_agent_accept" if delegation is None else "manager_agent_accept_by_delegation",
            receipt_id,
        )
        return receipt

    @staticmethod
    def _acceptance_basis(
        delegation: Mapping[str, FeatureDelegation] | None, draft: ManagerIntentDraft
    ) -> dict[str, Any]:
        """snapshot에 남길 접수 근거. 위임 접수는 그 기능의 행동과 정책 판을 함께 남긴다."""

        if delegation is None:
            return {"acceptance_basis": AcceptanceBasis.HUMAN_REVIEW.value}
        feature = draft.payload.feature_id
        reading = delegation.get(feature)
        if reading is None or feature not in ACCEPT_ACTION_BY_FEATURE:
            raise InvalidValue("a standing acceptance needs the current delegation of its feature")
        return {
            "acceptance_basis": AcceptanceBasis.STANDING_DELEGATION.value,
            "delegation_action": ACCEPT_ACTION_BY_FEATURE[feature],
            "delegation_policy_refs": reading.policy_refs,
            "delegation_compiled_digest": reading.compiled_digest,
        }

    def dismiss(
        self,
        request: ManagerIntentDismissRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal:
        request_hash = _hash(asdict(request))
        with self._processing._session(access) as cur:
            self._fence(cur, access)
            cur.execute(
                "SELECT * FROM agent_intent_dismissals WHERE tenant_id=%s AND "
                "owner_actor_id=%s AND idempotency_key=%s",
                (access.tenant_id, access.actor_id, idempotency_key),
            )
            prior = cur.fetchone()
            if prior is not None:
                if prior["request_hash"] != request_hash:
                    raise ManagerContractConflict("dismissal key changed its review")
                return decode_intent_dismissal(prior)
            draft = _current(cur, access.tenant_id, request.intent_id)
            self._processing._load(
                cur, draft.conversation_id, access, now=db_now(cur), lock=True, write=True
            )
            now = db_now(cur)
            validate_intent_dismissal(
                draft,
                access=access,
                expected_version=request.expected_version,
                preview_hash=request.preview_hash,
                now=now,
            )
            if request.draft_version != draft.version:
                raise ManagerContractConflict("dismissed draft version changed")
            assert draft.payload.scope.store_id is not None
            self._actor(cur, access, draft.payload.scope.store_id)
            cur.execute(
                "SELECT 1 FROM agent_accepted_intent_snapshots WHERE tenant_id=%s AND intent_id=%s",
                (access.tenant_id, draft.intent_id),
            )
            if cur.fetchone() is not None:
                raise ManagerContractConflict("accepted work cannot be dismissed")
            cur.execute(
                "SELECT * FROM agent_intent_dismissals WHERE tenant_id=%s AND intent_id=%s",
                (access.tenant_id, draft.intent_id),
            )
            existing = cur.fetchone()
            if existing is not None:
                # 같은 초안을 새 키로 다시 기각해도 처음 기각 기록으로 수렴한다.
                return decode_intent_dismissal(existing)
            identifier = str(
                uuid5(
                    NAMESPACE_URL,
                    f"manager-agent-dismiss:{access.tenant_id}:{access.actor_id}:{idempotency_key}",
                )
            )
            result = ManagerIntentDismissal(
                identifier,
                access.tenant_id,
                access.actor_id,
                draft.intent_id,
                draft.version,
                idempotency_key,
                request_hash,
                now,
            )
            cur.execute(
                "INSERT INTO agent_intent_dismissals(tenant_id,dismissal_id,owner_actor_id,"
                "intent_id,draft_version,idempotency_key,request_hash,preview_hash,"
                "dismissed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    identifier,
                    access.actor_id,
                    draft.intent_id,
                    draft.version,
                    idempotency_key,
                    request_hash,
                    request.preview_hash,
                    now,
                ),
            )
            self._audit(cur, access, "manager_agent_dismiss", identifier)
            return result


if TYPE_CHECKING:
    from src.domain.interfaces.ports import AutonomousManagerIntentsPort

    def _implements_autonomous_manager_intents(
        repository: PostgresAutonomousManagerIntents,
    ) -> AutonomousManagerIntentsPort:
        return repository
