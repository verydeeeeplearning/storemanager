"""Manager observation routes; business preparation/execution keeps its own capability."""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class ManagerWorkloadRoute:
    feature_id: str
    business_capability_ref: str
    context_tool: str
    compute_tool: str | None = None


MANAGER_WORKLOAD_ROUTES = MappingProxyType(
    {
        "F03": ManagerWorkloadRoute("F03", "peo01", "manager_schedule_context"),
        "F05": ManagerWorkloadRoute(
            "F05", "mon02", "manager_margin_evidence", "manager_margin_compute"
        ),
        "F06": ManagerWorkloadRoute("F06", "mon03", "manager_grant_context"),
        "F07": ManagerWorkloadRoute("F07", "exe02", "manager_inventory_context"),
    }
)
#: 업무 종류별 완료 결과 사실. 완료 계약의 required_facts와 결과 기록이 같은 값을 쓴다.
MANAGER_RESULT_FACTS = MappingProxyType(
    {
        "F03": "result:staffing_assessment",
        "F05": "result:margin_assessment",
        "F06": "result:grant_assessment",
        "F07": "result:inventory_assessment",
    }
)
MANAGER_TOOL_NAMES = tuple(
    tool
    for route in MANAGER_WORKLOAD_ROUTES.values()
    for tool in (route.context_tool, route.compute_tool)
    if tool is not None
)
MANAGER_AGENT_CASE_TOOL_NAMES = (
    "schedule_check",
    "record_result",
    "complete_case",
    "ask_owner",
    "handover",
)
MANAGER_AGENT_CONTACT_TOOL_NAMES = ("manager_prepare_staff_contact",)
#: 업로드 문서 검색(P71-F053). 읽기 전용이며 매장·권한 범위는 실행 신원이 정한다.
MANAGER_AGENT_DOCUMENT_TOOL_NAMES = ("manager_document_search",)
#: 매장 목록, 마진, 순위, 메뉴별 원인, 미해결 업무 조회(P71-Q87). 질문 패널과 같은 계산을 쓰는 읽기
#: 전용 도구이며 매장 범위는 서버가 접수자의 현재 멤버십으로 정한다.
MANAGER_AGENT_STORE_QUERY_TOOL_NAMES = ("manager_store_query",)
#: 점주의 명확한 구두 위임을 위임 정책으로 기록한다(PLAN71 R1-A). 대화 run에서 owner와 hq_admin만
#: 받는다. 원천 사건으로 깨어난 운영 run에는 주지 않는다.
MANAGER_AGENT_DELEGATION_TOOL_NAMES = ("manager_record_delegation",)
MANAGER_AGENT_INTERACTION_TOOL_NAMES = ("manager_change_task_interaction",)
MANAGER_AGENT_WORKFLOW_TOOL_NAMES = ("manager_workflow",)
#: 운영 run이 점주의 현재 위임 안에서 새 업무를 연다(PLAN71 R2, RM-02). 대화 run에는 주지 않는다.
MANAGER_AGENT_DERIVED_TASK_TOOL_NAMES = ("manager_open_task",)
MANAGER_AGENT_INVENTORY_TOOL_NAMES = (
    "manager_apportion_received_stock",
    "manager_reallocate_pending_stock",
)
#: 목표의 성공 기준(PLAN71 R2, DEC-R03). 점주의 말을 기준으로 적는 도구는 대화 run의 owner와
#: hq_admin만, 측정 서술과 보조 지표를 고치는 도구는 점주가 기준을 정한 목표의 운영 run만 받는다.
MANAGER_AGENT_GOAL_STATE_TOOL_NAMES = ("manager_set_goal_outcome",)
MANAGER_AGENT_GOAL_REFINE_TOOL_NAMES = ("manager_refine_goal_outcome",)
#: 목표의 계획을 읽고 단계를 더하거나 취소한다(PLAN71 R2, RT-01). 파생 업무가 아닌 운영 run만
#: 받는다.
MANAGER_AGENT_PLAN_TOOL_NAMES = ("manager_read_plan", "manager_revise_plan")
#: 매니저가 runtime에 구성한 질문을 Decision에 묻는다(PLAN71 R2, DEC-11~18). 판단 기능이 켜져 있고
#: 공급자가 설정된 배포의 대화 run과 운영 run이 받는다. 결과는 참고 자료이다.
MANAGER_AGENT_DECISION_TOOL_NAMES = ("manager_evaluate_decision",)
MANAGER_AGENT_TOOL_NAMES = (
    MANAGER_TOOL_NAMES
    + MANAGER_AGENT_CASE_TOOL_NAMES
    + MANAGER_AGENT_CONTACT_TOOL_NAMES
    + MANAGER_AGENT_DOCUMENT_TOOL_NAMES
    + MANAGER_AGENT_STORE_QUERY_TOOL_NAMES
    + MANAGER_AGENT_DELEGATION_TOOL_NAMES
    + MANAGER_AGENT_INTERACTION_TOOL_NAMES
    + MANAGER_AGENT_WORKFLOW_TOOL_NAMES
    + MANAGER_AGENT_DERIVED_TASK_TOOL_NAMES
    + MANAGER_AGENT_INVENTORY_TOOL_NAMES
    + MANAGER_AGENT_GOAL_STATE_TOOL_NAMES
    + MANAGER_AGENT_GOAL_REFINE_TOOL_NAMES
    + MANAGER_AGENT_PLAN_TOOL_NAMES
    + MANAGER_AGENT_DECISION_TOOL_NAMES
    + (
        "manager_answer",
        "manager_propose_intents",
        "memory_write",
        "memory_query",
        "memory_edit",
        "memory_forget",
    )
)
