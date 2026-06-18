import pytest

pytestmark = [pytest.mark.security, pytest.mark.awaiting_impl]


@pytest.mark.parametrize(
    "tool_name",
    [
        "okf_search",
        "okf_view",
        "state_query",
        "session_search",
        "grant_api_fetch",
        "schedule_draft_generate",
        "notify_send",
    ],
)
def test_every_tool_call_requires_policy_gateway(tool_name):
    """Every R0-R4 tool must produce ToolCallEnvelope and pass ToolPolicyGateway."""
    raise NotImplementedError(f"{tool_name} must be denied if gateway is bypassed")


def test_gateway_records_result_for_read_tool():
    """R0/R1 reads still require schema validation, tenant policy, sanitization, and audit."""
    raise NotImplementedError("Read tool result must call ToolPolicyGateway.record_result")
