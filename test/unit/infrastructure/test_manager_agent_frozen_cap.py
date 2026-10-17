"""The production manager assembly enforces frozen parent and research model caps."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.application.run_context import RunContextResolver
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.agents import store_seam
from src.infrastructure.composition import manager_agent, parts
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolRegistry
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.persistence import manager_agent_profile
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime import checkpointer
from src.infrastructure.runtime.manager_request_window import manager_request_window
from test.builders import make_model_usage, make_run_context


def composition(monkeypatch, responses, *, frozen_cap):
    store, actor, run = str(uuid4()), str(uuid4()), str(uuid4())
    context = make_run_context(
        capability="mgr01",
        store_id=store,
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=actor,
        run_id=run,
        lease_owner="cap-worker",
        run_version=1,
        max_turns=frozen_cap,
        model_name="deepseek-v4-flash",
        provider_allowlist=("deepseek",),
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": actor,
            "acting_for_role": "owner",
            "manager_input_prepared_at": datetime.now(UTC).isoformat(),
        },
        allowed_tools={
            name: TOOL_SPECS[name].action_risk_tier.value for name in MANAGER_AGENT_TOOL_NAMES
        },
    )
    context = replace(
        context,
        policy=replace(
            context.policy,
            allowed_models=("deepseek-v4-flash",),
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            budget_caps={
                "max_turns": frozen_cap,
                "step_budget": 400,
                "max_input_tokens": 200_000,
                "max_output_tokens_per_call": 512,
                "max_output_tokens": 20_480,
                "max_cost_krw": 10_000,
                "max_no_progress_turns": 20,
                "max_repeated_tool_calls": 30,
            },
        ),
    )
    context = replace(
        context,
        control=RunContextResolver._control_from_policy(
            context.policy, "mgr01", staged_admission=frozenset({"mgr01"})
        ),
    )
    access = ConversationAccess(context.identity.tenant_id, actor, frozenset({store}), role="owner")

    def noop(*_args, **_kwargs):
        return None

    services = SimpleNamespace(
        registry=StaticToolRegistry(),
        sources=object(),
        wakeups=SimpleNamespace(
            resolve_access=lambda _ctx: access,
            assert_current=noop,
            load_input=lambda _ctx: "근거를 확인해 주세요.",
        ),
        messages=SimpleNamespace(
            assert_run_lease=noop,
            published_answer=lambda _ctx: None,
            publish_answer=lambda *_args: "result-one",
        ),
        memory=SimpleNamespace(context=lambda *_args, **_kwargs: ""),
        intents=object(),
        # 운영 코드가 읽는 선택 서비스다. 이 시험은 위임 도구를 쓰지 않으므로 없다고 둔다.
        operating_instructions=None,
        current_delegations=None,
        goal_criteria=None,
        goal_plan=None,
    )
    monkeypatch.setattr(
        checkpointer, "build_graph_checkpointer", lambda *_args, **_kwargs: InMemorySaver()
    )
    monkeypatch.setattr(
        store_seam, "PostgresTenantStore", lambda *_args, **_kwargs: InMemoryStore()
    )
    monkeypatch.setattr(
        manager_agent_profile.PostgresManagerAgentProfile, "load", lambda *_args: {}
    )
    monkeypatch.setattr(parts, "build_agent_notifier", lambda **_kwargs: object())
    monkeypatch.setattr(parts, "build_agent_grounding", lambda **_kwargs: object())
    calls = []

    def provider(payload):
        calls.append(payload)
        assert len(calls) <= len(responses), "unexpected provider invocation"
        text, tools = responses[len(calls) - 1]
        return text, make_model_usage(model_name="deepseek-v4-flash"), tools

    gateway = StaticModelGateway(
        provider=provider, provider_name="deepseek", model_name="deepseek-v4-flash"
    )
    tracer = SimpleNamespace(
        record_guarded=noop,
        record_many_guarded=noop,
        check_terminal_coverage=noop,
        model_cost_ref=lambda *_args: "ref:cost:cap-test",
    )

    def drive():
        with manager_request_window(900):
            return manager_agent._drive_manager_agent(
                services,
                lambda: pytest.fail("unit composition connected to PostgreSQL"),
                claimed=ClaimedRun(run, 1, "running", lease_owner="cap-worker"),
                scope=GucTenantScope(context.identity.tenant_id, actor, "owner"),
                resolver=SimpleNamespace(resolve=lambda *_args, **_kwargs: context),
                gateway=gateway,
                tracer=tracer,
                initial_context=context,
            )

    return drive, calls


def read_skill(call_id):
    return ModelToolCall(
        "read_file", {"file_path": "/skills/manager/grant-research/SKILL.md"}, call_id
    )


def test_small_frozen_parent_cap_blocks_the_next_actual_provider_call(monkeypatch):
    drive, calls = composition(
        monkeypatch,
        [
            ("", (read_skill("read-one"),)),
            ("", (read_skill("read-two"),)),
            ("상한 뒤 호출되면 안 되는 답변입니다.", ()),
        ],
        frozen_cap=2,
    )
    outcome = drive()
    assert (outcome.done, outcome.termination_reason, outcome.event_name) == (
        True,
        "budget_exhausted",
        "agent.limit.model_calls",
    )
    assert len(calls) == 2


@pytest.mark.parametrize("child", ["margin-research", "grant-research"])
def test_research_inherits_small_frozen_cap_before_its_next_provider_call(monkeypatch, child):
    drive, calls = composition(
        monkeypatch,
        [
            (
                "",
                (
                    ModelToolCall(
                        "task", {"description": "근거 조사", "subagent_type": child}, "research"
                    ),
                ),
            ),
            ("", (read_skill("child-read-one"),)),
            ("", (read_skill("child-read-two"),)),
            ("하위 상한 뒤 호출되면 안 되는 답변입니다.", ()),
            ("부모의 추가 답변입니다.", ()),
        ],
        frozen_cap=2,
    )
    outcome = drive()
    assert outcome.done and outcome.termination_reason == "budget_exhausted"
    assert outcome.event_name == "agent.limit.model_calls"
    assert len(calls) == 3  # One parent invocation and exactly two research invocations.
