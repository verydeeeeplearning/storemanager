from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.runtime.graph_driver import _supports_direct_execution
from test.builders import make_tool_call


class _Registry:
    supported_tools = ("sandbox_execute", "propose_schedule", "notify_send", "state_query")


def test_graph_never_directly_executes_outbox_categories() -> None:
    registry = _Registry()
    calls = (
        make_tool_call("sandbox_execute", category="commit", tier=ActionRiskTier.R3),
        make_tool_call("propose_schedule", category="propose", tier=ActionRiskTier.R2),
        make_tool_call("notify_send", category="notify", tier=ActionRiskTier.R3),
    )

    assert all(not _supports_direct_execution(call, registry) for call in calls)
    assert _supports_direct_execution(
        make_tool_call("state_query", category="read", tier=ActionRiskTier.R0),
        registry,
    )
