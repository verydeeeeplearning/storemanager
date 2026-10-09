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
    }
)
MANAGER_TOOL_NAMES = tuple(
    tool
    for route in MANAGER_WORKLOAD_ROUTES.values()
    for tool in (route.context_tool, route.compute_tool)
    if tool is not None
)
MANAGER_AGENT_TOOL_NAMES = MANAGER_TOOL_NAMES + (
    "manager_answer",
    "manager_propose_intents",
    "memory_write",
    "memory_query",
    "memory_edit",
    "memory_forget",
)
