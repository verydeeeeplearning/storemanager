"""초안 payload·초안 조회·검토 항목을 읽는 공유 함수. native 경로가 소유한다.

검토 항목의 영업일(`business_date`)은 여기서 채우지 않는다. 옛 업무 근거 표를 읽던 조회는 그 표와
함께 지웠다(migration 0292). native 제안 선언이 가진 영업일은 `review_drafts`가 채운다.

옛 단계 저장소(`manager_intent_repository`)는 PLAN70 8.4에서 지웠고, 소유자는 이 모듈이다.
이 모듈은 옛 단계 모듈을 import하지 않는다(harness 센서가 확인한다).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentReviewState,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_recurring_metadata import decode_recurring_schedule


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


def decode_intent_draft(raw: dict[str, Any]) -> ManagerIntentDraft:
    values = dict(raw)
    values["payload"] = decode_intent_payload(raw["payload"])
    values["created_at"], values["expires_at"] = (
        datetime.fromisoformat(values["created_at"]),
        datetime.fromisoformat(values["expires_at"]),
    )
    return ManagerIntentDraft(**values)


def message_intent_drafts(cur: Any, tenant: str, source: str) -> tuple[ManagerIntentDraft, ...]:
    """한 메시지에서 만든 초안의 현재 버전을 항목 순서대로 읽는다."""
    cur.execute(
        "SELECT r.payload FROM agent_intent_drafts i JOIN agent_intent_revisions r "
        "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
        "AND r.draft_version=i.current_version "
        "WHERE i.tenant_id=%s AND i.source_message_id=%s ORDER BY i.item_index",
        (tenant, source),
    )
    return tuple(decode_intent_draft(row["payload"]) for row in cur.fetchall())


def intent_review_items(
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
    items = []
    for draft in drafts:
        dismissed_at = dismissed.get(draft.intent_id)
        state = IntentReviewState.OPEN if dismissed_at is None else IntentReviewState.DISMISSED
        items.append(ManagerIntentReviewItem(draft, state, dismissed_at))
    return tuple(items)
