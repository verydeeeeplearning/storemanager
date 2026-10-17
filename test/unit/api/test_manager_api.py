from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, NextUserAction
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.approval_action_policy import (
    ACTIVE_SNAPSHOT_SCHEMA_VERSION,
)
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    EffectCapability,
    ExecutionStatus,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import (
    _approval_expiry,
    _case_briefing_item,
    _case_summary,
    _next_approval_action,
    _opaque_ref_ids,
)
from test.manager_case_support import make_case_change


@pytest.mark.parametrize("source_type", ["manager_intent", "observation"])
def test_public_case_projections_do_not_expose_stored_private_intent_titles(source_type):
    now = datetime.now(UTC)
    case = replace(
        make_case_change(
            "11111111-1111-1111-1111-111111111111",
            "aaaaaaaa-1111-1111-1111-111111111111",
            opened_at=now,
        ).case,
        source_type=source_type,
        title="원래 접수자만 검토한 조건과 목표",
    )
    expected = "맡긴 업무" if source_type == "manager_intent" else case.title
    assert _case_summary(case, now).title == expected
    assert _case_briefing_item(case, now, store_names={case.store_id: "첫 매장"}).title == expected


def test_manager_openapi_exposes_briefing_and_bounded_case_controls() -> None:
    app = create_app(readiness_probe=lambda: [], tick_runner=lambda: {})
    schema = app.openapi()

    briefing = schema["paths"]["/v1/manager/briefings/today"]
    assert set(briefing) == {"get"}
    assert set(schema["paths"]["/v1/manager/cases"]) == {"get"}
    assert set(schema["paths"]["/v1/manager/cases/{case_id}"]) == {"get"}
    assert set(schema["paths"]["/v1/manager/cases/{case_id}/events"]) == {"get"}
    for command in (
        "acknowledge",
        "assign",
        "reopen",
        "manual-result",
        "revise-plan",
        "resume-monitoring",
    ):
        assert set(schema["paths"][f"/v1/manager/cases/{{case_id}}/{command}"]) == {"post"}
    assert set(schema["paths"]["/v1/manager/cases/{case_id}/stop"]) == {"post"}
    assert set(schema["paths"]["/v1/manager/cases/{case_id}/takeover"]) == {"post"}
    assert set(schema["paths"]["/v1/manager/policies"]) == {"get", "post"}
    assert "/v1/manager/policies/{feature_id}/versions" not in schema["paths"]
    assert set(schema["paths"]["/v1/manager/policies/{feature_id}/activate"]) == {"post"}
    # P71-F049 L2: 읽기에 더해 점주의 연결 추가(POST), 수정(PATCH), 해제(POST)가 같은 접두사에 있다.
    assert set(schema["paths"]["/v1/manager/connections"]) == {"get", "post"}
    assert set(schema["paths"]["/v1/manager/connections/{connector}/{connection_id}"]) == {"patch"}
    assert set(schema["paths"]["/v1/manager/connections/{connector}/{connection_id}/revoke"]) == {
        "post"
    }
    assert schema["components"]["schemas"]["ManagerConnectionDTO"]["properties"][
        "credential_configured"
    ]["anyOf"] == [{"type": "boolean"}, {"type": "null"}]
    # 2026-10-11 사용자 결정으로 실행 영수증 단건 조회 route를 제거했다.
    assert "/v1/manager/action-receipts/{receipt_id}" not in schema["paths"]
    assert "/v1/manager/execute" not in schema["paths"]


def test_manager_briefing_fails_closed_without_identity_or_database() -> None:
    client = TestClient(create_app(readiness_probe=lambda: [], tick_runner=lambda: {}))
    response = client.get("/v1/manager/briefings/today")
    assert response.status_code == 503
    assert response.json() == {"detail": "manager_not_configured"}

    cases = client.get("/v1/manager/cases")
    assert cases.status_code == 503
    assert cases.json() == {"detail": "manager_not_configured"}


def test_approval_expiry_only_exposes_the_active_frozen_schema() -> None:
    # 🔒 활성 버전을 리터럴로 적지 않는다 — 버전이 오르면 이 테스트가 활성 버전을
    #    legacy 로 단언하게 되고, 그때 빨개지는 것은 코드가 아니라 테스트다.
    created = datetime(2026, 7, 14, tzinfo=UTC)
    row = {
        "approval_created_at": created,
        "policy_snapshot": {"approval_thresholds": {"hitl_approval_timeout_ms": "60000"}},
    }
    expected = created + timedelta(minutes=1)
    active = ACTIVE_SNAPSHOT_SCHEMA_VERSION
    assert _approval_expiry({**row, "snapshot_schema_version": active}) == expected
    assert _approval_expiry({**row, "snapshot_schema_version": active - 1}) is None
    assert _approval_expiry({**row, "snapshot_schema_version": 1}) is None


def test_expired_runtime_approval_never_exposes_an_executable_action() -> None:
    created = datetime(2026, 7, 14, tzinfo=UTC)
    row = {
        "approval_created_at": created,
        "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        "policy_snapshot": {"approval_thresholds": {"hitl_approval_timeout_ms": "60000"}},
        "preview_hash": "a" * 64,
        "feature_id": "F06",
        "required_role": "store_mgr",
        "risk_tier": "R3",
    }

    assert _next_approval_action(row, now=created + timedelta(minutes=1)) is None


def test_case_projection_does_not_turn_a_receipt_link_into_business_completion() -> None:
    now = datetime(2026, 7, 14, 1, 30, tzinfo=UTC)
    case = replace(
        make_case_change(
            "11111111-1111-1111-1111-111111111111",
            "aaaaaaaa-1111-1111-1111-111111111111",
        ).case,
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
        receipt_refs=("receipt:normalized:1",),
    )

    summary = _case_summary(case, now)

    assert summary.execution_status is ExecutionStatus.PROVIDER_ACCEPTED
    assert "stop" not in summary.available_actions


def test_durable_case_projects_into_briefing_without_inventing_delivery() -> None:
    now = datetime(2026, 7, 14, 1, 30, tzinfo=UTC)
    case = make_case_change(
        "11111111-1111-1111-1111-111111111111",
        "aaaaaaaa-1111-1111-1111-111111111111",
    ).case

    item = _case_briefing_item(case, now, store_names={case.store_id: "성수점"})

    assert item.case_id == case.case_id
    assert item.feature_id == "F06"
    assert item.state == "detected"
    assert item.execution_status is ExecutionStatus.NOT_EXECUTED
    assert item.status_basis.value == "INTERNAL_STATE"
    assert item.store is not None and item.store.name == "성수점"
    assert item.evidence_count == 3
    assert _opaque_ref_ids(("run:one", "approval:two")) == {"one", "two"}


def test_stale_case_a1_is_demoted_and_hidden_in_briefing_and_list_projection() -> None:
    now = datetime(2026, 7, 14, 4, tzinfo=UTC)
    base = make_case_change(
        "11111111-1111-1111-1111-111111111111",
        "aaaaaaaa-1111-1111-1111-111111111111",
    ).case
    action = NextUserAction(
        kind=NextActionKind.APPROVE,
        label="review",
        choices=(),
        required_role="store_mgr",
        risk_tier=ActionRiskTier.R3,
        approval_contract=ApprovalContract.A1,
        preview_hash="b" * 64,
        expires_at=now + timedelta(hours=1),
        inaction_behavior="expires without execution",
    )
    case = replace(
        base,
        kind=ManagerCaseKind.APPROVAL,
        lifecycle=CaseLifecycle.AWAITING_APPROVAL,
        user_attention=UserAttention.DECISION,
        next_user_action=action,
        approval_refs=("approval:stale",),
        freshness=CaseFreshness(
            observed_at=now - timedelta(hours=2),
            source_watermark="stale:1",
            stale_after=now - timedelta(hours=1),
            stale_reason="source_lag",
        ),
    )

    item = _case_briefing_item(case, now, store_names={})
    summary = _case_summary(case, now)

    assert item.next_user_action is None
    assert item.user_attention == "digest"
    assert item.effect_capability is EffectCapability.BLOCKED
    assert summary.user_attention is UserAttention.DIGEST
    assert summary.effect_capability is EffectCapability.BLOCKED


def test_the_approval_card_says_what_goes_out_and_admits_when_it_cannot() -> None:
    """🔴 브리핑 승인 카드가 **없는 미리보기를 있다고 주장**하고 있었다 (PLAN_54 C3 Phase 6).

    옛 문구는 *"Agent가 실행 범위와 미리보기를 준비했습니다."* 였다. 그런데 그 미리보기를
    담을 칸이 `approval_requests` 에 없었으므로, 점주는 존재하지 않는 것을 찾게 된다.
    """

    from src.infrastructure.api.manager import _approval_work_summary

    assert _approval_work_summary("발주 확정 — 우유 12L") == "발주 확정 — 우유 12L"

    # ⚠️ 마이그레이션 이전 행은 문장을 가질 수 없다. 지어내지 않고 **없다고 말한다** —
    #    도구 이름으로 채우면 "설명이 없다" 와 "설명이 이것이다" 가 구별되지 않는다.
    for empty in (None, "", "   ", 42):
        summary = _approval_work_summary(empty)
        assert "기록되지 않은" in summary
        assert "준비했습니다" not in summary


def test_a_long_approval_sentence_is_cut_visibly_not_silently() -> None:
    """🔒 조용히 자르면 **잘린 문장이 짧은 정답처럼 보인다.**

    승인 본문 상한은 4,500자인데 카드 한 칸은 그것을 담지 못한다. 자른 사실을 문장으로
    말해야 점주가 전문을 찾아볼 수 있다.
    """

    from src.infrastructure.api.manager import (
        _APPROVAL_SUMMARY_DISPLAY_LEN,
        _approval_work_summary,
    )

    summary = _approval_work_summary("가" * 1_000)
    assert len(summary) <= _APPROVAL_SUMMARY_DISPLAY_LEN
    assert summary.endswith("(전문은 검토함에서)"), f"잘렸는데 잘렸다고 말하지 않는다: {summary!r}"
