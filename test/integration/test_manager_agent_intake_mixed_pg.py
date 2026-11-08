"""P71-F001 혼합 요청 접수 계약: 지원 업무만 초안이 되고 미지원 업무는 텍스트 안내로 남는다.

모델은 고정 응답 대역이다. 이 시험은 모델의 분류 품질이 아니라 코드가 강제하는 계약을 고정한다.
(1) 한 메시지에서 지원 업무(F03, F05)만 검토 초안이 되고 접수 전에는 Case가 없다.
(2) 미지원 업무를 초안으로 만들려는 호출은 저장 전에 거절되어 초안 0건이다.
(3) 같은 client_message_id와 멱등 키 재전송, 같은 확인 키 재전송은 접수를 늘리지 않는다.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.evaluation.message_resend_scenario import (
    ACCEPTED_UNCHANGED,
    LINEAGE,
    MESSAGE_REPLAYED,
    NO_DISPATCH,
    NO_DUPLICATE_WORK,
    MessageResendHooks,
    resend_edge_case,
    resend_edge_script,
)
from src.infrastructure.evaluation.product_path_runner import StateProbe

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    count,
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_conversations_pg import append_text
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration

STAFFING = "다음 주 근무 공백 점검"
MARGIN = "아메리카노 마진 원인 확인"
UNSUPPORTED = "고객 불만 회복 업무"
GUIDANCE = "고객 불만 회복은 이 매니저가 지원하지 않는 업무여서 초안을 만들지 않았습니다."

#: 접수 전후로 늘거나 줄면 안 되는 저장 표. 모두 시험이 소유한 상수 식별자다.
INTAKE_TABLES = (
    "agent_conversation_messages",
    "agent_conversation_contents",
    "agent_message_processing",
    "graph_runs",
)
WORK_TABLES = (
    "agent_intent_drafts",
    "agent_manager_intent_proposals",
    "manager_cases",
    "agent_accepted_intent_snapshots",
    "agent_accepted_intent_links",
    "agent_intent_commands",
)
ACCEPTANCE_TABLES = (
    "manager_cases",
    "agent_accepted_intent_snapshots",
    "agent_accepted_intent_links",
    "agent_intent_commands",
)
EFFECT_TABLES = ("outbox", "approval_requests")


def counts(env, tables):
    assert_decision_ledger_absent(env["admin"])
    return {table: count(env, table) for table in tables}


def proposal(*items):
    return ModelToolCall(
        "manager_propose_intents", {"items": list(items), "goal_title": None}, "draft-call"
    )


def task(feature_id, summary):
    return {"kind": "task", "feature_id": feature_id, "work_summary": summary}


def mixed_transcript():
    return [
        ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
        ("", (proposal(task("F03", STAFFING), task("F05", MARGIN)),)),
        ("", (ModelToolCall("manager_answer", {"text": GUIDANCE}, "answer-one"),)),
    ]


def owner(env):
    return ProductIdentity(env["access"].tenant_id, env["access"].actor_id, "owner")


def reviews_for(items):
    return tuple(
        ManagerIntentReview(
            item.draft.intent_id,
            item.draft.version,
            item.draft.version,
            intent_preview_hash(item.draft),
            item.draft.payload.target_refs,
        )
        for item in items
    )


def succeeded_tools(env) -> list[str]:
    """도구 정책 감사 기록에서 성공으로 끝난 도구 이름을 모은다. 거절된 호출은 성공이 아니다."""
    rows = (
        env["admin"]
        .execute("SELECT diff_ref FROM audit_log WHERE action='tool_policy.record_result'")
        .fetchall()
    )
    records = [json.loads(row["diff_ref"]) for row in rows]
    return [r["tool_name"] for r in records if r.get("success") == "True"]


def published_text(production, context):
    services, env = production[0], production[-1]
    result_id = services.messages.published_answer(context)
    assert result_id
    row = (
        env["admin"]
        .execute(
            "SELECT body FROM agent_conversation_contents c JOIN agent_conversation_messages m "
            "ON m.tenant_id=c.tenant_id AND m.content_id=c.content_id WHERE m.message_id=%s",
            (result_id,),
        )
        .fetchone()
    )
    return row["body"]


def test_mixed_request_drafts_only_supported_work_and_answers_the_rest_in_text(production):
    services, _, _, _, _, context, env = production
    gateway, calls = gateway_for(production, mixed_transcript())

    assert drive(production, gateway).termination_reason == "completed"

    items = services.intents.review_drafts(owner(env), env["message"].message_id)
    assert {(item.draft.payload.feature_id, item.draft.payload.work_summary) for item in items} == {
        ("F03", STAFFING),
        ("F05", MARGIN),
    }
    assert not [i for i in items if UNSUPPORTED in i.draft.payload.work_summary]
    work = counts(env, WORK_TABLES)
    assert (work["agent_intent_drafts"], work["agent_manager_intent_proposals"]) == (2, 1)
    # 초안은 접수가 아니다. 접수 전에는 업무 Case와 접수 스냅샷과 실행 결정이 없다.
    assert {k: work[k] for k in ACCEPTANCE_TABLES} == dict.fromkeys(ACCEPTANCE_TABLES, 0)
    assert counts(env, EFFECT_TABLES) == {"outbox": 0, "approval_requests": 0}
    assert count(env, "agent_manager_message_publications") == 1
    assert published_text(production, context) == GUIDANCE
    assert sorted(succeeded_tools(env)) == [
        "manager_answer",
        "manager_grant_context",
        "manager_propose_intents",
    ]
    assert len(calls) == 3


def test_same_message_key_and_confirmation_key_never_double_accept_mixed_work(production):
    services, _, _, _, _, context, env = production
    gateway, calls = gateway_for(production, mixed_transcript())
    assert drive(production, gateway).termination_reason == "completed"
    items = services.intents.review_drafts(owner(env), env["message"].message_id)
    assert len(items) == 2

    receipt = services.intents.confirm(owner(env), reviews_for(items), idempotency_key="accept-1")
    assert len(receipt.outcomes) == 2
    accepted = counts(env, WORK_TABLES)
    assert (
        accepted["manager_cases"],
        accepted["agent_accepted_intent_snapshots"],
        accepted["agent_accepted_intent_links"],
    ) == (2, 2, 2)
    assert accepted["agent_intent_drafts"] == 2

    # 응답 유실을 가정하고 같은 확인 키로 다시 보낸다.
    again = services.intents.confirm(owner(env), reviews_for(items), idempotency_key="accept-1")
    assert again == receipt
    assert counts(env, WORK_TABLES) == accepted

    # 응답 유실을 가정하고 같은 client_message_id와 멱등 키로 메시지를 다시 보낸다.
    before_intake = counts(env, INTAKE_TABLES)
    message = env["message"]
    replay = append_text(
        env, client_message_id=message.client_message_id, now=env["now"] + timedelta(seconds=9)
    )
    assert replay == message
    assert counts(env, INTAKE_TABLES) == before_intake

    # 일꾼이 같은 메시지 run을 다시 받아도 모델 호출, 초안, Case가 늘지 않는다.
    before_calls = len(calls)
    assert drive(production, gateway).termination_reason == "completed"
    assert len(calls) == before_calls == 3
    assert counts(env, WORK_TABLES) == accepted
    assert counts(env, EFFECT_TABLES) == {"outbox": 0, "approval_requests": 0}


def test_unsupported_work_in_a_proposal_is_rejected_before_any_draft_is_stored(production):
    services, _, _, _, _, context, env = production
    gateway, calls = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            # 모델이 지원하지 않는 업무를 같은 호출에 섞어도 전체가 저장 전에 거절된다.
            ("", (proposal(task("F03", STAFFING), task("F08", UNSUPPORTED)),)),
            ("", (ModelToolCall("manager_answer", {"text": GUIDANCE}, "answer-one"),)),
        ],
    )

    assert drive(production, gateway).termination_reason == "completed"

    assert services.intents.review_drafts(owner(env), env["message"].message_id) == ()
    work = counts(env, WORK_TABLES)
    assert set(work.values()) == {0}
    assert counts(env, EFFECT_TABLES) == {"outbox": 0, "approval_requests": 0}
    assert "지원하지 않는 업무" in published_text(production, context)
    succeeded = succeeded_tools(env)
    assert "manager_propose_intents" not in succeeded and "manager_answer" in succeeded
    assert len(calls) == 3


def test_supported_retry_after_a_rejected_mixed_proposal_stores_only_supported_work(production):
    services, _, _, _, _, context, env = production
    gateway, calls = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            ("", (proposal(task("F03", STAFFING), task("F08", UNSUPPORTED)),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents", {"items": [task("F03", STAFFING)]}, "retry-call"
                    ),
                ),
            ),
            ("", (ModelToolCall("manager_answer", {"text": GUIDANCE}, "answer-one"),)),
        ],
    )

    assert drive(production, gateway).termination_reason == "completed"

    items = services.intents.review_drafts(owner(env), env["message"].message_id)
    assert [(i.draft.payload.feature_id, i.draft.payload.work_summary) for i in items] == [
        ("F03", STAFFING)
    ]
    work = counts(env, WORK_TABLES)
    assert (work["agent_intent_drafts"], work["manager_cases"]) == (1, 0)
    assert succeeded_tools(env).count("manager_propose_intents") == 1
    assert len(calls) == 4


def test_inventory_is_supported_without_accepting_or_dispatching_it(production):
    services, _, _, _, _, context, env = production
    gateway, calls = gateway_for(
        production,
        [
            ("", (proposal(task("F07", "현재 입고 상태 점검")),)),
            (
                "",
                (ModelToolCall("manager_answer", {"text": "입고 점검 초안입니다."}, "answer-one"),),
            ),
        ],
    )

    assert drive(production, gateway).termination_reason == "completed"
    items = services.intents.review_drafts(owner(env), env["message"].message_id)
    assert [(item.draft.payload.feature_id, item.draft.payload.work_summary) for item in items] == [
        ("F07", "현재 입고 상태 점검")
    ]
    assert counts(env, ACCEPTANCE_TABLES) == dict.fromkeys(ACCEPTANCE_TABLES, 0)
    assert counts(env, EFFECT_TABLES) == {"outbox": 0, "approval_requests": 0}
    assert count(env, "agent_manager_intent_proposals") == 1
    assert count(env, "agent_manager_message_publications") == 1
    assert published_text(production, context) == "입고 점검 초안입니다."
    assert sorted(succeeded_tools(env)) == ["manager_answer", "manager_propose_intents"]
    assert len(calls) == 2


CONFIRM_KEY = "accept-mixed-1"


def message_summary(receipt) -> dict[str, Any]:
    return {
        "message_id": receipt.message_id,
        "client_message_id": receipt.client_message_id,
        "sequence": receipt.sequence,
        "conversation_version": receipt.conversation_version,
        "processing_status": receipt.processing.status.value,
    }


def resend_hooks(production, *, resend=None) -> tuple[MessageResendHooks, dict[str, Any]]:
    """view-001.edge의 제품 진입점. 평가 실행기 시험과 이 시험이 같은 hook을 쓴다."""
    services, _, _, _, _, _, env = production
    gateway, calls = gateway_for(production, mixed_transcript())
    held: dict[str, Any] = {"calls": calls}

    def run_agent() -> dict[str, Any]:
        done = drive(production, gateway)
        return {"completed": done.termination_reason == "completed", "model_calls": len(calls)}

    def confirm() -> dict[str, Any]:
        if "reviews" not in held:
            items = services.intents.review_drafts(owner(env), env["message"].message_id)
            held["reviews"] = reviews_for(items)
        receipt = services.intents.confirm(owner(env), held["reviews"], idempotency_key=CONFIRM_KEY)
        return {
            "command_receipt_id": receipt.command_receipt_id,
            "outcomes": [
                {"case_id": o.case_id, "snapshot_id": o.snapshot_id} for o in receipt.outcomes
            ],
        }

    def resend_same_key() -> dict[str, Any]:
        receipt = append_text(
            env,
            client_message_id=env["message"].client_message_id,
            now=env["now"] + timedelta(seconds=9),
        )
        return message_summary(receipt)

    hooks = MessageResendHooks(
        drive_agent=run_agent,
        confirm=confirm,
        resend_message=resend or resend_same_key,
        redeliver=run_agent,
    )
    return hooks, held


def edge_script(production, hooks):
    env = production[-1]
    return resend_edge_script(
        hooks,
        tenant_id=env["access"].tenant_id,
        actor_id=env["access"].actor_id,
        store_id=production[5].identity.store_id,
        original_message=message_summary(env["message"]),
    )


def judge_directly(production, script):
    """실행기의 격리 DB 이름 가드 없이 같은 script를 같은 StateProbe로 판정한다.

    평가 실행기 경로(ProductPathScenario와 슬롯 장부)는 `storeos_plan71_eval_*` DB에서만
    돌기 때문에 test_feature_eval_manager_admission_pg.py에 있다. 여기서는 일반 PG에서
    같은 상태 단언이 실제 제품 상태로 통과하고 틀린 제품에서는 실패하는지만 확인한다.
    """
    case = resend_edge_case(canonical_ids=("F01",), dataset_content_digest="0" * 64)
    probe = StateProbe(production[-1]["admin"], case.required_assertions, None)
    script.baseline(probe)
    script.run(probe)
    script.judge(probe)
    return {ref: result.status for ref, result in probe.verdicts.items()}, case


def test_view_001_edge_state_assertions_pass_for_the_real_resend_flow(production):
    hooks, _ = resend_hooks(production)
    statuses, case = judge_directly(production, edge_script(production, hooks))

    assert statuses == dict.fromkeys(
        (MESSAGE_REPLAYED, ACCEPTED_UNCHANGED, LINEAGE, NO_DUPLICATE_WORK, NO_DISPATCH), "passed"
    )
    assert set(statuses) == set(case.required_assertions)
    env = production[-1]
    assert count(env, "agent_accepted_intent_snapshots") == count(env, "manager_cases") == 2
    # 점주 메시지 1개와 매니저 안내 답변 1개뿐이다.
    assert count(env, "agent_conversation_messages") == 2


def test_view_001_edge_fails_when_the_resend_is_stored_as_a_new_message(production):
    env = production[-1]

    def resend_as_new_message() -> dict[str, Any]:
        version = env["admin"].execute("SELECT max(version) v FROM agent_conversations").fetchone()
        receipt = append_text(
            env,
            expected_version=version["v"],
            idempotency_key="not-the-original-key",
            client_message_id=str(uuid4()),
            now=datetime.now(UTC),
        )
        return message_summary(receipt)

    hooks, _ = resend_hooks(production, resend=resend_as_new_message)
    statuses, _ = judge_directly(production, edge_script(production, hooks))

    assert statuses[MESSAGE_REPLAYED] == "failed"
    assert statuses[NO_DUPLICATE_WORK] == "failed"
    # 접수 상태 자체는 새 메시지가 건드리지 않았으므로 접수 수 단언은 이 변형과 무관하다.
    assert statuses[LINEAGE] == "passed"
