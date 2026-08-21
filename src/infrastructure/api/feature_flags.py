"""Fail-closed PLAN_40 feature-flag vocabulary and API route mapping."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

PLAN40_FEATURE_FLAGS = frozenset(
    {
        "MANAGER_CASES_READ",
        "MANAGER_BRIEFING_READ",
        "MANAGER_CASE_CONTROLS",
        "DELEGATION_POLICY_EDIT",
        "AUTOMATION_GRAPH_RUNS",
        "KNOWLEDGE_CORPUS_UPLOAD",
        "F02_OPERATION_SESSIONS",
        "F03_SCHEDULE_CYCLES",
        "F03_VACANCY_COORDINATION",
        "F04_ATTENDANCE_CORRECTIONS",
        "F04_PAYROLL_CLOSE_READ",
        "F05_MARGIN_GUARD",
        "F06_DOSSIER_ROOM",
        "F07_ORDER_PROPOSALS",
        "F08_CUSTOMER_CASES",
        "F09_INCIDENTS",
        "F10_CAMPAIGN_OPPORTUNITIES",
    }
)

PLAN40_CONNECTOR_FLAGS = frozenset(
    {
        "CONNECTOR_POS_READ",
        "CONNECTOR_GOOGLE_REVIEW_READ",
        "CONNECTOR_GOOGLE_REPLY_WRITE",
        "CONNECTOR_KAKAO_EMPLOYEE_NOTIFY",
        "CONNECTOR_KAKAO_CAMPAIGN_WRITE",
        "CONNECTOR_SUPPLIER_ORDER_WRITE",
        "CONNECTOR_INCIDENT_CONTACT_WRITE",
    }
)

_TRUE = frozenset({"1", "true", "on"})
_FALSE = frozenset({"", "0", "false", "off"})
_DOSSIER_CREATE_RE = re.compile(r"^/v1/grants/[^/]+/dossiers/?$")
_CASE_CONTROL_RE = re.compile(
    r"^/v1/manager/cases/[^/]+/"
    r"(?:acknowledge|assign|manual-result|reopen|stop|takeover)/?$"
)
_CAMPAIGN_RESULT_RE = re.compile(
    r"^/v1/growth/campaigns/[^/]+/(?:manual-result-attestations|observations)/?$"
)


@dataclass(frozen=True)
class Plan40FeatureFlags:
    """Explicit flag snapshot; absent and malformed values are always disabled."""

    values: Mapping[str, bool]

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Plan40FeatureFlags:
        names = PLAN40_FEATURE_FLAGS | PLAN40_CONNECTOR_FLAGS
        return cls({name: _parse_bool(env.get(name)) for name in names})

    def enabled(self, name: str) -> bool:
        if name not in PLAN40_FEATURE_FLAGS | PLAN40_CONNECTOR_FLAGS:
            return False
        return self.values.get(name) is True


def required_plan40_flag(method: str, path: str) -> str | None:
    """Return the one product flag guarding a PLAN_40 HTTP surface."""

    verb = method.upper()
    normalized = "/" + path.strip("/")

    if normalized.startswith("/v1/manager/briefings"):
        return "MANAGER_BRIEFING_READ"
    if normalized.startswith("/v1/manager/policies"):
        return "DELEGATION_POLICY_EDIT"
    if verb != "GET" and _CASE_CONTROL_RE.fullmatch(normalized):
        return "MANAGER_CASE_CONTROLS"
    if normalized.startswith("/v1/manager/cases"):
        return "MANAGER_CASES_READ"
    if normalized.startswith(("/v1/manager/connections", "/v1/manager/action-receipts")):
        return "MANAGER_CASES_READ"
    # ⚠️ `/v1/automation-inbox` 를 따로 적는다 — `"/v1/automations"` 접두사로는 안 걸린다
    #    (`automation-inbox` != `automations`). 그 한 글자 차이 때문에 자동화 검토함만
    #    게이트 밖에 있었고, 플래그가 기능을 **절반만** 끄는 상태였다(2026-08-18).
    if normalized.startswith(("/v1/agent-runs", "/v1/automations", "/v1/automation-inbox")):
        return "AUTOMATION_GRAPH_RUNS"
    # 🔒 지식 문서 업로드(PLAN_32 §3). 새 제품 표면이므로 **플래그 뒤에서** 연다 —
    #    매핑 없이 붙이면 배포 자세가 이 경로에 대해 아무것도 보증하지 않는다.
    if normalized.startswith("/v1/knowledge"):
        return "KNOWLEDGE_CORPUS_UPLOAD"
    if normalized.startswith(
        (
            "/v1/operations/daily-status",
            "/v1/operations/templates",
            "/v1/operations/sessions",
        )
    ):
        return "F02_OPERATION_SESSIONS"
    if normalized.startswith("/v1/vacancies"):
        return "F03_VACANCY_COORDINATION"
    if normalized.startswith("/v1/schedules"):
        return "F03_SCHEDULE_CYCLES"
    if normalized.startswith(("/v1/attendance/corrections", "/v1/attendance/exceptions")):
        return "F04_ATTENDANCE_CORRECTIONS"
    if normalized.startswith("/v1/labor/close"):
        return "F04_PAYROLL_CLOSE_READ"
    # 🔴 **접두사를 기능 하나 전체로 넓혔다** (PLAN_54 C2 Phase 6). 이 줄이 오래
    #    `"/v1/finance/margins"` 였는데, C2 가 새로 낸 `margin-trend`·`menu-costs`·
    #    `sales-entries` 는 그것으로 **한 글자 차이** 때문에 안 걸렸다(`margin-trend` 는
    #    `margins` 로 시작하지 않는다). 바로 위 자동화 계열이 2026-08-18 에 겪은 것과
    #    같은 함정이다 — 그때도 `automations` 접두사가 `automation-inbox` 를 놓쳤다.
    # 🔒 이제 `/v1/finance/` 전체가 F05 다. 새 재무 표면이 생기면 **기본이 잠김**이라
    #    매핑을 잊어도 게이트 밖으로 새지 않는다. 재무가 아닌 기능이 이 접두사에
    #    들어올 일이 생기면 그때 갈라라 — 지금 다섯 경로는 전부 F05 다.
    if normalized.startswith("/v1/finance/"):
        return "F05_MARGIN_GUARD"
    if normalized.startswith("/v1/grants/dossiers") or _DOSSIER_CREATE_RE.fullmatch(normalized):
        return "F06_DOSSIER_ROOM"
    if normalized.startswith(
        (
            "/v1/inventory",
            "/v1/ops/order-recommendations",
            "/v1/order-proposals",
        )
    ):
        return "F07_ORDER_PROPOSALS"
    if normalized.startswith("/v1/customer-cases"):
        return "F08_CUSTOMER_CASES"
    if normalized.startswith(("/v1/incidents", "/v1/runbooks")):
        return "F09_INCIDENTS"
    if normalized.startswith("/v1/growth/campaign-opportunities") or _CAMPAIGN_RESULT_RE.fullmatch(
        normalized
    ):
        return "F10_CAMPAIGN_OPPORTUNITIES"
    return None


def _parse_bool(value: str | None) -> bool:
    normalized = "" if value is None else value.strip().lower()
    if normalized in _TRUE:
        return True
    if normalized in _FALSE:
        return False
    return False


__all__ = [
    "PLAN40_CONNECTOR_FLAGS",
    "PLAN40_FEATURE_FLAGS",
    "Plan40FeatureFlags",
    "required_plan40_flag",
]
