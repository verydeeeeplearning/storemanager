"""PLAN_70: 조사의 실행 가능한 읽기 도구는 실제 정책·감사 경계를 지납니다."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_agent import build_manager_agent, manager_agent_initial_input
from src.infrastructure.agents.tools.manager_reads import (
    ManagerReadToolAdapter,
    build_manager_read_tools,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

TENANT = "11111111-1111-4111-8111-111111111111"
OWNER = "22222222-2222-4222-8222-222222222222"
SERVICE = "33333333-3333-4333-8333-333333333333"
STORE = "44444444-4444-4444-8444-444444444444"


class Sources:
    def __init__(self) -> None:
        self.identities: list[Any] = []

    def read(self, identity: Any, scope: Any) -> dict[str, Any]:
        self.identities.append(identity)
        feature = identity.authority_context["manager_feature_id"]
        day = identity.authority_context.get("manager_business_date")
        return {
            "schema_version": "manager-work-context.v1",
            "feature_id": feature,
            "coverage": "complete" if feature == "F06" or day else "unknown",
            "data": {"canonical_result": 0.625} if day else {},
            "missing_inputs": [] if day or feature == "F06" else ["input:date"],
        }


def _parts(
    *, day: str | None = "2026-10-09", allowed: dict[str, str] | None = None
) -> dict[str, Any]:
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=TENANT,
        store_id=STORE,
        actor_id=SERVICE,
        actor_role="platform_service_account",
        caller_actor_id=OWNER,
    )
    authority = {"manager_stage": "agent", "acting_for_actor_id": OWNER, "acting_for_role": "owner"}
    if day:
        authority["manager_business_date"] = day
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity, auth_type="platform_service_account", authority_context=authority
        ),
        policy=replace(
            ctx.policy,
            tenant_id=TENANT,
            allowed_tools=allowed
            if allowed is not None
            else {name: TOOL_SPECS[name].action_risk_tier.value for name in MANAGER_TOOL_NAMES},
        ),
    )
    return {
        "ctx": ctx,
        "access": ConversationAccess(TENANT, OWNER, frozenset({STORE}), "owner"),
        "sources": Sources(),
        "gateway": StaticToolPolicyGateway(),
        "scope": type("Scope", (), {"tenant_id": TENANT})(),
        "assert_runnable": lambda: None,
    }


@pytest.mark.parametrize(
    "name,feature",
    [
        ("manager_schedule_context", "F03"),
        ("manager_margin_evidence", "F05"),
        ("manager_margin_compute", "F05"),
        ("manager_grant_context", "F06"),
    ],
)
def test_reads_use_server_route_and_acting_for_human_but_audit_original_frozen_run(
    name: str, feature: str
) -> None:
    parts = _parts()
    frozen = parts["ctx"].identity
    output = json.loads(ManagerReadToolAdapter(**parts).call(name, {}, "tool-1"))
    read_identity = parts["sources"].identities[0]
    assert read_identity.actor_id == OWNER and read_identity.caller_actor_id == OWNER
    assert read_identity.auth_type == "on_behalf_of"
    assert read_identity.store_id == STORE and read_identity.tenant_id == TENANT
    assert read_identity.run_id == frozen.run_id and read_identity.pin == frozen.pin
    assert read_identity.authority_context["manager_feature_id"] == feature
    assert frozen.actor_id == SERVICE and "manager_feature_id" not in frozen.authority_context
    assert output["feature_id"] == feature
    assert [entry["event"] for entry in parts["gateway"].audit] == ["authorize", "record_result"]
    assert all(entry["actor_id"] == SERVICE for entry in parts["gateway"].audit)


def test_date_not_in_frozen_source_is_unknown_and_never_assumes_today() -> None:
    parts = _parts(day=None)
    output = json.loads(
        ManagerReadToolAdapter(**parts).call("manager_margin_compute", {}, "tool-1")
    )
    assert output["coverage"] == "unknown" and output["missing_inputs"] == ["input:date"]
    assert "manager_business_date" not in parts["sources"].identities[0].authority_context


@pytest.mark.parametrize(
    "arguments",
    [
        {"store_id": STORE},
        {"tenant_id": TENANT},
        {"source": "fake"},
    ],
)
def test_closed_schema_rejects_model_selected_scope_and_source(
    arguments: dict[str, str],
) -> None:
    parts = _parts()
    with pytest.raises(PermissionDenied):
        ManagerReadToolAdapter(**parts).call("manager_margin_evidence", arguments, "tool-1")
    assert parts["sources"].identities == []
    assert parts["gateway"].audit[-1]["event"] == "deny"


@pytest.mark.parametrize(
    "name",
    [
        "manager_schedule_context",
        "manager_margin_evidence",
        "manager_margin_compute",
    ],
)
def test_explicit_canonical_date_is_only_a_read_condition_and_preserves_run_authority(
    name: str,
) -> None:
    parts = _parts(day=None)
    frozen_identity, frozen_policy = parts["ctx"].identity, parts["ctx"].policy
    result = json.loads(
        ManagerReadToolAdapter(**parts).call(name, {"business_date": "2026-10-08"}, "explicit-date")
    )
    assert result["coverage"] == "complete"
    assert parts["sources"].identities[0].authority_context["manager_business_date"] == "2026-10-08"
    assert parts["ctx"].identity is frozen_identity and parts["ctx"].policy is frozen_policy
    assert "manager_business_date" not in frozen_identity.authority_context
    assert all(entry["actor_id"] == SERVICE for entry in parts["gateway"].audit)


def test_query_date_overrides_only_the_read_copy_and_null_preserves_unknown() -> None:
    parts = _parts()
    adapter = ManagerReadToolAdapter(**parts)
    adapter.call("manager_margin_evidence", {"business_date": "2026-10-08"}, "override-date")
    assert parts["sources"].identities[0].authority_context["manager_business_date"] == "2026-10-08"
    assert parts["ctx"].identity.authority_context["manager_business_date"] == "2026-10-09"
    parts = _parts(day=None)
    result = json.loads(
        ManagerReadToolAdapter(**parts).call(
            "manager_margin_evidence", {"business_date": None}, "null-date"
        )
    )
    assert result["coverage"] == "unknown" and result["missing_inputs"] == ["input:date"]


@pytest.mark.parametrize("value", ["2026-02-30", "20261009", "2026-W41-5", "today", "", True])
def test_noncanonical_or_impossible_date_never_reaches_current_sources(value: Any) -> None:
    parts = _parts(day=None)
    with pytest.raises((InvalidValue, PermissionDenied)):
        ManagerReadToolAdapter(**parts).call(
            "manager_margin_evidence", {"business_date": value}, "invalid-date"
        )
    assert parts["sources"].identities == []


def test_grant_route_has_no_date_argument_surface() -> None:
    parts = _parts()
    with pytest.raises(PermissionDenied):
        ManagerReadToolAdapter(**parts).call(
            "manager_grant_context", {"business_date": "2026-10-09"}, "grant-date"
        )
    assert not parts["sources"].identities


def test_removed_frozen_permission_never_reaches_the_reader() -> None:
    parts = _parts(allowed={})
    with pytest.raises(PermissionDenied):
        ManagerReadToolAdapter(**parts).call("manager_margin_evidence", {}, "tool-1")
    assert parts["sources"].identities == []


def test_expired_or_revoked_run_is_stopped_before_source_loading() -> None:
    parts = _parts()

    def expired() -> None:
        raise PermissionDenied("input expired")

    parts["assert_runnable"] = expired
    with pytest.raises(PermissionDenied):
        ManagerReadToolAdapter(**parts).call("manager_margin_evidence", {}, "tool-1")
    assert parts["sources"].identities == []


def test_audit_authorization_failure_is_fail_closed() -> None:
    parts = _parts()

    class Audit:
        def record(self, entry: Any) -> None:
            raise RuntimeError("audit offline")

    parts["gateway"].audit_sink = Audit()
    with pytest.raises(PermissionDenied):
        ManagerReadToolAdapter(**parts).call("manager_margin_evidence", {}, "tool-1")
    assert parts["sources"].identities == []


@pytest.mark.parametrize("name", ["margin-research", "grant-research"])
def test_parent_and_research_execute_actual_tools_without_kernel_middleware(name: str) -> None:
    parts = _parts(day=None)
    tools = build_manager_read_tools(**parts)
    tool_name = "manager_margin_evidence" if name == "margin-research" else "manager_grant_context"
    by_name = {item.name: item for item in tools}
    assert "runtime" not in by_name[tool_name].tool_call_schema["properties"]
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                tool_name,
                {"business_date": "2026-10-09"} if name == "margin-research" else {},
                "parent-read",
            ),
            tool_call_message(
                "task", {"description": "조회 조사", "subagent_type": name}, "research"
            ),
            tool_call_message(
                tool_name,
                {"business_date": "2026-10-09"} if name == "margin-research" else {},
                "research-read",
            ),
            final_message("조사 보고"),
            final_message("완료"),
        ]
    )
    graph = build_manager_agent(
        build_container(store=InMemoryStore()),
        model=model,
        tools=tools,
        profile_loader=lambda _: {},
        checkpointer=None,
        subagent_tools={
            "margin-research": [by_name["manager_margin_evidence"]],
            "grant-research": [by_name["manager_grant_context"]],
        },
    )
    result = graph.invoke(
        manager_agent_initial_input({"messages": [HumanMessage(content="조사")]}),
        context=StoreOsContext(StoreId(STORE)),
        config={"recursion_limit": 120},
    )
    assert len(parts["sources"].identities) == 2
    assert len(parts["gateway"].audit) == 4
    assert [entry["event"] for entry in parts["gateway"].audit] == [
        "authorize",
        "record_result",
        "authorize",
        "record_result",
    ]
    assert result["messages"][-1].content == "완료"
    assert any(
        isinstance(item, ToolMessage) and '"coverage":"complete"' in str(item.content)
        for item in result["messages"]
    )


def test_unsupported_store_in_acting_for_access_is_rejected_at_assembly() -> None:
    parts = _parts()
    parts["access"] = ConversationAccess(TENANT, OWNER, frozenset(), "owner")
    with pytest.raises(PermissionDenied):
        build_manager_read_tools(**parts)


def test_adapter_cannot_replace_the_frozen_original_acting_for_actor() -> None:
    parts = _parts()
    parts["access"] = ConversationAccess(TENANT, SERVICE, frozenset({STORE}), "owner")
    with pytest.raises(PermissionDenied):
        build_manager_read_tools(**parts)
