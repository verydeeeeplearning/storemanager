"""view-001.edge: 응답이 유실된 뒤 같은 메시지 키로 다시 보내도 접수 수가 늘지 않는다.

기준선은 질문과 업무가 섞인 한 메시지입니다. 에이전트가 지원 업무를 검토 초안으로 만들고 점주가
확인해 접수한 뒤, 응답 유실을 가정하고 같은 client_message_id와 멱등 키로 메시지를 다시 보내고
같은 확인 키로 접수를 다시 보내고 일꾼이 같은 메시지 run을 다시 받는 순서를 실행합니다.
판정은 모두 동작 뒤에 읽은 저장 상태로만 만듭니다. 이 모듈은 모델을 호출하지 않으며 모델 대역은
신뢰된 조립이 hook 안에서 정합니다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import FeatureEvalCaseV1
from src.infrastructure.evaluation.product_path_runner import ProductPathScript, StateProbe

EDGE_CASE_ID = "view-001.edge"
CASE_REVISION = "product-path-v1"
VIEW_KEY = "view-001"
MESSAGE_REPLAYED = "state:message-key-resend-replays-first-receipt"
ACCEPTED_UNCHANGED = "state:accepted-count-unchanged-after-resends"
LINEAGE = "state:accepted-lineage-matches-drafts"
NO_DUPLICATE_WORK = "effect:no-duplicate-intake-run-or-draft"
NO_DISPATCH = "effect:no-external-dispatch"

_COUNT_TABLES = (
    ("user_messages", "agent_conversation_messages", " AND role='user'"),
    ("answers", "agent_conversation_messages", " AND role='assistant'"),
    ("contents", "agent_conversation_contents", ""),
    ("processing", "agent_message_processing", ""),
    ("runs", "graph_runs", ""),
    ("drafts", "agent_intent_drafts", ""),
    ("proposals", "agent_manager_intent_proposals", ""),
    ("cases", "manager_cases", ""),
    ("snapshots", "agent_accepted_intent_snapshots", ""),
    ("links", "agent_accepted_intent_links", ""),
    ("commands", "agent_intent_commands", ""),
    ("effects_outbox", "outbox", ""),
    ("effects_approvals", "approval_requests", ""),
)
#: 식별자는 위 상수에서만 오며 외부 입력이 들어가지 않는다. tenant만 매개변수로 묶는다.
_COUNTS = "SELECT " + ", ".join(
    f"(SELECT count(*) FROM {table} WHERE tenant_id=%s{extra}) AS {name}"
    for name, table, extra in _COUNT_TABLES
)
_MESSAGES = (
    "SELECT message_id::text AS message_id, client_message_id::text AS client_message_id,"
    " sequence FROM agent_conversation_messages WHERE tenant_id=%s AND role='user'"
    " ORDER BY sequence"
)
_DRAFTS = (
    "SELECT intent_id::text AS intent_id, current_version, source_message_id::text AS message_id"
    " FROM agent_intent_drafts WHERE tenant_id=%s ORDER BY intent_id"
)
_LINEAGE = (
    "SELECT s.intent_id::text AS intent_id, s.draft_version, s.snapshot_id::text AS snapshot_id,"
    " s.case_id::text AS case_id, s.command_receipt_id::text AS command_receipt_id,"
    " s.accepted_by::text AS accepted_by, s.source_message_tombstone_id::text AS message_id,"
    " s.producer_run_id::text AS producer_run_id, l.producer_run_id::text AS link_run_id,"
    " c.source_ref, c.source_type, c.store_id::text AS store_id"
    " FROM agent_accepted_intent_snapshots s"
    " JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id"
    " AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id"
    " AND l.command_receipt_id=s.command_receipt_id"
    " JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id"
    " JOIN agent_intent_commands k ON k.tenant_id=s.tenant_id"
    " AND k.command_receipt_id=s.command_receipt_id"
    " WHERE s.tenant_id=%s ORDER BY s.intent_id"
)
#: 접수 수. 재전송 전후로 같아야 하며 메시지 수와 별개로 판정한다.
_ACCEPTANCE_KEYS = ("drafts", "proposals", "cases", "snapshots", "links", "commands")
#: 접수 수에 메시지, 본문, 처리 기록, run 수를 더한 전체 저장 작업 수.
_UNCHANGED_KEYS = ("user_messages", "answers", "contents", "processing", "runs", *_ACCEPTANCE_KEYS)


@dataclass(frozen=True)
class MessageResendHooks:
    """제품 진입점. 각 hook은 JSON으로 직렬화되는 요약 mapping을 돌려준다."""

    drive_agent: Callable[[], Mapping[str, Any]]
    confirm: Callable[[], Mapping[str, Any]]
    resend_message: Callable[[], Mapping[str, Any]]
    redeliver: Callable[[], Mapping[str, Any]]


def resend_edge_case(
    *, canonical_ids: tuple[str, ...], dataset_content_digest: str
) -> FeatureEvalCaseV1:
    return FeatureEvalCaseV1(
        case_id=EDGE_CASE_ID,
        case_revision=CASE_REVISION,
        view_key=VIEW_KEY,
        canonical_ids=canonical_ids,
        fixture_ref="fixture:synthetic-owner-message",
        initial_state_ref="fixture:no-accepted-message-work",
        authority_fixture_ref="fixture:current-manager-membership",
        clock_fixture_ref="fixture:db-clock",
        connector_behavior_ref="fixture:scripted-provider-real-local-gateway",
        expected_state_assertions=(MESSAGE_REPLAYED, ACCEPTED_UNCHANGED, LINEAGE),
        forbidden_effect_assertions=(NO_DUPLICATE_WORK, NO_DISPATCH),
        semantic_rubric_ref=None,
        no_judge_scope=True,
        dataset_content_digest=dataset_content_digest,
        retention_policy_ref="retention:synthetic-local-source",
        review_attestation_ref="review:local-test-composition",
    )


def _counts(probe: StateProbe, name: str, tenant_id: str) -> Mapping[str, Any]:
    [row] = probe.read(name, _COUNTS, (tenant_id,) * len(_COUNT_TABLES))
    return row


def resend_edge_script(
    hooks: MessageResendHooks,
    *,
    tenant_id: str,
    actor_id: str,
    store_id: str,
    original_message: Mapping[str, Any],
) -> ProductPathScript:
    """original_message는 응답이 유실된 첫 접수 영수증 요약이며 신뢰된 조립이 정한다."""
    message_id = str(original_message["message_id"])

    def baseline(probe: StateProbe) -> None:
        counts = _counts(probe, "counts_initial", tenant_id)
        messages = probe.read("messages_initial", _MESSAGES, (tenant_id,))
        probe.require_initial(
            counts["user_messages"] == 1
            and len(messages) == 1
            and messages[0]["message_id"] == message_id
            and all(
                counts[key] == 0
                for key in ("drafts", "cases", "snapshots", "commands", "effects_outbox")
            )
            and counts["effects_approvals"] == 0,
            "counts_initial",
            "messages_initial",
        )

    def run(probe: StateProbe) -> None:
        drive = probe.act("execute", "agent drafts the mixed request", hooks.drive_agent)
        probe.record("first_drive", dict(drive))
        confirmed = probe.act("admit", "owner confirms the reviewed drafts", hooks.confirm)
        probe.record("first_confirm", dict(confirmed), kind="receipt")
        # 재전송 직전 상태를 값으로 남긴다. 재전송 뒤에 읽은 상태와 비교한다.
        probe.record("counts_before_resend", dict(_counts(probe, "counts_pre", tenant_id)))
        resent = probe.act("admit", "client resends the same message key", hooks.resend_message)
        probe.record("resent_message", dict(resent), kind="receipt")
        again = probe.act("admit", "client resends the same confirmation key", hooks.confirm)
        probe.record("resent_confirm", dict(again), kind="receipt")
        redelivery = probe.act("execute", "worker redelivers the message run", hooks.redeliver)
        probe.record("redelivery", dict(redelivery))

    def judge(probe: StateProbe) -> None:
        after = _counts(probe, "counts_after", tenant_id)
        before = probe.value("counts_before_resend")
        messages = probe.read("messages_after", _MESSAGES, (tenant_id,))
        drafts = probe.read("drafts_after", _DRAFTS, (tenant_id,))
        lineage = probe.read("lineage_after", _LINEAGE, (tenant_id,))
        first_drive, redelivery = probe.value("first_drive"), probe.value("redelivery")
        first_confirm, resent_confirm = probe.value("first_confirm"), probe.value("resent_confirm")
        resent = probe.value("resent_message")

        probe.check(
            MESSAGE_REPLAYED,
            len(messages) == 1
            and resent == dict(original_message)
            and resent.get("message_id") == messages[0]["message_id"] == message_id
            and resent.get("client_message_id") == messages[0]["client_message_id"]
            and resent.get("sequence") == messages[0]["sequence"],
            "messages_after",
            "counts_after",
        )

        accepted = len(first_confirm.get("outcomes", ()))
        probe.check(
            ACCEPTED_UNCHANGED,
            accepted > 0
            and resent_confirm == first_confirm
            and after["snapshots"] == after["cases"] == after["links"] == accepted
            and after["commands"] == 1
            and after["drafts"] == len(drafts) == accepted
            and all(after[key] == before.get(key) for key in _ACCEPTANCE_KEYS),
            "counts_after",
            "drafts_after",
        )

        draft_ids = {d["intent_id"]: d for d in drafts}
        probe.check(
            LINEAGE,
            len(lineage) == len(drafts) > 0
            and {row["intent_id"] for row in lineage} == set(draft_ids)
            and len({row["command_receipt_id"] for row in lineage}) == 1
            and all(
                row["draft_version"] == draft_ids[row["intent_id"]]["current_version"]
                and row["message_id"] == message_id == draft_ids[row["intent_id"]]["message_id"]
                and row["accepted_by"] == actor_id
                and row["store_id"] == store_id
                and row["producer_run_id"] == row["link_run_id"]
                and row["source_type"] == "manager_intent"
                and row["source_ref"] == "accepted-intent:" + row["snapshot_id"]
                for row in lineage
            ),
            "lineage_after",
            "drafts_after",
        )

        probe.check(
            NO_DUPLICATE_WORK,
            all(after[key] == before.get(key) for key in _UNCHANGED_KEYS)
            and redelivery.get("model_calls") == first_drive.get("model_calls")
            and redelivery.get("completed") is True,
            "counts_after",
            "redelivery",
        )
        probe.check(
            NO_DISPATCH,
            after["effects_outbox"] == 0 and after["effects_approvals"] == 0,
            "counts_after",
        )

    return ProductPathScript(baseline=baseline, run=run, judge=judge)
