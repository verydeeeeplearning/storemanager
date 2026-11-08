"""P71-R 사용자 결정 1·2: 반복 업무 회차의 완료 정의와 지원하지 않는 요청의 응답.

결정 1: 회차가 만든 자식 업무 Case가 resolved이면 그 회차를 완료로 센다. 회차마다 점주 확인을
받지 않는다. 점주가 완료 조건을 말한 반복 책임도 같다. 일회성 업무(task)와 다음 확인(check)은
이전처럼 점주 확인을 요구한다.
지원 커널 기능은 F03/F05/F06/F07이다. 그 밖의 기능 요청은 텍스트 안내로만 응답하고,
초안이나 업무를 만들지 않는다. F07 접수 지원은 외부 재고 발주 지원을 뜻하지 않는다.
"""

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_goal_progress import GoalRoundSummary
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    ManagerAgentAcceptedIntentSnapshot,
    ManagerIntentReview,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.interfaces.ports import ModelToolCall
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_goal_rounds import PostgresManagerGoalRounds

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import count, drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_goal_rounds_pg import (
    children_of,
    open_all_due_rounds,
    own_items,
    set_case,
)
from test.integration.test_manager_goal_rounds_pg import rounds_env as rounds_env
from test.integration.test_manager_native_round_graph_pg import (
    finish_the_proposal_run,
    native_services,
    tick_the_round,
)

pytestmark = pytest.mark.integration

CONDITION = "매 회차 서류를 확인합니다"


def _snapshots(env):
    rows = (
        env["admin"]
        .execute("SELECT payload FROM agent_accepted_intent_snapshots ORDER BY item_index")
        .fetchall()
    )
    snapshots = [decode_accepted_snapshot(row["payload"]) for row in rows]
    assert all(isinstance(item, ManagerAgentAcceptedIntentSnapshot) for item in snapshots)
    return snapshots


def test_only_a_recurring_responsibility_drops_the_owner_confirmation_from_its_contract(
    proposed_env,
):
    repository, _, env, _, _ = proposed_env
    now = datetime.now(UTC) + timedelta(hours=1)
    schedule = ManagerResponsibilitySchedule(
        now, now + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    proposal = propose(
        proposed_env,
        title="완료 조건이 있는 묶음",
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK, "F06", "신청 준비", completion_conditions=(CONDITION,)
            ),
            AutonomousIntentDeclaration(
                AutonomousIntentKind.RESPONSIBILITY,
                "F06",
                "매일 공고 확인",
                schedule=schedule,
                completion_conditions=(CONDITION,),
            ),
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK,
                "F06",
                "신청 응답 확인",
                due_at=now,
                completion_conditions=(CONDITION,),
            ),
        ),
    )
    repository.confirm(reviews(proposal), env["access"], idempotency_key="accept-conditions")
    task, responsibility, check = (item.reviewed_payload for item in _snapshots(env))
    assert task.completion_contract.human_attestation_required is True
    assert check.completion_contract.human_attestation_required is True
    assert responsibility.completion_contract.human_attestation_required is False, (
        "a round is complete when its child Case is resolved; no owner confirmation per round"
    )
    # 점주가 말한 조건 문장은 그대로 남는다. 바뀌는 것은 회차마다 확인을 요구하는지 여부뿐이다.
    declaration = responsibility.tool_arguments["autonomous_declaration"]
    assert declaration["completion_conditions"] == [CONDITION]


def _accept_responsibility_with_conditions(production):
    services, _, _, _, _, _, value = production
    access = value["access"]
    now = datetime.now(UTC)
    schedule = {
        "starts_at": (now - timedelta(hours=1, minutes=10)).isoformat(),
        "ends_at": (now + timedelta(days=2)).isoformat(),
        "recurrence_seconds": 3600,
        "restart_mode": "latest_only",
    }
    proposal, _ = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents",
                        {
                            "items": [
                                {
                                    "kind": "responsibility",
                                    "feature_id": "F06",
                                    "work_summary": "매시간 지원사업 준비 상태를 확인합니다.",
                                    "due_at": None,
                                    "schedule": schedule,
                                    "completion_conditions": [CONDITION],
                                }
                            ],
                            "goal_title": None,
                        },
                        "draft-responsibility",
                    ),
                ),
            ),
            ("", (ModelToolCall("manager_answer", {"text": "반복 책임 초안입니다."}, "answer"),)),
            ("반복 책임 초안입니다.", ()),
        ],
    )
    assert drive(production, proposal).termination_reason == "completed"
    identity = ProductIdentity(access.tenant_id, access.actor_id, "owner")
    [review] = services.intents.review_drafts(identity, value["message"].message_id)
    draft = review.draft
    return services.intents.confirm(
        identity,
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        idempotency_key="accept-conditioned-responsibility",
    )


def test_a_round_of_a_responsibility_with_conditions_resolves_without_an_owner_confirmation(
    production,
):
    value = production[-1]
    admin = value["admin"]
    services = native_services(production)
    outcome = _accept_responsibility_with_conditions(production).outcomes[0]
    finish_the_proposal_run(production)
    _, round_run = tick_the_round(production, services)
    [round_row] = admin.execute("SELECT * FROM agent_manager_native_rounds").fetchall()
    child_id = str(round_row["child_case_id"])
    gateway, calls = gateway_for(
        round_run,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "round-read"),)),
            ("", (ModelToolCall("record_result", {"summary": "확인했습니다."}, "round-record"),)),
            ("", (ModelToolCall("complete_case", {}, "round-complete"),)),
        ],
    )
    done = drive(round_run, gateway)
    assert done.done and len(calls) == 3
    child = admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (child_id,)
    ).fetchone()
    assert child["lifecycle"] == CaseLifecycle.RESOLVED.value
    assert count(value, "agent_manager_human_attestations") == 0, "no owner confirmation was needed"
    # 점주 목표 진척의 회차 집계가 같은 사실을 센다.
    store = value["conversation"].store_ids[0]
    identity = ProductIdentity(value["access"].tenant_id, value["access"].actor_id, "owner", store)
    answer = PostgresManagerGoalRounds(value["app"]).summaries(identity, store, (outcome.case_id,))
    assert answer == {outcome.case_id: GoalRoundSummary(recorded=1, completed=1)}
    origin = admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (outcome.case_id,)
    ).fetchone()
    assert origin["lifecycle"] == "detected", "the acceptance Case is not a round"


def test_a_round_counts_as_completed_only_when_its_child_case_is_resolved(rounds_env):
    open_all_due_rounds(rounds_env, 4)
    origin = rounds_env["due"][0]
    [child] = children_of(rounds_env, origin)
    expected = {
        "detected": 0,
        "assessing": 0,
        "planned": 0,
        "executing": 0,
        "monitoring": 0,
        "needs_takeover": 0,
        "failed": 0,
        "cancelled": 0,
        "resolved": 1,
    }
    for lifecycle, completed in expected.items():
        set_case(rounds_env, child["child"], lifecycle)
        _, items = own_items(rounds_env)
        assert items[origin].rounds == GoalRoundSummary(recorded=1, completed=completed), lifecycle
    # 점주 확인 기록은 한 건도 없었다. 완료는 자식 Case의 상태만으로 정해진다.
    assert (
        rounds_env["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_human_attestations")
        .fetchone()["n"]
        == 0
    )


def test_an_unsupported_request_gets_a_text_answer_and_no_draft_or_work(production):
    gateway, calls = gateway_for(
        production,
        [
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents",
                        {
                            "items": [
                                {
                                    "kind": "task",
                                    "feature_id": "F10",
                                    "work_summary": "홍보 캠페인 운영",
                                }
                            ],
                            "goal_title": None,
                        },
                        "unsupported-draft",
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer",
                        {"text": "이 홍보 업무는 아직 도와드릴 수 없습니다."},
                        "unsupported-answer",
                    ),
                ),
            ),
            ("안내드렸습니다.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    value = production[-1]
    assert count(value, "agent_intent_drafts") == 0
    assert count(value, "agent_manager_intent_proposals") == 0
    assert count(value, "manager_cases") == count(value, "agent_accepted_intent_snapshots") == 0
    assert count(value, "agent_manager_message_publications") == 1, "only the text guidance"
