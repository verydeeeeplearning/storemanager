from __future__ import annotations

from fastapi.testclient import TestClient
from src.infrastructure.api.feature_flags import (
    Plan40FeatureFlags,
    required_plan40_flag,
)
from src.infrastructure.api.main import create_app


def test_flag_snapshot_is_fail_closed_and_ignores_retired_connector_names() -> None:
    flags = Plan40FeatureFlags.from_env(
        {
            "F08_CUSTOMER_CASES": "true",
            "F09_INCIDENTS": "unexpected",
            # 🔒 PLAN_70 Phase 2 에서 커넥터 플래그 어휘를 지웠다. 옛 이름이 환경에 남아 있어도
            #    어휘 밖의 이름이므로 켜지지 않는다.
            "CONNECTOR_GOOGLE_REVIEW_READ": "1",
            "CONNECTOR_KAKAO_EMPLOYEE_NOTIFY": "true",
        }
    )

    assert flags.enabled("F08_CUSTOMER_CASES") is True
    assert flags.enabled("F09_INCIDENTS") is False
    assert flags.enabled("CONNECTOR_GOOGLE_REVIEW_READ") is False
    assert flags.enabled("CONNECTOR_KAKAO_EMPLOYEE_NOTIFY") is False
    assert flags.enabled("UNKNOWN_FLAG") is False


def test_route_mapping_uses_exact_plan40_flags_without_generic_action_fallback() -> None:
    expected = {
        ("GET", "/v1/manager/briefings/today"): "MANAGER_BRIEFING_READ",
        ("GET", "/v1/manager/cases"): "MANAGER_CASES_READ",
        ("POST", "/v1/manager/cases/case-1/stop"): "MANAGER_CASE_CONTROLS",
        ("POST", "/v1/manager/cases/case-1/manual-result"): "MANAGER_CASE_CONTROLS",
        ("POST", "/v1/manager/policies"): "DELEGATION_POLICY_EDIT",
        ("POST", "/v1/manager/policies/F03/activate"): "DELEGATION_POLICY_EDIT",
        ("GET", "/v1/manager/connections"): "MANAGER_CASES_READ",
        # PLAN_70 Phase 6 — 활동 기록과 에이전트 질문은 업무 읽기이고, 완료 확인 기록은
        # 사람이 업무 상태를 바꾸는 제어다.
        ("GET", "/v1/manager/activity"): "MANAGER_CASES_READ",
        ("GET", "/v1/manager/questions"): "MANAGER_CASES_READ",
        ("GET", "/v1/manager/goals/progress"): "MANAGER_CASES_READ",
        ("GET", "/v1/manager/cases/case-1/completion-attestation"): "MANAGER_CASES_READ",
        ("POST", "/v1/manager/cases/case-1/completion-attestation"): "MANAGER_CASE_CONTROLS",
        # PLAN_68 대화와 intent 확정은 같은 기능이므로 플래그 1개로 함께 잠근다.
        ("POST", "/v1/manager/conversations"): "AGENT_MANAGER_CONVERSATION",
        ("GET", "/v1/manager/conversations/c-1"): "AGENT_MANAGER_CONVERSATION",
        ("POST", "/v1/manager/conversations/c-1/messages"): "AGENT_MANAGER_CONVERSATION",
        ("GET", "/v1/manager/conversations/c-1/messages"): "AGENT_MANAGER_CONVERSATION",
        ("POST", "/v1/manager/intents/confirm"): "AGENT_MANAGER_CONVERSATION",
        ("POST", "/v1/manager/intents/dismiss"): "AGENT_MANAGER_CONVERSATION",
        ("POST", "/v1/automations/x/runs"): "AUTOMATION_GRAPH_RUNS",
        ("GET", "/v1/operations/sessions/session-1"): "F02_OPERATION_SESSIONS",
        ("GET", "/v1/operations/daily-status"): "F02_OPERATION_SESSIONS",
        ("POST", "/v1/schedules/cycles"): "F03_SCHEDULE_CYCLES",
        ("POST", "/v1/vacancies/detect"): "F03_VACANCY_COORDINATION",
        ("POST", "/v1/attendance/corrections"): "F04_ATTENDANCE_CORRECTIONS",
        ("GET", "/v1/attendance/exceptions"): "F04_ATTENDANCE_CORRECTIONS",
        ("GET", "/v1/labor/close"): "F04_PAYROLL_CLOSE_READ",
        # 🔴 형제 라우트가 게이트 밖이었다(진단 A12) — 직원별 급여 행이
        #    마감 요약보다 덜 잠겨 있었다. 민감도는 그 반대다.
        ("GET", "/v1/labor/payslips"): "F04_PAYROLL_CLOSE_READ",
        ("POST", "/v1/labor/payslips"): "F04_PAYROLL_CLOSE_READ",
        ("GET", "/v1/finance/margins"): "F05_MARGIN_GUARD",
        ("POST", "/v1/finance/margin-observations"): "F05_MARGIN_GUARD",
        ("POST", "/v1/grants/opportunity-1/dossiers"): "F06_DOSSIER_ROOM",
        # 요건 확인 기록은 준비실을 여는 데만 쓰이므로 같은 플래그 뒤에 둔다(P71-F030 후보 3).
        ("POST", "/v1/grants/opportunity-1/requirement-confirmations"): "F06_DOSSIER_ROOM",
        ("POST", "/v1/order-proposals/p-1/versions"): "F07_ORDER_PROPOSALS",
        ("POST", "/v1/inventory/snapshots"): "F07_ORDER_PROPOSALS",
        ("GET", "/v1/inventory/status"): "F07_ORDER_PROPOSALS",
        ("POST", "/v1/customer-cases"): "F08_CUSTOMER_CASES",
        ("POST", "/v1/incidents/i-1/manual-attestations"): "F09_INCIDENTS",
        ("POST", "/v1/growth/campaign-opportunities/o-1/plans"): ("F10_CAMPAIGN_OPPORTUNITIES"),
        ("POST", "/v1/growth/campaigns/c-1/manual-result-attestations"): (
            "F10_CAMPAIGN_OPPORTUNITIES"
        ),
        ("GET", "/v1/growth/campaigns/c-1/observations"): ("F10_CAMPAIGN_OPPORTUNITIES"),
    }

    assert {key: required_plan40_flag(*key) for key in expected} == expected
    # 접두사 비교이므로 새 형제 경로(예: conversations-search)도 같은 플래그로 잠긴다.
    assert required_plan40_flag("GET", "/v1/manager/conversations-search") == (
        "AGENT_MANAGER_CONVERSATION"
    )
    assert required_plan40_flag("GET", "/v1/manager") is None
    # 2026-10-11 사용자 결정으로 실행 영수증 단건 조회 route를 제거했다. 게이트 분기도 함께 지워서,
    # 제거된 경로가 업무 읽기 플래그에 묶인 채 남지 않게 한다.
    assert required_plan40_flag("GET", "/v1/manager/action-receipts/r-1") is None
    assert required_plan40_flag("POST", "/v1/actions") is None
    assert required_plan40_flag("POST", "/v1/growth/campaigns/c-1/send") is None


def test_asgi_gate_blocks_disabled_feature_before_identity_or_service_lookup() -> None:
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            plan40_feature_flags=Plan40FeatureFlags({}),
        )
    )

    blocked = client.get(
        "/v1/customer-cases",
        params={"storeId": "11111111-1111-4111-8111-111111111111"},
    )
    assert blocked.status_code == 503
    assert blocked.json() == {
        "detail": "feature_disabled",
        "featureFlag": "F08_CUSTOMER_CASES",
    }
    assert client.get("/healthz").status_code == 200


def test_removed_reassign_requests_route_is_no_longer_a_case_control() -> None:
    """P71-C09 묶음 A: 재할당 요청 route가 지워졌으므로 제어 정규식이 그 이름을 갖지 않는다.

    같은 접두사의 `assign`은 계속 제어로 잠기고, 지워진 이름은 접두사 읽기 규칙으로 떨어진다.
    """
    assert required_plan40_flag("POST", "/v1/manager/cases/case-1/assign") == (
        "MANAGER_CASE_CONTROLS"
    )
    assert required_plan40_flag("POST", "/v1/manager/cases/case-1/reassign-requests") == (
        "MANAGER_CASES_READ"
    )
