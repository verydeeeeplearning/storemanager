"""Atomic private interpretation results, with real draft/run ownership and live claim fences."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict
from datetime import date, datetime
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.types.json import Jsonb

from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    MessageProcessingStatus,
    complete_message_processing,
)
from src.domain.entities.manager_events import ManagerEvent
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
    intent_json_metadata,
    intent_payload,
    intent_preview_hash,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentReviewState,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_message_item_result import (
    ManagerMessageItemResult,
    item_result_payload,
)
from src.domain.entities.manager_next_action import (
    ManagerActionBasis,
    ManagerNextAction,
    NextActionSubjectKind,
)
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerIntentRepositoryPort, ManagerRepositoryActor
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_intent_family_repository import (
    check_family_publication,
    fence_intent_families,
    link_family_publication,
)
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.manager_recurring_metadata import decode_recurring_schedule
from src.infrastructure.persistence.wakeup_claim_repository import db_now


def decode_intent_payload(raw: dict[str, Any]) -> ManagerIntentPayload:
    payload = dict(raw)
    if payload.get("schema_version") not in (2, 3):
        raise ManagerContractConflict("legacy intent draft requires fresh operational-goal review")
    completion = dict(payload["completion_contract"])
    for field in (
        "required_facts",
        "required_internal_writes",
        "required_approvals",
        "required_external_receipts",
        "reopen_signals",
    ):
        completion[field] = frozenset(completion[field])
    completion["allowed_terminal_states"] = frozenset(
        CaseLifecycle(v) for v in completion["allowed_terminal_states"]
    )
    completion["forbidden_claims"] = tuple(completion["forbidden_claims"])
    payload["completion_contract"] = CompletionContract(**completion)
    payload["kind"] = ManagerIntentKind(payload["kind"])
    payload["scope"] = ManagerWorkScope(**payload["scope"])
    payload["policy"] = ResponsibilityPolicyBinding(**payload["policy"])
    payload["due_at"] = datetime.fromisoformat(payload["due_at"]) if payload["due_at"] else None
    payload["target_refs"], payload["ambiguity_codes"] = (
        tuple(payload["target_refs"]),
        tuple(payload["ambiguity_codes"]),
    )
    payload["basis"] = tuple(
        ManagerActionBasis(
            v["evidence_ref"],
            v["version"],
            datetime.fromisoformat(v["observed_at"]),
            datetime.fromisoformat(v["stale_after"]),
        )
        for v in payload["basis"]
    )
    if payload["schema_version"] == 3:
        schedule = decode_recurring_schedule(payload.pop("schedule"))
        return ManagerRecurringIntentPayload(**payload, schedule=schedule)
    return ManagerIntentPayload(**payload)


def _decode(raw: dict[str, Any]) -> ManagerIntentDraft:
    values = dict(raw)
    values["payload"] = decode_intent_payload(raw["payload"])
    values["created_at"], values["expires_at"] = (
        datetime.fromisoformat(values["created_at"]),
        datetime.fromisoformat(values["expires_at"]),
    )
    return ManagerIntentDraft(**values)


def insert_item_result(cur: Any, item: ManagerMessageItemResult) -> None:
    """Row columns and payload come from one serialization; the 0143 CHECK compares them."""
    payload = item_result_payload(item)
    cur.execute(
        "INSERT INTO agent_manager_message_item_results(tenant_id,conversation_id,"
        "message_id,owner_actor_id,claim_generation,item_index,disposition,"
        "reason_code,missing_inputs,producer_run_id,producer_run_version,"
        "evidence_id,input_sha256,payload,created_at,expires_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            item.tenant_id,
            item.conversation_id,
            item.message_id,
            item.owner_actor_id,
            item.claim_generation,
            item.item_index,
            item.disposition,
            item.reason_code,
            Jsonb(payload["missing_inputs"]),
            item.producer_run_id,
            item.producer_run_version,
            item.evidence_id,
            item.input_sha256,
            Jsonb(payload),
            item.created_at,
            item.expires_at,
        ),
    )


_WORK_EVIDENCE_PREFIX = "manager-work-evidence:"


def work_evidence_business_dates(
    cur: Any, tenant: str, bases: Mapping[str, Iterable[ManagerActionBasis]]
) -> dict[str, date]:
    """The date the bound work evidence names, read under the owner's RLS.

    Only the exact basis version counts, and a key whose evidence names no date or
    several dates gets none, so no caller shows a date the evidence did not fix.
    """
    basis = {
        (key, value.evidence_ref.removeprefix(_WORK_EVIDENCE_PREFIX), value.version)
        for key, values in bases.items()
        for value in values
        if value.evidence_ref.startswith(_WORK_EVIDENCE_PREFIX)
    }
    if not basis:
        return {}
    cur.execute(
        "SELECT evidence_id::text evidence_id,evidence_version,"
        "payload->>'business_date' business_date FROM agent_manager_work_evidence "
        "WHERE tenant_id=%s AND evidence_id::text=ANY(%s)",
        (tenant, sorted({evidence_id for _, evidence_id, _ in basis})),
    )
    named = {
        (row["evidence_id"], row["evidence_version"]): row["business_date"]
        for row in cur.fetchall()
    }
    found: defaultdict[str, set[str | None]] = defaultdict(set)
    for key, evidence_id, version in basis:
        found[key].add(named.get((evidence_id, version)))
    return {
        key: date.fromisoformat(only)
        for key, values in found.items()
        if len(values) == 1 and (only := next(iter(values))) is not None
    }


class PostgresManagerIntentRepository(ManagerIntentRepositoryPort):
    def __init__(
        self,
        processing: PostgresManagerMessageProcessingRepository,
        decisions: PostgresManagerDecisionRepository,
    ) -> None:
        self._processing, self._decisions = processing, decisions

    @staticmethod
    def _drafts(cur: Any, tenant: str, source: str) -> tuple[ManagerIntentDraft, ...]:
        cur.execute(
            "SELECT r.payload FROM agent_intent_drafts i JOIN agent_intent_revisions r "
            "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
            "AND r.draft_version=i.current_version "
            "WHERE i.tenant_id=%s AND i.source_message_id=%s ORDER BY i.item_index",
            (tenant, source),
        )
        return tuple(_decode(row["payload"]) for row in cur.fetchall())

    @staticmethod
    def _current(cur: Any, tenant: str, intent_id: str) -> ManagerIntentDraft:
        cur.execute(
            "SELECT r.payload FROM agent_intent_drafts i JOIN agent_intent_revisions r "
            "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
            "AND r.draft_version=i.current_version WHERE i.tenant_id=%s AND i.intent_id=%s",
            (tenant, intent_id),
        )
        return _decode(cur.fetchone()["payload"])

    @staticmethod
    def _review_items(
        cur: Any, tenant: str, drafts: tuple[ManagerIntentDraft, ...]
    ) -> tuple[ManagerIntentReviewItem, ...]:
        if not drafts:
            return ()
        cur.execute(
            "SELECT intent_id::text intent_id,dismissed_at FROM agent_intent_dismissals "
            "WHERE tenant_id=%s AND intent_id=ANY(%s::uuid[])",
            (tenant, [draft.intent_id for draft in drafts]),
        )
        dismissed = {row["intent_id"]: row["dismissed_at"] for row in cur.fetchall()}
        business_dates = PostgresManagerIntentRepository._business_dates(cur, tenant, drafts)
        items = []
        for draft in drafts:
            dismissed_at = dismissed.get(draft.intent_id)
            state = IntentReviewState.OPEN if dismissed_at is None else IntentReviewState.DISMISSED
            items.append(
                ManagerIntentReviewItem(
                    draft, state, dismissed_at, business_dates.get(draft.intent_id)
                )
            )
        return tuple(items)

    @staticmethod
    def _business_dates(
        cur: Any, tenant: str, drafts: tuple[ManagerIntentDraft, ...]
    ) -> dict[str, date]:
        return work_evidence_business_dates(
            cur, tenant, {draft.intent_id: draft.payload.basis for draft in drafts}
        )

    def get(
        self, intent_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerIntentDraft | None:
        from src.domain.entities.manager_responsibility import _uuid

        _uuid(intent_id, "intent_id")
        with self._processing._session(access) as cur:
            cur.execute(
                "SELECT conversation_id FROM agent_intent_drafts "
                "WHERE tenant_id=%s AND intent_id=%s",
                (access.tenant_id, intent_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            self._processing._load(cur, str(row["conversation_id"]), access, now=now)
            return self._current(cur, access.tenant_id, intent_id)

    def for_message(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> tuple[ManagerIntentDraft, ...]:
        with self._processing._session(access) as cur:
            self._processing._locked_processing(cur, message_id, access, now)
            return self._drafts(cur, access.tenant_id, message_id)

    def review_drafts(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> tuple[ManagerIntentReviewItem, ...] | None:
        from src.domain.entities.manager_responsibility import _uuid

        _uuid(message_id, "message_id")
        with self._processing._session(access) as cur:
            cur.execute(
                "SELECT conversation_id FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            self._processing._load(cur, str(row["conversation_id"]), access, now=now)
            drafts = self._drafts(cur, access.tenant_id, message_id)
            return self._review_items(cur, access.tenant_id, drafts)

    def publish(
        self,
        drafts: tuple[ManagerIntentDraft, ...],
        decisions: tuple[ManagerNextAction, ...],
        events: tuple[ManagerEvent, ...],
        result: ConversationMessage,
        access: ConversationAccess,
        *,
        processor_owner: str,
        expected_generation: int,
        now: datetime,
        before_publish: Callable[[Any], None] | None = None,
    ) -> tuple[ManagerIntentDraft, ...]:
        return self._publish(
            drafts,
            decisions,
            events,
            result,
            access,
            processor_owner=processor_owner,
            expected_generation=expected_generation,
            now=now,
            before_publish=before_publish,
        )

    def publish_text(
        self,
        drafts: tuple[ManagerIntentDraft, ...],
        decisions: tuple[ManagerNextAction, ...],
        events: tuple[ManagerEvent, ...],
        body: str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        expected_generation: int,
        now: datetime,
        before_publish: Callable[[Any], None] | None = None,
        item_results: tuple[ManagerMessageItemResult, ...] = (),
    ) -> tuple[ManagerIntentDraft, ...]:
        return self._publish(
            drafts,
            decisions,
            events,
            normalize_summary_body(body),
            access,
            processor_owner=processor_owner,
            expected_generation=expected_generation,
            now=now,
            before_publish=before_publish,
            item_results=item_results,
        )

    def _publish(
        self,
        drafts: tuple[ManagerIntentDraft, ...],
        decisions: tuple[ManagerNextAction, ...],
        events: tuple[ManagerEvent, ...],
        result: ConversationMessage | str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        expected_generation: int,
        now: datetime,
        before_publish: Callable[[Any], None] | None = None,
        item_results: tuple[ManagerMessageItemResult, ...] = (),
    ) -> tuple[ManagerIntentDraft, ...]:
        if (
            not isinstance(drafts, tuple)
            or not isinstance(item_results, tuple)
            or not 1 <= len(drafts) + len(item_results) <= 20
            or len(decisions) != len(drafts)
            or len(events) != len(drafts)
        ):
            raise InvalidValue(
                "interpretation needs one initial decision/audit for each bounded draft"
            )
        draft_indexes = tuple(d.item_index for d in drafts)
        if draft_indexes != tuple(sorted(draft_indexes)) or tuple(
            sorted((*draft_indexes, *(r.item_index for r in item_results)))
        ) != tuple(range(len(drafts) + len(item_results))):
            raise InvalidValue("interpretation item indexes must be contiguous and ordered")
        source = drafts[0].source_message_id if drafts else item_results[0].message_id
        binding = dict(
            drafts=[intent_payload(d) for d in drafts],
            decisions=[
                {
                    key: value
                    for key, value in asdict(d).items()
                    if key != "business_capability_ref" or value is not None
                }
                for d in decisions
            ],
            events=[asdict(e) for e in events],
            result={"body": result} if isinstance(result, str) else asdict(result),
            # Legacy all-draft publications keep their original replay hash.
            **({"items": [item_result_payload(r) for r in item_results]} if item_results else {}),
            owner=processor_owner,
            generation=expected_generation,
        )
        digest = sha256(
            json.dumps(
                binding,
                sort_keys=True,
                separators=(",", ":"),
                default=intent_json_metadata,
            ).encode()
        ).hexdigest()
        with self._processing._session(access) as cur:
            # Match confirm's order before taking conversation/processing locks.
            fence_intent_families(cur, access, self._decisions)
            conversation, receipt = self._processing._locked_processing(cur, source, access, now)
            cur.execute(
                "SELECT * FROM agent_intent_publications "
                "WHERE tenant_id=%s AND source_message_id=%s",
                (access.tenant_id, source),
            )
            replay = cur.fetchone()
            if replay:
                if (
                    replay["request_hash"] != digest
                    or receipt.status is not MessageProcessingStatus.COMPLETED
                    or (
                        not isinstance(result, str)
                        and receipt.result_message_id != result.message_id
                    )
                ):
                    raise ManagerContractConflict("interpretation publication was rebound")
                original = self._drafts(cur, access.tenant_id, source)
                if len(original) != len(drafts):
                    raise ManagerContractConflict("published review expired; fresh review required")
                # This is immutable publication replay, never another adoption.
                # The ordinary before_publish hook requires a live producer and
                # remains skipped; family linkage must still be exact.
                check_family_publication(
                    cur,
                    access,
                    original,
                    source_message_id=source,
                    item_count=len(original) + len(item_results),
                    replay=True,
                )
                return original
            family_reservation = check_family_publication(
                cur,
                access,
                drafts,
                source_message_id=source,
                item_count=len(drafts) + len(item_results),
                replay=False,
            )
            if before_publish is not None:
                before_publish(cur)
            now = db_now(cur)
            if isinstance(result, str):
                content = self._processing._prepare(cur, conversation, result, now)
                result = ConversationMessage(
                    conversation.tenant_id,
                    conversation.conversation_id,
                    str(
                        uuid5(
                            NAMESPACE_URL,
                            f"manager-answer:{access.tenant_id}:{source}:{expected_generation}",
                        )
                    ),
                    str(
                        uuid5(
                            NAMESPACE_URL,
                            f"manager-answer-client:{access.tenant_id}:{source}:{expected_generation}",
                        )
                    ),
                    conversation.last_sequence + 1,
                    "assistant",
                    content,
                    now,
                )
            # Validate before any inserts, then complete rechecks the same claim again.
            complete_message_processing(
                receipt,
                owner=processor_owner,
                generation=expected_generation,
                now=now,
                result_message_id=result.message_id,
            )
            cur.execute(
                "SELECT m.content_id,m.created_at,m.sequence,c.expires_at "
                "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
                "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
                "WHERE m.tenant_id=%s AND m.message_id=%s",
                (access.tenant_id, source),
            )
            source_row = cur.fetchone()
            if source_row is None:
                raise PermissionDenied("interpretation source content is unavailable")
            cur.execute(
                "SELECT id::text,statement_timestamp() AS now FROM tenant_memberships "
                "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
                "ORDER BY id LIMIT 1 FOR SHARE",
                (access.tenant_id, access.actor_id, access.role),
            )
            member = cur.fetchone()
            if member is None:
                raise PermissionDenied("current interpretation owner is unavailable")
            actor = ManagerRepositoryActor(
                access.tenant_id,
                access.actor_id,
                "human",
                f"membership:{member['id']}",
                member["now"],
                0,
            )
            for draft, decision, event in zip(drafts, decisions, events, strict=True):
                if (
                    draft.payload.scope.tenant_id != access.tenant_id
                    or draft.owner_actor_id != access.actor_id
                    or draft.conversation_id != conversation.conversation_id
                    or draft.source_message_id != source
                    or draft.source_claim_generation != expected_generation
                    or draft.version != 1
                    or (
                        draft.payload.scope.store_id is not None
                        and draft.payload.scope.store_id not in conversation.store_ids
                    )
                    or draft.payload.objective_ref
                    != f"private-conversation:{source_row['content_id']}"
                    or draft.expires_at > min(conversation.expires_at, source_row["expires_at"])
                    or draft.created_at > now
                    or draft.expires_at <= now
                    or decision.subject_kind is not NextActionSubjectKind.INTENT_DRAFT
                    or decision.subject_id != draft.intent_id
                    or decision.subject_version != draft.version
                    or decision.scope != draft.payload.scope
                    or decision.basis != draft.payload.basis
                ):
                    raise ManagerContractConflict(
                        "interpretation draft/source/decision binding differs"
                    )
                if not any(
                    b.evidence_ref == f"manager-message:{source}"
                    and b.version == source_row["sequence"]
                    and b.observed_at == source_row["created_at"]
                    and b.stale_after <= source_row["expires_at"]
                    for b in draft.payload.basis
                ):
                    raise ManagerContractConflict(
                        "interpretation needs its actual source message basis"
                    )
                cur.execute(
                    "INSERT INTO agent_intent_drafts(tenant_id,intent_id,conversation_id,"
                    "owner_actor_id,source_message_id,item_index,source_claim_generation,"
                    "current_version,created_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        access.tenant_id,
                        draft.intent_id,
                        draft.conversation_id,
                        draft.owner_actor_id,
                        source,
                        draft.item_index,
                        expected_generation,
                        1,
                        draft.created_at,
                        draft.expires_at,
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
                self._decisions.append_in_transaction(cur, decision, actor=actor, event=event)
            for item in item_results:
                if (
                    item.tenant_id != access.tenant_id
                    or item.owner_actor_id != access.actor_id
                    or item.conversation_id != conversation.conversation_id
                    or item.message_id != source
                    or item.claim_generation != expected_generation
                    or item.expires_at > min(conversation.expires_at, source_row["expires_at"])
                    or item.created_at > now
                ):
                    raise ManagerContractConflict("message item result binding differs")
                # Inserted while the claim is still processing; the deferred publication
                # trigger then checks that drafts and results cover every item exactly once.
                insert_item_result(cur, item)
            self._processing.complete_in_transaction(
                cur,
                source,
                access,
                result,
                owner=processor_owner,
                expected_generation=expected_generation,
                now=now,
            )
            cur.execute(
                "INSERT INTO agent_intent_publications(tenant_id,source_message_id,conversation_id,"
                "owner_actor_id,result_message_id,claim_generation,processor_owner,request_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    source,
                    conversation.conversation_id,
                    access.actor_id,
                    result.message_id,
                    expected_generation,
                    processor_owner,
                    digest,
                ),
            )
            for draft, decision in zip(drafts, decisions, strict=True):
                cur.execute(
                    "INSERT INTO agent_intent_publication_items(tenant_id,source_message_id,"
                    "item_index,intent_id,initial_decision_id) VALUES (%s,%s,%s,%s,%s)",
                    (
                        access.tenant_id,
                        source,
                        draft.item_index,
                        draft.intent_id,
                        decision.decision_id,
                    ),
                )
            # Deferred SQL defense prevents an old publisher from committing a
            # reserved draft without this link. Both persist or both roll back.
            link_family_publication(cur, access, drafts, family_reservation, self._decisions)
            self._processing._publication_horizon(
                cur,
                conversation,
                receipt,
                access,
                result,
                owner=processor_owner,
                expected_generation=expected_generation,
                expires_at=tuple(draft.expires_at for draft in drafts)
                + tuple(item.expires_at for item in item_results),
            )
            return drafts
