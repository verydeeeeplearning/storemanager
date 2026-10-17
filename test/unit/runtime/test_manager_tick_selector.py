"""A private manager run must never enter the legacy donor/workflow driver.

PLAN70 8.4: the older interpretation, plan, recheck, reassessment and round stages were
removed, so the selector accepts only the native `agent` stage. Every other stage is refused
instead of falling through to the donor path (`test_manager_agent_switch.py` covers each name).
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.composition.runtime import build_agent_tick_driver
from test.builders import make_run_context
from test.fakes import FakeTenantScope

_OWNER = "44444444-4444-4444-8444-444444444444"
_STORE = "55555555-5555-4555-8555-555555555555"


def _for(ctx, manager_agent=None):
    def forbidden(*args, **kwargs):
        raise AssertionError("manager reached the legacy branch")

    return build_agent_tick_driver(
        resolve_context=lambda *args, **kwargs: ctx,
        approvals=None,
        gateway=None,
        instruction_for=forbidden,
        checkpointer_for=forbidden,
        prepared_decision_for=forbidden,
        kernel_tools_for=forbidden,
        manager_agent_for=manager_agent,
    )


def setup():
    ctx = make_run_context(capability="mgr01")
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity,
            store_id=_STORE,
            actor_role="platform_service_account",
            auth_type="platform_service_account",
            caller_actor_id=_OWNER,
            authority_context={
                "manager_stage": "agent",
                "manager_instruction_ref": "manager.agent.v1",
                "acting_for_actor_id": _OWNER,
                "acting_for_role": "owner",
            },
        ),
        policy=replace(
            ctx.policy,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            delegation_policy_ref="manager-internal-v1",
            allowed_tools={},
        ),
    )
    claimed = SimpleNamespace(run_id=ctx.identity.run_id, lease_owner="worker", run_version=1)
    return ctx, claimed, FakeTenantScope(ctx.identity.tenant_id)


def test_manager_selector_calls_only_the_injected_typed_consumer():
    ctx, claimed, scope = setup()
    seen = []
    driver = _for(ctx, lambda *args: seen.append(args) or "actual-private-stage")
    assert driver(claimed, scope) == "actual-private-stage"
    assert seen == [(ctx, claimed, scope)]


def test_missing_manager_consumer_is_an_explicit_failure():
    ctx, claimed, scope = setup()
    with pytest.raises(InvalidValue, match="autonomous graph driver"):
        _for(ctx)(claimed, scope)


@pytest.mark.security
def test_manager_cannot_borrow_default_privacy_or_a_business_workflow():
    ctx, claimed, scope = setup()
    for invalid in (
        replace(ctx, policy=replace(ctx.policy, data_classification_policy_ref="dc1")),
        replace(ctx, workflow=object()),
    ):
        with pytest.raises(InvalidValue):
            _for(invalid, lambda *args: (_ for _ in ()).throw(AssertionError()))(claimed, scope)


@pytest.mark.security
@pytest.mark.parametrize("change", ["trace", "tools", "delegation", "role", "store"])
def test_agent_dispatch_rejects_business_or_trace_authority(change):
    ctx, claimed, scope = setup()
    if change == "role":
        invalid = replace(ctx, identity=replace(ctx.identity, actor_role="owner"))
    elif change == "store":
        invalid = replace(ctx, identity=replace(ctx.identity, store_id=None))
    else:
        values = {
            "trace": {"trace_policy_ref": "trace-redacted-v1"},
            "tools": {"allowed_tools": {"outbound_message_send": "R2"}},
            "delegation": {"delegation_policy_ref": "delegation-policy:business"},
        }[change]
        invalid = replace(ctx, policy=replace(ctx.policy, **values))
    with pytest.raises(InvalidValue, match="frozen service-owned store authority"):
        _for(invalid, lambda *args: (_ for _ in ()).throw(AssertionError()))(claimed, scope)
