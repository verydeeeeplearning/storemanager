"""Actual manager composition, frozen policy, private storage and measured budgets."""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.domain.services.safe_model_data import contains_person_name_field
from src.infrastructure.agents import manager_agent as agent_assembly
from src.infrastructure.agents.middleware.manager_privacy import protect_manager_checkpointer
from src.infrastructure.composition import config
from src.infrastructure.composition.manager_agent import ManagerAgentServices, _drive_manager_agent
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)
from src.infrastructure.persistence.autonomous_manager_intents import (
    PostgresAutonomousManagerIntents,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.manager_request_window import manager_request_window
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_model_usage
from test.integration.test_manager_agent_wakeup_pg import ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration

_MODEL = "deepseek-v4-flash"
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")


@pytest.fixture(autouse=True)
def checkpoint_schema(pg_admin, monkeypatch):
    del pg_admin
    saver = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    saver.conn.close()
    # The production composition opens the actual app-role, tenant-bound saver.
    monkeypatch.setattr(config, "state_db_dsn", lambda: _APP_DSN)
    monkeypatch.setenv("STOREOS_RUN_CHECKPOINTER_SETUP", "0")


@pytest.fixture(autouse=True)
def observed_graphs(monkeypatch):
    graphs = []
    actual_builder = agent_assembly.build_manager_agent

    def build(*args, **kwargs):
        graph = actual_builder(*args, **kwargs)
        graphs.append(graph)
        return graph

    monkeypatch.setattr(agent_assembly, "build_manager_agent", build)
    return graphs


@dataclass
class RecordingGateway(StaticModelGateway):
    """Observe requests without replacing any gateway privacy/budget decision."""

    requests: list = field(default_factory=list)
    provider_attempts: list = field(default_factory=list)
    fixed_response_count: int = 0

    def complete(self, request, policy, budget):
        self.requests.append(request)
        return super().complete(request, policy, budget)


@pytest.fixture
def production(wakeups, env, observed_graphs, request):
    admin, app, access = env["admin"], env["app"], env["access"]
    registry = StaticToolRegistry()
    admin.execute("UPDATE model_versions SET model_name=%s WHERE capability='mgr01'", (_MODEL,))
    admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (access.tenant_id, Jsonb([_MODEL]), Jsonb(list(MANAGER_AGENT_TOOL_NAMES))),
    )
    policies = PostgresPolicyProvider(
        app,
        registry=registry,
        provider_allowlist=("deepseek",),
        budget_caps={
            "max_turns": getattr(request, "param", 40),
            "step_budget": 400,
            "max_input_tokens": 100_000,
            "max_output_tokens_per_call": 512,
            "max_output_tokens": 20_480,
            "max_cost_krw": 10_000,
            "max_no_progress_turns": 20,
            "max_repeated_tool_calls": 30,
        },
    )
    wakeups._runs._policy_provider = policies
    admin.execute("UPDATE stores SET onboarding_state='STORE_ACTIVE'")
    admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), access.tenant_id),
    )
    admin.execute(
        "INSERT INTO watch_source_health(source_id,last_success_at) VALUES ('bizinfo',now())"
    )
    admin.execute(
        "INSERT INTO menu_costs(id,tenant_id,store_id,menu_id,name,unit_cost_krw,"
        "sell_price_krw,priced) VALUES (%s,%s,%s,'menu-coffee','검증 커피',1200,4000,true)",
        (str(uuid4()), access.tenant_id, env["conversation"].store_ids[0]),
    )
    memory = ManagerMemoryService(
        PostgresManagerMemoryRepository(app),
        retention_policy_ref="policy:manager-memory:composition-test",
        retention_seconds=3600,
    )
    memory.save(
        access,
        store_id=env["conversation"].store_ids[0],
        category="store_fact",
        # 기억은 점주의 질문("오늘 메뉴 원가를 확인해 주세요.")과 겹치는 것만 모델에 간다.
        text="메뉴 원가를 볼 때 주말에는 커피 주문이 많습니다.",
        idempotency_key="initial-store-memory",
    )
    sources = PostgresManagerWorkSources(app, expected_grant_sources=("bizinfo",))
    repository = PostgresAutonomousManagerIntents(
        wakeups,
        sources=sources,
        cases=PostgresManagerCaseRepository(app),
        current_policy=lambda cur, ctx: policies.snapshot_from_cursor(
            cur, ctx.identity, capability="mgr01"
        ),
        retention_policy_ref="retention:accepted-manager-work:composition-test",
        retention_seconds=14 * 86400,
    )
    intents = AutonomousManagerIntents(
        repository,
        wakeups._access,
        run_access=wakeups.resolve_access,
        assert_current=wakeups.assert_current,
    )
    services = ManagerAgentServices(
        env["processing"],
        sources,
        registry,
        policies,
        wakeups._access,
        wakeups,
        PostgresManagerAgentMessages(wakeups),
        memory,
        intents,
    )
    result = ensure(wakeups, env)
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    claimed = PostgresRunQueue(app, lease_seconds=900).claim_due("composition-worker", scope)
    assert len(claimed) == 1 and claimed[0].run_id == result.run_id
    # The outer runtime enters running before handing its claim to the agent driver.
    admin.execute("UPDATE graph_runs SET status='running' WHERE run_id=%s", (result.run_id,))
    run_store = PostgresRunStateStore(app)
    resolver = RunContextResolver(run_store=run_store, staged_admission=frozenset({"mgr01"}))
    context = resolver.resolve(
        result.run_id,
        scope,
        lease_owner=claimed[0].lease_owner,
        run_version=claimed[0].run_version,
    )
    trajectory = PostgresTrajectoryStore(app)
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(
            trajectory_store=trajectory, otel_exporter=OtelTraceExporter(tracer=None)
        ),
        trajectory_store=trajectory,
        run_store=run_store,
        conn_factory=app,
    )
    env["composition_graphs"] = observed_graphs
    return services, claimed[0], scope, resolver, tracer, context, env


def gateway_for(production, responses):
    calls = []

    def fixed_provider(payload):
        calls.append(payload)
        assert len(calls) <= len(responses), "unexpected model call after fixed transcript"
        text, tool_calls = responses[len(calls) - 1]
        return (
            text,
            make_model_usage(model_name=_MODEL, input_tokens=32, output_tokens=16),
            tool_calls,
        )

    gateway = RecordingGateway(
        provider=fixed_provider,
        provider_name="deepseek",
        model_name=_MODEL,
        budget_ledger=PostgresModelBudgetLedger(production[-1]["app"]),
        provider_attempts=calls,
        fixed_response_count=len(responses),
    )
    return gateway, calls


def drive(production, gateway):
    services, claimed, scope, resolver, tracer, _, env = production
    try:
        with manager_request_window(900):
            return _drive_manager_agent(
                services,
                env["app"],
                claimed=claimed,
                scope=scope,
                resolver=resolver,
                gateway=gateway,
                tracer=tracer,
                initial_context=resolver.resolve(
                    claimed.run_id,
                    scope,
                    lease_owner=claimed.lease_owner,
                    run_version=claimed.run_version,
                ),
            )
    except Exception as exc:
        try:
            metadata = failure_metadata(production, gateway, exc)
        except Exception as diagnostic_error:
            metadata = {"diagnostic_error_kind": type(diagnostic_error).__name__}
        print(json.dumps(metadata, sort_keys=True))
        raise


def _digest(value):
    return sha256(str(value).encode()).hexdigest()


def _field_key(value):
    return value if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,64}", str(value)) else "hashed-key"


def _content_shape(value, path="content", depth=0):
    """Only structure and hashes leave this test's failure diagnostic boundary."""
    if depth > 16:
        return [{"path": path, "kind": "depth_over_16"}]
    if isinstance(value, str):
        result = [
            {"path": path, "kind": "str", "bytes": len(value.encode()), "sha256": _digest(value)}
        ]
        if value.lstrip().startswith(("{", "[")):
            try:
                decoded = json.loads(value)
            except (ValueError, RecursionError):
                pass
            else:
                result.extend(_content_shape(decoded, path + ".json", depth + 1))
        return result
    if isinstance(value, Mapping):
        result = []
        for key, item in list(value.items())[:100]:
            item_path = path + "." + _field_key(key)
            if not isinstance(item, (Mapping, list, tuple)) and contains_person_name_field(
                {key: item}
            ):
                result.append(
                    {"path": item_path, "kind": "identity_field", "sha256": _digest(item)}
                )
            result.extend(_content_shape(item, item_path, depth + 1))
        return result
    if isinstance(value, (list, tuple)):
        return [
            row
            for index, item in enumerate(value[:100])
            for row in _content_shape(item, f"{path}[{index}]", depth + 1)
        ]
    return [{"path": path, "kind": type(value).__name__}]


def _snapshot_metadata(snapshot):
    values = snapshot.values
    return {
        "next": list(snapshot.next),
        "created_at_present": snapshot.created_at is not None,
        "step": snapshot.metadata.get("step") if snapshot.metadata else None,
        "source": snapshot.metadata.get("source") if snapshot.metadata else None,
        "message_count": len(values.get("messages", ())),
        "model_call_count": sum(message.type == "ai" for message in values.get("messages", ())),
        "messages": [
            {
                "kind": message.type,
                "content_sha256": _digest(message.content),
                "tool_call_names": [
                    call.get("name") for call in getattr(message, "tool_calls", ())
                ],
            }
            for message in values.get("messages", ())
        ],
        "tasks": [
            {
                "name": task.name,
                "error_kind": type(task.error).__name__,
                "known_error_kind": next(
                    (
                        kind
                        for kind in (
                            "GraphRecursionError",
                            "ModelCallBlocked",
                            "InvalidValue",
                            "PermissionDenied",
                            "VersionUnavailable",
                        )
                        if kind in str(task.error)
                    ),
                    None,
                ),
                "error_sha256": _digest(task.error),
                "interrupts": len(task.interrupts),
            }
            for task in snapshot.tasks
        ],
    }


def failure_metadata(production, gateway, exc):
    services, claimed, _, _, _, context, env = production
    meta = {
        "failure_kind": type(exc).__name__,
        "failure_sha256": _digest(exc),
        "gateway_requests": len(gateway.requests),
        "provider_attempts": len(gateway.provider_attempts),
        "fixed_response_count": gateway.fixed_response_count,
        "provider_completed_responses": sum(
            row.get("usage_provenance") == "measured" and row["decision"] != "BLOCK"
            for row in gateway.audit
        ),
        "gateway_event_names": [row["event"] for row in gateway.audit],
        "checkpoint": [],
    }
    request = gateway.requests[-1] if gateway.requests else None
    if request:
        meta["last_request_messages"] = [
            {
                "role": message.get("role"),
                "shape": _content_shape(message.get("content")),
                "tool_calls": [call.get("tool") for call in message.get("tool_calls", ())],
            }
            for message in request.raw_payload.get("messages", ())
        ]
    source = (
        env["admin"]
        .execute(
            "SELECT p.status,p.claim_generation,c.expires_at>clock_timestamp() AS source_live,"
            "r.lease_expires_at>clock_timestamp() AS run_lease_live,r.run_version "
            "FROM agent_message_processing p JOIN agent_conversation_messages m "
            "ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id "
            "JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "JOIN graph_runs r ON r.tenant_id=p.tenant_id AND r.run_id=%s WHERE p.message_id=%s",
            (claimed.run_id, env["message"].message_id),
        )
        .fetchone()
    )
    meta["source_liveness"] = dict(source)
    try:
        services.wakeups.assert_current(context)
        services.messages.assert_run_lease(context)
    except Exception as authority_error:
        meta["authority_error_kind"] = type(authority_error).__name__
    else:
        meta["authority_error_kind"] = None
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
        snapshot = graph.get_state(config)
        meta["checkpoint"].append({"boundary": "latest", **_snapshot_metadata(snapshot)})
        if snapshot.config:
            meta["checkpoint"].append(
                {"boundary": "pinned", **_snapshot_metadata(graph.get_state(snapshot.config))}
            )
    except Exception as diagnostic_error:
        meta["checkpoint_read_error_kind"] = type(diagnostic_error).__name__
    finally:
        saver.conn.close()
    return meta


def count(env, table):
    # Identifiers below are test-owned constants, never external input.
    return env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]


def assert_policy_and_budget(production, gateway, calls, expected_tools):
    _, claimed, _, _, _, context, env = production
    policy = context.policy
    assert set(policy.allowed_tools) == set(MANAGER_AGENT_TOOL_NAMES)
    assert policy.snapshot_hash.startswith("sha256:")
    assert policy.data_classification_policy_ref == "manager-dc-v1"
    assert policy.trace_policy_ref == "metrics-only-v1"
    assert all(
        request.identity == context.identity
        and request.privacy_decision.data_classification_row_id == "DCM-009"
        and request.privacy_decision.trace_policy == "metrics_only"
        and request.privacy_decision.legal_basis == "contract"
        and request.privacy_decision.allowed_provider_transfer is False
        and request.run_version == claimed.run_version
        and request.lease_owner == claimed.lease_owner
        for request in gateway.requests
    )
    assert len(gateway.requests) == len(calls)
    assert all(event["decision"] == "REDACT_AND_EXECUTE" for event in gateway.audit)
    budgets = (
        env["admin"]
        .execute(
            "SELECT status,policy_snapshot_hash,actual_input_tokens,actual_output_tokens,"
            "usage_provenance FROM model_budget_reservations WHERE run_id=%s",
            (claimed.run_id,),
        )
        .fetchall()
    )
    assert len(budgets) == len(calls) > 0
    assert all(
        row["status"] == "settled"
        and row["policy_snapshot_hash"] == policy.snapshot_hash
        and row["actual_input_tokens"] == 32
        and row["actual_output_tokens"] == 16
        and row["usage_provenance"] == "measured"
        for row in budgets
    )
    audit = (
        env["admin"]
        .execute("SELECT action,diff_ref FROM audit_log WHERE action LIKE 'tool_policy.%'")
        .fetchall()
    )
    quota = [
        json.loads(row["diff_ref"]) for row in audit if row["action"] == "tool_policy.quota_reserve"
    ]
    assert {row["tool_name"] for row in quota} == set(expected_tools)
    assert len(quota) == len(expected_tools)
    results = [
        json.loads(row["diff_ref"]) for row in audit if row["action"] == "tool_policy.record_result"
    ]
    assert {row["tool_name"] for row in results} == set(expected_tools)
    encoded = json.dumps(audit, ensure_ascii=False)
    assert "확인한 내용을 쉽게 설명해 주세요." not in encoded
    assert "연락처 010-1234-5678" not in encoded
    assert count(env, "agent_trajectory_events") >= 5 * len(calls)
    assert count(env, "checkpoints") > 0
    payload = json.dumps(calls[0], ensure_ascii=False)
    assert "<manager_store_profile>" in payload and "검증 커피" in payload
    assert "4000" in payload and "주말에는 커피 주문이 많습니다." in payload


def test_production_question_uses_real_read_memory_answer_quota_and_durable_replay(production):
    gateway, calls = gateway_for(
        production,
        [
            (
                "",
                (
                    ModelToolCall("manager_grant_context", {}, "grant-read"),
                    ModelToolCall("memory_query", {}, "memory-read"),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "memory_write",
                        {
                            "category": "owner_preference",
                            "text": "확인한 내용을 쉽게 설명해 주세요.",
                        },
                        "memory-write",
                    ),
                    ModelToolCall(
                        "manager_answer",
                        {"text": "연결된 자료를 확인했습니다. 연락처 010-1234-5678"},
                        "answer-one",
                    ),
                ),
            ),
            ("확인 결과를 대화에 저장했습니다.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    services, _, _, _, _, context, env = production
    assert count(env, "agent_manager_message_publications") == 1
    assert count(env, "manager_cases") == 0
    assert_decision_ledger_absent(env["admin"])
    assert count(env, "agent_intent_drafts") == 0
    assert "확인한 내용을 쉽게 설명해 주세요." in services.memory.context(
        env["access"], store_id=context.identity.store_id
    )
    result_id = services.messages.published_answer(context)
    assert result_id
    row = (
        env["admin"]
        .execute(
            "SELECT body FROM agent_conversation_contents c JOIN agent_conversation_messages m "
            "ON m.tenant_id=c.tenant_id AND m.content_id=c.content_id WHERE m.message_id=%s",
            (result_id,),
        )
        .fetchone()
    )
    assert "010-1234-5678" not in row["body"]
    assert_policy_and_budget(
        production,
        gateway,
        calls,
        {"manager_grant_context", "memory_query", "memory_write", "manager_answer"},
    )
    before = len(calls), count(env, "audit_log"), count(env, "agent_conversation_messages")
    assert drive(production, gateway).termination_reason == "completed"
    assert (
        len(calls),
        count(env, "audit_log"),
        count(env, "agent_conversation_messages"),
    ) == before
    assert services.messages.published_answer(context) == result_id


def test_oversized_answer_recovery_publishes_only_the_shortened_text_and_replays_once(production):
    short = "최신 회신은 일부 시간만 가능하여 전체 근무 배정은 확인되지 않았습니다."
    gateway, calls = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_answer", {"text": "가" * 667}, "long-answer"),)),
            ("", (ModelToolCall("manager_answer", {"text": short}, "short-answer"),)),
            ("확인 결과를 저장했습니다.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    services, _, _, _, _, context, env = production
    result_id = services.messages.published_answer(context)
    assert result_id is not None and count(env, "agent_manager_message_publications") == 1
    stored = (
        env["admin"]
        .execute(
            "SELECT body FROM agent_conversation_contents c JOIN agent_conversation_messages m "
            "ON m.tenant_id=c.tenant_id AND m.content_id=c.content_id WHERE m.message_id=%s",
            (result_id,),
        )
        .fetchone()
    )
    assert stored["body"] == short
    assert "answer_too_long" in str(calls[1])
    before = len(calls), count(env, "agent_conversation_messages")
    assert drive(production, gateway).termination_reason == "completed"
    assert (len(calls), count(env, "agent_conversation_messages")) == before


def test_production_task_creates_private_draft_then_human_confirmation_opens_one_case(production):
    gateway, calls = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents",
                        {
                            "items": [
                                {
                                    "kind": "task",
                                    "feature_id": "F06",
                                    "work_summary": "지원사업 확인",
                                }
                            ],
                            "goal_title": None,
                        },
                        "draft-one",
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer",
                        {"text": "지원사업 검토 초안을 만들었습니다."},
                        "answer-one",
                    ),
                ),
            ),
            ("초안을 검토해 주세요.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    services, _, _, _, _, context, env = production
    assert count(env, "agent_intent_drafts") == count(env, "agent_manager_intent_proposals") == 1
    assert count(env, "manager_cases") == 0
    assert_decision_ledger_absent(env["admin"])
    assert_policy_and_budget(
        production,
        gateway,
        calls,
        {"manager_grant_context", "manager_propose_intents", "manager_answer"},
    )
    identity = ProductIdentity(env["access"].tenant_id, env["access"].actor_id, "owner")
    reviews = services.intents.review_drafts(identity, env["message"].message_id)
    assert len(reviews) == 1
    draft = reviews[0].draft
    assert draft.producer_run_id == context.identity.run_id
    receipt = services.intents.confirm(
        identity,
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        idempotency_key="human-accept-one",
    )
    assert receipt.outcomes[0].decision_id is None and receipt.outcomes[0].case_id
    assert count(env, "manager_cases") == count(env, "agent_accepted_intent_snapshots") == 1
    assert_decision_ledger_absent(env["admin"])
    before = len(calls), count(env, "agent_intent_drafts"), count(env, "manager_cases")
    assert drive(production, gateway).termination_reason == "completed"
    assert (len(calls), count(env, "agent_intent_drafts"), count(env, "manager_cases")) == before


@pytest.mark.parametrize("production", [2], indirect=True)
@pytest.mark.parametrize("target", ["parent", "margin-research", "grant-research"])
def test_real_frozen_cap_stops_parent_and_research_before_more_provider_calls(production, target):
    read_one = ModelToolCall(
        "read_file", {"file_path": "/skills/manager/grant-research/SKILL.md"}, "read-one"
    )
    read_two = ModelToolCall(
        "read_file", {"file_path": "/skills/manager/grant-research/SKILL.md"}, "read-two"
    )
    responses = [("", (read_one,)), ("", (read_two,)), ("한도 뒤의 응답입니다.", ())]
    if target != "parent":
        responses.insert(
            0,
            (
                "",
                (
                    ModelToolCall(
                        "task", {"description": "근거 조사", "subagent_type": target}, "research"
                    ),
                ),
            ),
        )
        responses.append(("부모의 추가 응답입니다.", ()))
    gateway, calls = gateway_for(production, responses)
    outcome = drive(production, gateway)
    assert (outcome.done, outcome.termination_reason, outcome.event_name) == (
        True,
        "budget_exhausted",
        "agent.limit.model_calls",
    )
    assert len(calls) == (2 if target == "parent" else 3)
    assert_policy_and_budget(production, gateway, calls, set())
    assert production[-2].control.max_turns == 2
    assert count(production[-1], "agent_manager_message_publications") == 0
    assert count(production[-1], "manager_cases") == 0
