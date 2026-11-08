"""Fail-closed PLAN_40 feature-flag vocabulary and API route mapping."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

# PLAN_70 Phase 2: 외부 커넥터 플래그 7개(`CONNECTOR_*`)는 이 어휘에서 지웠다. 켜도 게이트하는
# 라우트나 기능이 없었다. 커넥터를 구현하는 날에는 소비 지점과 함께 안전 어휘를 새로 만든다.
PLAN40_FEATURE_FLAGS = frozenset(
    {
        "MANAGER_CASES_READ",
        "MANAGER_BRIEFING_READ",
        "MANAGER_CASE_CONTROLS",
        "DELEGATION_POLICY_EDIT",
        "AUTOMATION_GRAPH_RUNS",
        "KNOWLEDGE_CORPUS_UPLOAD",
        # PLAN_68 — 매니저 대화·intent 확정 표면. 배포 자세에는 G68-PILOT 전까지 넣지 않는다.
        "AGENT_MANAGER_CONVERSATION",
        # P76-STORE-AUTH: Agent 전용 실행 권한·RLS 조립 인수 전까지 운영 목록에 넣지 않는다.
        "AGENT_REMOTE_STORE",
        # P76-EXEC-AUTH: 신원·원천·원장·실제 모델/업무 DB 인수 전까지 운영에서 닫는다.
        "AGENT_REMOTE_EXECUTION",
        # P76-PORT-AUTH: 실제 원천·모델/도구 원장·운영 조립 인수 전까지 닫는다.
        "AGENT_REMOTE_PORTS",
        # P76-DISPATCH-AUTH: 실제 예약·입력·결과 소유자와 운영 조립 인수 전까지 닫는다.
        "AGENT_REMOTE_DISPATCH",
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

_TRUE = frozenset({"1", "true", "on"})
_FALSE = frozenset({"", "0", "false", "off"})
# 준비실 생성과 요건 확인 기록은 같은 플래그 뒤에 둔다. 요건 확인은 준비실을 여는 데만
# 쓰이므로, 준비실이 닫혀 있는데 확인만 기록되는 상태를 만들지 않는다(P71-F030 후보 3).
_DOSSIER_CREATE_RE = re.compile(r"^/v1/grants/[^/]+/(?:dossiers|requirement-confirmations)/?$")
_CASE_CONTROL_RE = re.compile(
    r"^/v1/manager/cases/[^/]+/"
    r"(?:acknowledge|assign|completion-attestation|manual-result|reopen|stop|takeover)/?$"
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
        return cls({name: _parse_bool(env.get(name)) for name in PLAN40_FEATURE_FLAGS})

    def enabled(self, name: str) -> bool:
        if name not in PLAN40_FEATURE_FLAGS:
            return False
        return self.values.get(name) is True


def required_plan40_flag(method: str, path: str) -> str | None:
    """Return the one product flag guarding a PLAN_40 HTTP surface."""

    verb = method.upper()
    normalized = "/" + path.strip("/")
    if normalized.startswith("/v1/agent-runtime"):
        return "AGENT_REMOTE_PORTS"
    if normalized.startswith("/v1/manager/agent-executions"):
        return "AGENT_REMOTE_EXECUTION"

    if normalized.startswith("/v1/agent-store"):
        return "AGENT_REMOTE_STORE"

    # 🔒 PLAN_68 대화와 intent 확정은 하나의 기능이다. 대화만 열리고 확정이 닫히면
    #    사용자는 초안을 볼 수 있지만 확정하지 못한다. 따라서 두 접두사를 같은 플래그로 잠근다.
    # 대화와 GUI의 workflow 편집 및 개인 대화 모드도 같은 기능을 여는 플래그를 따른다.
    if normalized.startswith(
        (
            "/v1/manager/conversations",
            "/v1/manager/intents",
            "/v1/manager/memories",
            "/v1/manager/workflows",
            "/v1/manager/workflow-capabilities",
            "/v1/manager/interaction-default",
        )
    ):
        return "AGENT_MANAGER_CONVERSATION"
    if normalized.startswith("/v1/manager/briefings"):
        return "MANAGER_BRIEFING_READ"
    if normalized.startswith("/v1/manager/policies"):
        return "DELEGATION_POLICY_EDIT"
    if verb != "GET" and _CASE_CONTROL_RE.fullmatch(normalized):
        return "MANAGER_CASE_CONTROLS"
    if normalized.startswith("/v1/manager/cases"):
        return "MANAGER_CASES_READ"
    if normalized.startswith("/v1/manager/connections"):
        return "MANAGER_CASES_READ"
    # PLAN_70 Phase 6·7 — 활동 기록, 에이전트 질문, 목표 진척은 업무를 읽는 표면이다.
    # 업무 목록과 같은 민감도이므로 같은 플래그로 잠근다. 매핑 없이 두면 배포 자세가 이 경로를
    # 보증하지 않는다.
    # 산출물 의견 조회·답변도 질문 표면과 같은 플래그를 따른다.
    if normalized.startswith(
        (
            "/v1/manager/activity",
            "/v1/manager/questions",
            "/v1/manager/goals",
            "/v1/manager/feedback",
        )
    ):
        return "MANAGER_CASES_READ"
    # PLAN_70 Phase 7 — 반복 책임의 조회·중지는 대화에서 접수한 책임의 후속 표면이다. 접수를 여는
    # 플래그와 같은 하나로 잠가, 접수만 열리고 중지가 닫힌 상태가 생기지 않게 한다.
    if normalized.startswith(("/v1/manager/responsibilities", "/v1/manager/morning-check")):
        return "AGENT_MANAGER_CONVERSATION"
    # ⚠️ `/v1/automation-inbox` 를 따로 적는다 — `"/v1/automations"` 접두사로는 안 걸린다
    #    (`automation-inbox` != `automations`). 그 한 글자 차이 때문에 자동화 검토함만
    #    게이트 밖에 있었고, 플래그가 기능을 **절반만** 끄는 상태였다(2026-08-18).
    if normalized.startswith(("/v1/agent-runs", "/v1/automations", "/v1/automation-inbox")):
        return "AUTOMATION_GRAPH_RUNS"
    # 🔒 지식 문서 업로드(PLAN_32 §3). 새 제품 표면이므로 **플래그 뒤에서** 연다 —
    #    매핑 없이 붙이면 배포 자세가 이 경로에 대해 아무것도 보증하지 않는다.
    if normalized.startswith("/v1/knowledge"):
        return "KNOWLEDGE_CORPUS_UPLOAD"
    # 🔴 **접두사를 기능 하나 전체로 넓혔다** (PLAN_57 Phase 5). 이 줄이 세 경로를
    #    **열거**하고 있었는데, PLAN_57 이 낸 `/v1/operations/manual-checks` 는 셋 중
    #    어느 것으로도 시작하지 않아 **게이트 밖으로 나갔다**. 바로 위 두 주석이 적어 둔
    #    것과 정확히 같은 함정이다 — `automations` 가 `automation-inbox` 를 놓쳤고
    #    (2026-08-18), `margins` 가 `margin-trend` 를 놓쳤다(PLAN_54 C2).
    #    **세 번째다.** 열거는 새 경로가 생길 때마다 조용히 낡는다
    #    ([[sync-list-cannot-count-itself]]).
    # 🔒 이제 `/v1/operations/` 전체가 F02 다. 새 점검 표면이 생기면 **기본이 잠김**이라
    #    매핑을 잊어도 게이트 밖으로 새지 않는다 — 잊었을 때의 결과가 *"노출"* 이 아니라
    #    *"안 열림"* 이어야 한다. 점검이 아닌 기능이 이 접두사에 들어올 일이 생기면 그때
    #    갈라라(지금 이 접두사의 라우트는 전부 F02 다 — 체크리스트·점검 세션·수동 점검).
    if normalized.startswith("/v1/operations/"):
        return "F02_OPERATION_SESSIONS"
    # 🔒 **기준 확인(PLAN_61 P6.13)도 F02 다 — 새 플래그를 만들지 않았다.**
    #    확인하는 그 기준은 `/v1/operations/` 가 실행하는 **바로 그 항목의 기준**이고,
    #    둘을 갈라 두면 *"체크리스트는 보이는데 그 기준을 확정할 수 없는"* 상태가 생긴다.
    #    그것이 정확히 Phase 6 이 벗어나려던 M1-영구 상태다 — 함께 켜져야 하는 플래그
    #    둘은 하나보다 나쁘다.
    # ⚠️ 이름이 `..._SESSIONS` 인데 선언 층위 표면이 걸린다. 이름이 어긋나는 것은
    #    사실이지만 **새 플래그가 더 위험하다** — 배포 쪽 `PLAN40_ENABLED_FEATURE_FLAGS`
    #    에 등재되기 전까지 이 경로가 통째로 503 이 된다(바로 아래 급여 주석과 같은 판단).
    if normalized.startswith("/v1/standards"):
        return "F02_OPERATION_SESSIONS"
    if normalized.startswith("/v1/vacancies"):
        return "F03_VACANCY_COORDINATION"
    if normalized.startswith("/v1/schedules"):
        return "F03_SCHEDULE_CYCLES"
    # 점주가 근태 예외를 처리하는 하위 경로도 같은 문 뒤다(P71-F020). 기록 열기와 퇴근 시각
    # 입력은 예외 목록에서 이어지는 쓰기이므로 목록보다 덜 잠겨서는 안 된다. 끝에 `/`를 둔
    # 접두사라 직원 출퇴근 표면(`/v1/attendance/sessions` 자체)은 그대로 열려 있다.
    if normalized.startswith(
        (
            "/v1/attendance/corrections",
            "/v1/attendance/exceptions",
            "/v1/attendance/records/",
            "/v1/attendance/sessions/",
        )
    ):
        return "F04_ATTENDANCE_CORRECTIONS"
    # 🔴 **접두사를 기능 전체로 넓혔다** (2026-08-29, 진단 A12). 이 줄이 오래
    #    `"/v1/labor/close"` 였는데 형제 라우트 `/v1/labor/payslips`
    #    (GET·POST)는 그 접두사로 **안 걸렸다.** 미매핑 경로는 게이트를 그냥
    #    지나가므로(`main.py:379` — `required is not None`), 결과는 **직원별
    #    급여 행이 마감 요약보다 덜 잠긴 상태**였다. 민감도는 반대다.
    # ⚠️ 바로 아래 재무 주석이 같은 함정을 두 번 기록해 두었는데도
    #    (`margins`→`margin-trend`, `automations`→`automation-inbox`)
    #    이 줄만 좁은 채로 남아 있었다 — 경고가 이웃에 있어도 안 옮는다.
    # 🔒 플래그 이름이 `..._READ` 인데 POST 도 여기 걸린다. 이름이 어긋나는
    #    것은 사실이지만 **새 플래그를 만드는 편이 더 위험하다** — 배포 쪽
    #    `PLAN40_ENABLED_FEATURE_FLAGS` 에 등재되기 전까지 그 경로가 통째로
    #    503 이 된다. 잠그는 것이 먼저고, 이름은 그다음이다.
    if normalized.startswith("/v1/labor/"):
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
            "/v1/ops/demand-forecasts",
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
    "PLAN40_FEATURE_FLAGS",
    "Plan40FeatureFlags",
    "required_plan40_flag",
]
