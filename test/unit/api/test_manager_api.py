from dataclasses import replace
from datetime import UTC, datetime, timedelta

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
    assert set(schema["paths"]["/v1/manager/policies/{feature_id}/versions"]) == {"get"}
    assert set(schema["paths"]["/v1/manager/policies/{feature_id}/activate"]) == {"post"}
    assert set(schema["paths"]["/v1/manager/connections"]) == {"get"}
    assert schema["components"]["schemas"]["ManagerConnectionDTO"]["properties"][
        "credential_configured"
    ]["anyOf"] == [{"type": "boolean"}, {"type": "null"}]
    assert set(schema["paths"]["/v1/manager/action-receipts/{receipt_id}"]) == {"get"}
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
