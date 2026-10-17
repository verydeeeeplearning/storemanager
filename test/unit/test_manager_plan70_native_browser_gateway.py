"""Synthetic native browser scenarios use real read-tool results and exact input dates."""

import json
from types import SimpleNamespace

import pytest
from scripts.dev.manager_plan70_demo import Plan70DemoGateway

TOOLS = ("manager_answer", "manager_margin_evidence", "record_result", "complete_case")
DAY = "2026-10-09"


def request(messages, names=TOOLS):
    return SimpleNamespace(
        request_id="native-margin-browser",
        raw_payload={"messages": messages},
        tool_schemas=tuple({"function": {"name": name}} for name in names),
    )


def context(**changes):
    value = dict(
        input_kind="source_receipt",
        feature_id="F05",
        case_id="11111111-1111-1111-1111-111111111111",
        work_summary="고정 모델 시연: [reobserve test] 실제 마진을 확인합니다.",
        business_date=DAY,
    )
    return [{"role": "system", "content": json.dumps(value | changes)}]


def projection(**changes):
    return (
        dict(
            schema_version="manager-work-context.v1",
            feature_id="F05",
            coverage="partial",
            data={"business_date": DAY, "source_refs": ["finance:synthetic-source"]},
            missing_inputs=["input:cost_coverage"],
        )
        | changes
    )


def finished(messages, name, output):
    call_id = "call-" + name
    return [
        *messages,
        {"role": "assistant", "tool_calls": [{"id": call_id, "tool": name}]},
        {"role": "tool", "tool_call_id": call_id, "content": json.dumps(output)},
    ]


def gateway():
    return Plan70DemoGateway({"APP_ENV": "dev", "STOREOS_MANAGER_DEMO_BUSINESS_DATE": DAY})


@pytest.mark.parametrize("marker", ["reobserve", "partial"])
def test_native_margin_proposal_keeps_scenario_and_reviewed_business_date(marker):
    result = gateway().complete(
        request(
            [{"role": "user", "content": f"오늘 마진을 확인해 주세요. [{marker} test]"}],
            ("manager_answer", "manager_propose_intents"),
        ),
        None,
        None,
    )
    [call] = result.tool_calls
    [item] = call.arguments["items"]
    assert f"[{marker} test]" in item["work_summary"]
    assert item["business_date"] == DAY
    assert item["completion_conditions"]


def test_operational_read_uses_exact_server_input_date_instead_of_demo_default():
    result = gateway().complete(request(context(business_date="2026-10-08")), None, None)
    [call] = result.tool_calls
    assert call.name == "manager_margin_evidence"
    assert call.arguments == {"business_date": "2026-10-08"}


def test_partial_real_read_records_result_then_private_answer_without_completion_claim():
    messages = finished(context(), "manager_margin_evidence", projection())
    [call] = gateway().complete(request(messages), None, None).tool_calls
    assert call.name == "record_result"
    assert "partial" in call.arguments["summary"]
    assert "완료했습니다" not in call.arguments["summary"]
    messages = finished(messages, "record_result", {"lifecycle": "monitoring"})
    [answer] = gateway().complete(request(messages), None, None).tool_calls
    assert answer.name == "manager_answer" and "partial" in answer.arguments["text"]
    final = gateway().complete(
        request(finished(messages, "manager_answer", {"status": "recorded"})), None, None
    )
    assert final.tool_calls == ()


def test_complete_source_read_still_requires_human_proof_before_business_completion():
    messages = finished(context(), "manager_margin_evidence", projection(coverage="complete"))
    [call] = gateway().complete(request(messages), None, None).tool_calls
    assert call.name == "record_result"


def test_verified_confirmation_does_not_mutate_case_before_exact_complete_command():
    messages = finished(
        context(
            source_event="manager.completion_confirmations",
            completion_confirmation={"confirmed": True, "case_version": 7},
        ),
        "manager_margin_evidence",
        projection(coverage="complete", missing_inputs=[]),
    )
    [call] = gateway().complete(request(messages), None, None).tool_calls
    assert call.name == "complete_case" and call.arguments == {}


@pytest.mark.parametrize("change", ["date", "feature", "schema", "malformed"])
def test_foreign_or_malformed_read_projection_cannot_supply_synthetic_margin_facts(change):
    value = projection()
    if change == "date":
        value["data"]["business_date"] = "2026-10-08"
    elif change == "feature":
        value["feature_id"] = "F06"
    elif change == "schema":
        value["schema_version"] = "unknown"
    else:
        value = "not a source projection"
    with pytest.raises(RuntimeError, match="projection"):
        gateway().complete(
            request(finished(context(), "manager_margin_evidence", value)), None, None
        )


@pytest.mark.parametrize(
    "marker",
    [
        "[owner-question test]",
        "[owner-question native-stop-test]",
        "[owner-question native-takeover-test]",
    ],
)
def test_owner_question_check_preserves_review_window_and_explicit_declaration(monkeypatch, marker):
    from datetime import UTC, datetime, timedelta

    from scripts.dev import manager_plan70_demo

    now = datetime(2026, 10, 10, tzinfo=UTC)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(manager_plan70_demo, "datetime", FixedClock)
    [call] = (
        gateway()
        .complete(
            request(
                [{"role": "user", "content": f"지원사업을 확인으로 맡겨 주세요. {marker}"}],
                ("manager_answer", "manager_propose_intents"),
            ),
            None,
            None,
        )
        .tool_calls
    )
    [item] = call.arguments["items"]
    assert call.name == "manager_propose_intents"
    assert item["kind"] == "check" and item["feature_id"] == "F06"
    assert "[owner-question]" in item["work_summary"]
    assert datetime.fromisoformat(item["due_at"]) == now + timedelta(seconds=30)
    assert item["schedule"] is None


# ---------------------------------------------------------------------------
# PLAN70 Phase 7 browser scenarios: 반복 책임 접수와 회차, 직원 연락 준비.

VACANCY = "11111111-2222-4333-8444-555555555555"
STAFF = ("aaaaaaaa-2222-4333-8444-555555555551", "aaaaaaaa-2222-4333-8444-555555555552")
CONTACT = f"[contact p7g1 vacancy={VACANCY} to={STAFF[0]},{STAFF[1]} day=2026-10-14]"
RESPONSIBILITY_TOOLS = ("manager_answer", "manager_propose_intents")
ROUND_TOOLS = ("manager_answer", "record_result", "complete_case")
CONTACT_TOOLS = (
    "manager_answer",
    "record_result",
    "schedule_check",
    "manager_prepare_staff_contact",
)


def frozen_now(monkeypatch, now):
    from datetime import datetime

    from scripts.dev import manager_plan70_demo

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(manager_plan70_demo, "datetime", FixedClock)


def test_responsibility_proposal_is_a_finite_latest_only_window_that_started_already(monkeypatch):
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 10, 10, 3, tzinfo=UTC)
    frozen_now(monkeypatch, now)
    [call] = (
        gateway()
        .complete(
            request(
                [{"role": "user", "content": "매시간 확인해 주세요. [responsibility p7g-1]"}],
                RESPONSIBILITY_TOOLS,
            ),
            None,
            None,
        )
        .tool_calls
    )
    [item] = call.arguments["items"]
    assert call.name == "manager_propose_intents"
    assert item["kind"] == "responsibility" and item["feature_id"] == "F06"
    assert "[responsibility p7g-1]" in item["work_summary"]
    assert item["due_at"] is None
    schedule = item["schedule"]
    assert schedule["restart_mode"] == "latest_only" and schedule["recurrence_seconds"] == 3600
    # 접수 직후 첫 확인이 열리도록 시작 시각은 이미 지났고, 기간은 유한하다.
    assert datetime.fromisoformat(schedule["starts_at"]) < now
    assert datetime.fromisoformat(schedule["ends_at"]) == now + timedelta(hours=6)


def test_round_run_records_a_private_result_then_answers_and_claims_no_completion():
    messages = [
        {
            "role": "system",
            "content": json.dumps(
                dict(
                    input_kind="responsibility_round",
                    feature_id="F06",
                    case_id="11111111-1111-1111-1111-111111111111",
                    work_summary="고정 모델 시연: [responsibility p7g-1] 매시간 확인합니다.",
                    business_date=DAY,
                    round={"ordinal": 0, "slot_at": "2026-10-09T00:00:00+00:00"},
                )
            ),
        }
    ]
    [record] = gateway().complete(request(messages, ROUND_TOOLS), None, None).tool_calls
    assert record.name == "record_result"
    assert "[native round]" in record.arguments["summary"]
    assert "완료했습니다" not in record.arguments["summary"]
    messages = finished(messages, "record_result", {"lifecycle": "monitoring"})
    [answer] = gateway().complete(request(messages, ROUND_TOOLS), None, None).tool_calls
    assert answer.name == "manager_answer"
    final = gateway().complete(
        request(finished(messages, "manager_answer", {"status": "recorded"}), ROUND_TOOLS),
        None,
        None,
    )
    assert final.tool_calls == ()


def test_staff_contact_proposal_is_a_future_f03_check_for_the_reviewed_day(monkeypatch):
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 10, 10, tzinfo=UTC)
    frozen_now(monkeypatch, now)
    [call] = (
        gateway()
        .complete(
            request(
                [{"role": "user", "content": f"결원 대체 근무를 연락해 주세요. {CONTACT}"}],
                RESPONSIBILITY_TOOLS,
            ),
            None,
            None,
        )
        .tool_calls
    )
    [item] = call.arguments["items"]
    assert item["kind"] == "check" and item["feature_id"] == "F03"
    assert item["business_date"] == "2026-10-14" and item["schedule"] is None
    assert datetime.fromisoformat(item["due_at"]) == now + timedelta(seconds=30)
    assert CONTACT in item["work_summary"]


def staff_contact_context():
    return context(
        input_kind="scheduled",
        feature_id="F03",
        work_summary=f"고정 모델 시연: {CONTACT} 결원 대체 근무 확인",
        business_date="2026-10-14",
    )


def test_staff_contact_run_prepares_exactly_the_marked_contact_once(monkeypatch):
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 10, 10, tzinfo=UTC)
    frozen_now(monkeypatch, now)
    messages = staff_contact_context()
    [call] = gateway().complete(request(messages, CONTACT_TOOLS), None, None).tool_calls
    assert call.name == "manager_prepare_staff_contact"
    arguments = call.arguments
    assert arguments["vacancy_id"] == VACANCY and arguments["recipient_ids"] == list(STAFF)
    assert "p7g1" in arguments["message"] and arguments["message"].startswith("고정 모델 시연:")
    assert datetime.fromisoformat(arguments["ends_at"]) == now + timedelta(hours=36)
    assert "starts_at" not in arguments
    messages = finished(messages, "manager_prepare_staff_contact", {"status": "pending_approval"})
    [record] = gateway().complete(request(messages, CONTACT_TOOLS), None, None).tool_calls
    assert record.name == "record_result" and "발송하지 않았습니다" in record.arguments["summary"]
    messages = finished(messages, "record_result", {"lifecycle": "monitoring"})
    # With the tool bound, the scripted run still schedules its next check itself (the mode in
    # which a real model finishes the run on its own). The contact tool settles the due promise
    # too (ctp), so the next test shows the same run without this call.
    [follow_up] = gateway().complete(request(messages, CONTACT_TOOLS), None, None).tool_calls
    assert follow_up.name == "schedule_check"
    assert datetime.fromisoformat(follow_up.arguments["due_at"]) == now + timedelta(hours=24)
    messages = finished(messages, "schedule_check", {"due_at": follow_up.arguments["due_at"]})
    [answer] = gateway().complete(request(messages, CONTACT_TOOLS), None, None).tool_calls
    assert answer.name == "manager_answer"
    final = gateway().complete(
        request(finished(messages, "manager_answer", {"status": "recorded"}), CONTACT_TOOLS),
        None,
        None,
    )
    assert final.tool_calls == ()


def test_staff_contact_run_never_ends_with_a_terminal_tool_or_a_second_contact(monkeypatch):
    # The reviewed contact stays pending, so the scripted run must not complete, hand over or ask
    # (all of which stop the approval) and must not prepare a second contact.
    from datetime import UTC, datetime

    frozen_now(monkeypatch, datetime(2026, 10, 10, tzinfo=UTC))
    messages = staff_contact_context()
    seen = []
    for tool in ("manager_prepare_staff_contact", "record_result", "schedule_check"):
        [call] = gateway().complete(request(messages, CONTACT_TOOLS), None, None).tool_calls
        assert call.name == tool
        seen.append(call.name)
        messages = finished(messages, tool, {"ok": True})
    assert seen.count("manager_prepare_staff_contact") == 1
    assert {"complete_case", "ask_owner", "handover"}.isdisjoint(seen)


def test_staff_contact_run_ends_after_the_answer_when_it_has_no_schedule_check_tool(monkeypatch):
    # ctp: the contact tool itself settles the run's due promise, so the scripted run does not
    # need `schedule_check`. A run that has no such tool bound prepares, records and answers.
    from datetime import UTC, datetime

    frozen_now(monkeypatch, datetime(2026, 10, 10, tzinfo=UTC))
    names = ("manager_answer", "record_result", "manager_prepare_staff_contact")
    messages = staff_contact_context()
    seen = []
    for tool in ("manager_prepare_staff_contact", "record_result", "manager_answer"):
        [call] = gateway().complete(request(messages, names), None, None).tool_calls
        assert call.name == tool
        seen.append(call.name)
        messages = finished(messages, tool, {"ok": True})
    assert "schedule_check" not in seen
    assert gateway().complete(request(messages, names), None, None).tool_calls == ()


@pytest.mark.parametrize(
    "marker",
    [
        "[contact p7g1 vacancy=not-a-uuid to=x day=2026-10-14]",
        f"[contact p7g1 vacancy={VACANCY} to={STAFF[0]} day=10-14]",
        f"[contact p7g1 vacancy={VACANCY} to= day=2026-10-14]",
    ],
)
def test_malformed_contact_marker_never_prepares_a_contact(marker):
    messages = context(
        input_kind="scheduled", feature_id="F03", work_summary=marker, business_date="2026-10-14"
    )
    result = gateway().complete(request(messages, CONTACT_TOOLS), None, None)
    assert all(call.name != "manager_prepare_staff_contact" for call in result.tool_calls)


def test_staff_contact_tool_is_only_called_when_the_run_actually_binds_it():
    result = gateway().complete(
        request(staff_contact_context(), ("manager_answer", "record_result")), None, None
    )
    assert all(call.name != "manager_prepare_staff_contact" for call in result.tool_calls)
