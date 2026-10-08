from __future__ import annotations

import json
from dataclasses import replace
from types import MappingProxyType

import pytest
from src.domain.interfaces.ports import ActionRiskTier, ExternalEffect, ToolResult, ToolSpec
from src.infrastructure.kernel.policy_hook import (
    TOOL_SPECS,
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    StaticToolRegistry,
    ToolArgumentSchema,
    ToolPolicyViolation,
)
from test.builders import make_identity, make_policy, make_tool_call
from test.support.audit_sinks import InMemoryAuditSink


def _canonical_call(tool_name: str = "state_query"):
    spec = TOOL_SPECS[tool_name]
    return make_tool_call(
        tool_name,
        category=spec.category,
        tier=spec.action_risk_tier,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
    )


def test_receipt_key_requires_cryptographic_strength():
    with pytest.raises(ValueError, match="at least 32 bytes"):
        StaticToolPolicyGateway(receipt_key=b"short")


def test_registry_denies_unknown_capability_and_exposes_json_schema():
    registry = StaticToolRegistry()
    spec = registry.resolve("draft_grant_match", "mon03")

    assert spec is not None
    assert registry.resolve("draft_grant_match", "peo01") is None
    assert registry.resolve("unknown", "mon03") is None
    public = json.loads(json.dumps(dict(spec.arguments_schema), sort_keys=True))
    assert public["additionalProperties"] is False
    assert set(public["required"]) == {"grant_external_id", "draft_fields"}


def test_registry_binding_exposes_only_canonical_executable_tools():
    registry = StaticToolRegistry().bind_executables({"okf_search", "review_labor_calculation"})

    assert registry.resolve("okf_search", "mon03") is not None
    assert registry.resolve("review_labor_calculation", "lab01") is not None
    assert registry.resolve("review_labor_calculation", "peo01") is None
    assert registry.resolve("notify_send", "") is None
    with pytest.raises(ValueError, match="absent from the canonical registry"):
        StaticToolRegistry().bind_executables({"missing_executor"})


@pytest.mark.parametrize(
    ("call_change", "policy_change"),
    [
        ({}, {"tenant_id": "other-tenant"}),
        ({"policy_version": "stale"}, {}),
        ({"identity": make_identity(policy_version="stale")}, {}),
        ({"identity": make_identity(tool_registry_version="stale")}, {}),
        ({"identity": make_identity(actor_id="")}, {}),
        ({"identity": make_identity(actor_role="")}, {}),
    ],
)
def test_identity_policy_and_registry_binding_is_fail_closed(call_change, policy_change):
    call = replace(_canonical_call(), **call_change)
    policy = replace(make_policy(allowed_tools={"state_query": "R0"}), **policy_change)

    assert StaticToolPolicyGateway().authorize(call, policy).kind == "DENY"


def test_server_schema_and_authority_arguments_cannot_be_forged():
    gateway = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"state_query": "R0"})
    call = _canonical_call()

    assert gateway.authorize(replace(call, args_schema_ref="schema:forged"), policy).kind == "DENY"
    assert gateway.authorize(replace(call, input_schema_hash="forged"), policy).kind == "DENY"
    assert gateway.authorize(replace(call, input_schema_hash=None), policy).kind == "DENY"
    assert gateway.authorize(replace(call, arguments={"unknown": 1}), policy).kind == "DENY"
    assert (
        gateway.authorize(
            replace(call, arguments={"tenant_id": call.identity.tenant_id}), policy
        ).kind
        == "DENY"
    )


def test_notification_risk_is_split_into_two_server_owned_tools():
    gateway = StaticToolPolicyGateway()
    arguments = {"target_id": "staff-1", "channel": "app", "message_type": "notice"}
    in_app = TOOL_SPECS["notify_in_app"]
    external = TOOL_SPECS["notify_send"]
    in_app_call = make_tool_call(
        in_app.name,
        category=in_app.category,
        tier=in_app.action_risk_tier,
        args_schema_ref=in_app.args_schema_ref,
        input_schema_hash=in_app.input_schema_hash,
        arguments=arguments,
    )
    external_call = replace(
        in_app_call,
        tool_call_id="tc-notify-send",
        tool_name=external.name,
        action_risk_tier=external.action_risk_tier,
        args_schema_ref=external.args_schema_ref,
        input_schema_hash=external.input_schema_hash,
    )
    policy = make_policy(allowed_tools={in_app.name: "R2", external.name: "R3"})

    assert gateway.authorize(in_app_call, policy).kind == "EXECUTE_SYNC"
    assert gateway.authorize(external_call, policy).kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL"


def test_sanitizer_runs_before_receipt_and_failure_denies():
    schema = ToolArgumentSchema(
        properties=MappingProxyType({"query": "string"}), required=frozenset({"query"})
    )
    spec = ToolSpec(
        name="safe_lookup",
        category="read",
        action_risk_tier=ActionRiskTier.R0,
        args_schema_ref="schema:safe_lookup",
        input_schema_hash=schema.hash_for("safe_lookup"),
        sanitizer_policy_ref="sanitize:strip",
        external_effect=ExternalEffect.NONE,
    )
    call = make_tool_call(
        "safe_lookup",
        category="read",
        tier=ActionRiskTier.R0,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        arguments={"query": "  espresso  "},
    )
    policy = make_policy(allowed_tools={"safe_lookup": "R0"})
    gateway = StaticToolPolicyGateway(
        registry=StaticToolRegistry({"safe_lookup": spec}),
        schemas={spec.args_schema_ref: schema},
        sanitizers={"sanitize:strip": lambda args: {"query": args["query"].strip()}},
    )

    prepared = gateway.prepare(call, policy)
    assert prepared.decision.kind == "EXECUTE_SYNC"
    assert prepared.arguments == {"query": "espresso"}
    assert prepared.call.arguments == prepared.arguments
    assert prepared.canonical_bytes == b'{"query":"espresso"}'
    assert prepared.call.input_payload_ref == f"sha256:{prepared.payload_hash}"
    gateway.verify_authorization(prepared.call, prepared.decision, policy)
    assert (
        gateway.authorize(
            replace(call, tool_call_id="tc-too-large", arguments={"query": "x" * 70_000}),
            policy,
        ).kind
        == "DENY"
    )

    def broken(_args):
        raise ValueError("bad payload")

    denied = StaticToolPolicyGateway(
        registry=StaticToolRegistry({"safe_lookup": spec}),
        schemas={spec.args_schema_ref: schema},
        sanitizers={"sanitize:strip": broken},
    ).authorize(call, policy)
    assert denied.kind == "DENY"
    assert "sanitizer" in denied.reason


def test_configured_quota_requires_durable_admission_and_denial_blocks_handler():
    class DenyQuota:
        def admit(self, call, *, per_run_limit, tenant_daily_limit):  # noqa: ANN001, ANN201
            return False

    call = _canonical_call()
    policy = make_policy(allowed_tools={"state_query": "R0"}, autonomy_limits={"max_tool_calls": 1})
    gateway = StaticToolPolicyGateway(quota=DenyQuota())
    called = 0

    def handler(_args):
        nonlocal called
        called += 1
        return ToolResult(tool_call_id=call.tool_call_id, success=True)

    with pytest.raises(ToolPolicyViolation, match="quota"):
        PolicyBoundExecutor(gateway).execute(call, policy, handler)
    assert called == 0


@pytest.mark.parametrize(
    "identity_change",
    [
        {"tenant_id": "other-tenant"},
        {"store_id": "other-store"},
        {"actor_id": "other-actor"},
        {"actor_role": "other-role"},
    ],
)
def test_stateless_result_receipt_survives_restart_and_binds_identity(identity_change):
    key = b"shared-production-secret-for-test"
    call = _canonical_call()
    policy = make_policy(allowed_tools={"state_query": "R0"})
    first = StaticToolPolicyGateway(receipt_key=key)
    decision = first.authorize(call, policy)
    second_sink = InMemoryAuditSink()
    second = StaticToolPolicyGateway(receipt_key=key, audit_sink=second_sink)
    result = ToolResult(tool_call_id=call.tool_call_id, success=True, payload_ref="result:1")

    second.record_result(call, decision, result)
    assert second_sink.entries[-1]["event"] == "record_result"
    assert second_sink.entries[-1]["tenant_id"] == call.identity.tenant_id

    forged = replace(call, identity=replace(call.identity, **identity_change))
    with pytest.raises(ToolPolicyViolation, match="receipt"):
        second.record_result(forged, decision, result)


def test_authority_audit_failure_denies_before_handler():
    class BrokenSink:
        def record(self, _entry):  # noqa: ANN001, ANN201
            raise OSError("database unavailable")

    gateway = StaticToolPolicyGateway(audit_sink=BrokenSink())
    call = _canonical_call()
    policy = make_policy(allowed_tools={"state_query": "R0"})
    called = 0

    def handler(_args):
        nonlocal called
        called += 1
        return ToolResult(tool_call_id=call.tool_call_id, success=True)

    with pytest.raises(ToolPolicyViolation, match="audit sink unavailable"):
        PolicyBoundExecutor(gateway).execute(call, policy, handler)
    assert called == 0


def test_audit_event_is_immutable_and_contains_authority_dimensions():
    sink = InMemoryAuditSink()
    gateway = StaticToolPolicyGateway(audit_sink=sink)
    call = _canonical_call()
    decision = gateway.authorize(call, make_policy(allowed_tools={"state_query": "R0"}))

    assert decision.kind == "EXECUTE_SYNC"
    event = gateway.audit[-1]
    assert event["tenant_id"] == call.identity.tenant_id
    assert event["actor_id"] == call.identity.actor_id
    assert event["actor_role"] == call.identity.actor_role
    assert event["policy_version"] == call.policy_version
    assert event["tool_registry_version"] == call.identity.tool_registry_version
    with pytest.raises(TypeError):
        event["event"] = "forged"  # type: ignore[index]


def test_policy_bound_executor_passes_only_canonical_arguments_and_audits_failure():
    schema = ToolArgumentSchema(
        properties=MappingProxyType({"query": "string"}), required=frozenset({"query"})
    )
    spec = ToolSpec(
        name="safe_lookup",
        category="read",
        action_risk_tier=ActionRiskTier.R0,
        args_schema_ref="schema:safe_lookup",
        input_schema_hash=schema.hash_for("safe_lookup"),
        sanitizer_policy_ref="sanitize:strip",
        external_effect=ExternalEffect.NONE,
    )
    gateway = StaticToolPolicyGateway(
        receipt_key=b"receipt-key-must-be-at-least-32b",
        registry=StaticToolRegistry({spec.name: spec}),
        schemas={spec.args_schema_ref: schema},
        sanitizers={"sanitize:strip": lambda args: {"query": args["query"].strip()}},
    )
    call = make_tool_call(
        spec.name,
        category="read",
        tier=ActionRiskTier.R0,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        arguments={"query": "  beans "},
    )
    policy = make_policy(allowed_tools={spec.name: "R0"})

    def handler(args):  # noqa: ANN001, ANN202
        assert args == {"query": "beans"}
        with pytest.raises(TypeError):
            args["query"] = "tampered"
        raise RuntimeError("adapter failed")

    with pytest.raises(RuntimeError, match="adapter failed"):
        PolicyBoundExecutor(gateway).execute(call, policy, handler)

    results = [event for event in gateway.audit if event["event"] == "record_result"]
    assert len(results) == 1
    assert results[0]["success"] == "False"
