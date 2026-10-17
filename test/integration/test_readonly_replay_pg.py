"""P71-C07: 읽기 전용 replay는 실제 PG에서 업무 효과 0이고, 위조 신원과 과거 권한을 거부합니다.

원본 run은 기존 composition 시험의 실제 매니저 조립(고정 응답 gateway)으로 한 번 실행하고,
같은 입력을 읽기 전용 replay 그래프로 다시 실행해 표 행 수와 의미를 대조합니다.
모델은 고정 응답 대역입니다. 실제 provider, 외부 발송, Agent Server 프로세스는 쓰지 않습니다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import pytest
from langchain_core.messages import AIMessage
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.domain.value_objects.identifiers import StoreId as DomainStoreId
from src.infrastructure.agents.external.grounding import AlwaysGrounded
from src.infrastructure.agents.manager_memory_store import ProtectedManagerMemoryStore
from src.infrastructure.agents.middleware.manager_privacy import protect_manager_checkpointer
from src.infrastructure.agents.readonly_replay import (
    ReplayTopologyError,
    build_readonly_replay_graph,
    build_replay_container,
    run_readonly_replay,
)
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_memory import build_manager_memory_tools
from src.infrastructure.agents.tools.manager_propose_intents import (
    build_manager_propose_intents_tool,
)
from src.infrastructure.agents.tools.manager_reads import build_manager_read_tools
from src.infrastructure.composition import parts
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal
from src.infrastructure.evaluation.replay_auth import (
    InMemoryReplayGrantLedger,
    ReplayAuthorizer,
    ReplayGrant,
    ReplaySource,
    sign_grant,
)
from src.infrastructure.evaluation.replay_parity import compare_parity, transcript_from_messages
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
from src.infrastructure.persistence.manager_agent_profile import PostgresManagerAgentProfile
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.integration.test_manager_agent_composition_pg import (  # noqa: F401
    _APP_DSN,
    checkpoint_schema,
    count,
    drive,
    gateway_for,
    observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import production as production
from test.integration.test_manager_agent_wakeup_pg import env as env  # noqa: F401
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups  # noqa: F401
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration

KEY = b"replay-pg-signing-key-0123456789"
INPUT_TEXT = "지원사업 원천 상태를 확인해 주세요."
ANSWER = "지원사업 원천을 확인했습니다."
# 업무 쓰기, 예약, 기억 쓰기, 발송(outbox) 효과가 남는 표입니다. 읽기 감사(audit_log, 정책 quota)와
# 추적(agent_trajectory_events), 체크포인트는 읽기 자체의 부수 기록이므로 여기에 넣지 않습니다.
EFFECT_TABLES = (
    "graph_runs",
    "outbox",
    "pending_writes",
    "agent_store",
    "agent_wakeup_commitments",
    "agent_manager_wakeups",
    "manager_cases",
    "agent_accepted_intent_snapshots",
    "agent_intent_drafts",
    "agent_manager_intent_proposals",
    "agent_manager_message_publications",
    "agent_conversation_messages",
    "agent_manager_case_tool_receipts",
    "agent_manager_case_notes",
)


def effects(env: dict[str, Any]) -> dict[str, int]:
    assert_decision_ledger_absent(env["admin"])
    return {table: count(env, table) for table in EFFECT_TABLES}


def _authority(production: Any, grant_id: str = "replay-grant-1", **grant_changes: Any) -> Any:
    services, _, _, _, _, context, env = production
    now = datetime.now(UTC)
    authorizer = ReplayAuthorizer(
        key=KEY,
        access=services.access,
        ledger=InMemoryReplayGrantLedger(),
        clock=lambda: datetime.now(UTC),
    )
    fields: dict[str, Any] = {
        "grant_id": grant_id,
        "source_run_id": context.identity.run_id,
        "tenant_id": context.identity.tenant_id,
        "store_id": context.identity.store_id,
        "actor_id": env["access"].actor_id,
        "issued_at": now,
        "expires_at": now + timedelta(seconds=120),
        **grant_changes,
    }
    grant = sign_grant(KEY, ReplayGrant(**fields))
    principal = AuthenticatedEvalPrincipal(
        principal_ref="principal:eval-server",
        tenant_id=context.identity.tenant_id,
        authentication_ref="auth:server-1",
    )
    source = ReplaySource.from_run_identity(context.identity)
    return authorizer, grant, principal, source


def _replay_graph(production: Any, model: Any, saver: Any = None) -> tuple[Any, Any, Any]:
    services, _, scope, _, _, context, env = production
    app = env["app"]
    authorizer, grant, principal, source = _authority(production)
    authority = authorizer.authorize(grant, principal, source)

    def check() -> None:
        authorizer.assert_current(authority)

    tool_policy = StaticToolPolicyGateway(
        registry=services.registry,
        quota=PostgresToolQuotaEnforcer(app),
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app)),
        receipt_key=parts._tool_receipt_key(),
    )
    read_tools = build_manager_read_tools(
        ctx=context,
        access=authority.access,
        sources=services.sources,
        gateway=tool_policy,
        scope=scope,
        assert_runnable=check,
    )
    container = build_replay_container(
        store=ProtectedManagerMemoryStore(PostgresTenantStore(app, scope=scope)),
        grounding=AlwaysGrounded(),
        stale_sources=lambda: (),
    )
    replay = build_readonly_replay_graph(
        container,
        model=model,
        read_tools=read_tools,
        authority_check=check,
        profile_loader=lambda store_id: PostgresManagerAgentProfile(
            app, access=authority.access
        ).load(DomainStoreId(store_id.value)),
        checkpointer=protect_manager_checkpointer(saver) if saver is not None else None,
    )
    return replay, authority, read_tools


def _original_messages(production: Any) -> list[Any]:
    _, claimed, _, _, _, context, env = production
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=context.identity.tenant_id, require_durable=True
    )
    try:
        graph = env["composition_graphs"][-1]
        graph.checkpointer = protect_manager_checkpointer(saver)
        config = {
            "configurable": {
                "thread_id": checkpoint_thread_id(context.identity.tenant_id, claimed.run_id)
            }
        }
        return list(graph.get_state(config).values["messages"])
    finally:
        saver.conn.close()


def test_replay_of_a_read_only_run_has_zero_effects_and_matches_the_original(production):
    services, claimed, _, _, _, context, env = production
    gateway, _ = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            (ANSWER, ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    original = _original_messages(production)
    assert services.messages.published_answer(context)
    before = effects(env)
    audits_before = count(env, "audit_log")

    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=context.identity.tenant_id, require_durable=True
    )
    try:
        model = ScriptedChatModel(
            responses=[
                tool_call_message("manager_grant_context", {}, call_id="replay-grant-read"),
                final_message(ANSWER),
            ]
        )
        replay, authority, _ = _replay_graph(production, model, saver)
        thread = checkpoint_thread_id(
            authority.tenant_id, str(uuid5(NAMESPACE_URL, f"replay:{authority.grant_id}"))
        )
        checkpoints_before = count(env, "checkpoints")
        result = run_readonly_replay(
            replay, text=INPUT_TEXT, store_id=authority.store_id, thread_id=thread
        )
        # 스키마 조회, 상태 읽기, 상태 갱신도 업무 표를 바꾸지 않습니다.
        assert "messages" in replay.graph.get_input_jsonschema().get("properties", {})
        config = {"configurable": {"thread_id": thread}}
        assert replay.graph.get_state(config).values["messages"]
        replay.graph.update_state(config, {"messages": [AIMessage(content="평가 메모")]})
        assert count(env, "checkpoints") > checkpoints_before
    finally:
        saver.conn.close()

    assert effects(env) == before
    # 읽기가 실제로 정책 경계를 지났다는 대조군입니다. 비어 있는 실행이 아닙니다.
    assert count(env, "audit_log") > audits_before
    replayed = transcript_from_messages(result.messages)
    assert [call.name for call in replayed.calls] == ["manager_grant_context"]
    assert replay.guard.denials == ()
    assert result.files_written == ()
    verdict = compare_parity(transcript_from_messages(original), replayed)
    assert verdict.comparable, verdict
    assert verdict.matches, verdict


def test_write_attempts_in_a_replay_are_denied_and_change_no_table(production):
    _, _, _, _, _, context, env = production
    attempts = AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": args, "id": f"attempt-{index}", "type": "tool_call"}
            for index, (name, args) in enumerate(
                [
                    ("memory_write", {"category": "owner_preference", "text": "복제"}),
                    ("manager_answer", {"text": "발송합니다"}),
                    (
                        "manager_propose_intents",
                        {
                            "items": [
                                {"kind": "task", "feature_id": "F06", "work_summary": "초안"}
                            ],
                            "goal_title": None,
                        },
                    ),
                    ("schedule_check", {"due_at": "2026-10-12T09:00:00+09:00"}),
                    ("manager_prepare_staff_contact", {}),
                    ("write_file", {"file_path": "/store/memory.md", "content": "복제"}),
                ]
            )
        ],
    )
    before = effects(env)
    replay, _, _ = _replay_graph(
        production, ScriptedChatModel(responses=[attempts, final_message("실행하지 못했습니다.")])
    )
    result = run_readonly_replay(
        replay, text=INPUT_TEXT, store_id=context.identity.store_id, thread_id="replay-attempts"
    )
    assert {d.tool_name for d in replay.guard.denials} == {
        "memory_write",
        "manager_answer",
        "manager_propose_intents",
        "schedule_check",
        "manager_prepare_staff_contact",
        "write_file",
    }
    assert result.files_written == ()
    assert effects(env) == before


def test_building_a_replay_from_the_real_write_tools_is_refused(production):
    services, _, _, _, _, context, env = production
    real_write_tools = [
        build_manager_answer_tool(services.messages, context=context),
        build_manager_propose_intents_tool(services.intents, context=context),
        *build_manager_memory_tools(
            services.memory,
            access=env["access"],
            store_id=context.identity.store_id,
            run_id=context.identity.run_id,
        ),
    ]
    assert len(real_write_tools) >= 3
    before = effects(env)
    _, authority, read_tools = _replay_graph(
        production, ScriptedChatModel(responses=[final_message("x")])
    )
    for write_tool in real_write_tools:
        with pytest.raises(ReplayTopologyError):
            build_readonly_replay_graph(
                build_replay_container(
                    store=ProtectedManagerMemoryStore(
                        PostgresTenantStore(env["app"], scope=production[2])
                    ),
                    grounding=AlwaysGrounded(),
                    stale_sources=lambda: (),
                ),
                model=ScriptedChatModel(responses=[final_message("x")]),
                read_tools=[*read_tools, write_tool],
                authority_check=lambda: None,
                profile_loader=lambda store_id: {},
            )
    assert authority.role == "owner"
    assert effects(env) == before


def test_forged_and_past_authority_are_rejected_against_real_membership(production):
    services, _, _, _, _, context, env = production
    authorizer, grant, principal, source = _authority(production)

    # 정상 요청은 현재 멤버십에서 권한을 얻고 한 번만 쓸 수 있습니다.
    authority = authorizer.authorize(grant, principal, source)
    assert (authority.role, authority.store_id) == ("owner", context.identity.store_id)
    authorizer.assert_current(authority)
    with pytest.raises(PermissionDenied, match="already used"):
        authorizer.authorize(grant, principal, source)

    # 다른 키로 서명했거나 서명 뒤에 접수자를 바꾼 요청은 위조입니다.
    _, fresh, _, _ = _authority(production, grant_id="replay-grant-2")
    forged_key = sign_grant(b"f" * 32, fresh)
    with pytest.raises(PermissionDenied, match="forged"):
        authorizer.authorize(forged_key, principal, source)
    other_actor = "55555555-5555-4555-8555-555555555555"
    with pytest.raises(PermissionDenied, match="forged"):
        authorizer.authorize(replace(fresh, actor_id=other_actor), principal, source)
    # 서명이 맞아도 원본 run의 접수자와 다르면 거부합니다.
    _, other, _, _ = _authority(production, grant_id="replay-grant-3", actor_id=other_actor)
    with pytest.raises(PermissionDenied, match="source"):
        authorizer.authorize(other, principal, source)

    # 과거 권한 재사용: 멤버십을 회수하면 이미 받은 권한도, 새 요청 표도 막힙니다.
    _, later, _, _ = _authority(production, grant_id="replay-grant-4")
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        authorizer.assert_current(authority)
    with pytest.raises(PermissionDenied):
        authorizer.authorize(later, principal, source)


def test_the_effect_counter_sees_a_real_memory_write(production):
    """대조군: 이 표 집합이 실제 기억 쓰기를 못 보면 위 시험의 변화 없음은 의미가 없습니다."""
    services, _, _, _, _, context, env = production
    before = effects(env)
    services.memory.save(
        env["access"],
        store_id=context.identity.store_id,
        category="store_fact",
        text="대조군 기억입니다.",
        idempotency_key="replay-control-memory",
    )
    after = effects(env)
    # 실측: 기억 한 건 저장에서 agent_store 행이 2개 늘었다(2에서 4). 개수는 단언하지 않는다.
    assert after["agent_store"] > before["agent_store"]
    assert {k: v for k, v in after.items() if k != "agent_store"} == {
        k: v for k, v in before.items() if k != "agent_store"
    }
