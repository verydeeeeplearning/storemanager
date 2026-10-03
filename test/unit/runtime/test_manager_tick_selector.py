"""A private manager run must never enter the legacy donor/workflow driver."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.composition.runtime import build_agent_tick_driver
from test.builders import make_run_context
from test.fakes import FakeTenantScope


def _for(ctx, manager=None, plan=None):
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
        manager_intake_for=manager,
        manager_plan_for=plan,
    )


def setup():
    ctx = make_run_context(capability="mgr01")
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity,
            authority_context={
                "manager_stage": "interpret",
                "manager_instruction_ref": "manager.intake.v1",
            },
        ),
        policy=replace(
            ctx.policy,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            delegation_policy_ref=NO_DELEGATION_POLICY_REF,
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
    with pytest.raises(InvalidValue, match="typed intake consumer"):
        _for(ctx)(claimed, scope)


def test_plan_selector_uses_only_private_plan_consumer():
    ctx, claimed, scope = setup()
    authority = {
        "manager_stage": "plan",
        "manager_feature_id": "F05",
        "manager_instruction_ref": "manager.margin.v1",
        "manager_subject_kind": "intent_draft",
        "manager_draft_policy_ref": ctx.policy.delegation_policy_ref,
        "manager_draft_policy_version": ctx.policy.delegation_policy_version,
        "manager_draft_policy_hash": ctx.policy.delegation_policy_hash,
        "manager_draft_authorization_digest": ctx.policy.compiled_authorization_digest,
    }
    ctx = replace(ctx, identity=replace(ctx.identity, authority_context=authority))
    seen = []
    assert (
        _for(
            ctx,
            lambda *args: (_ for _ in ()).throw(AssertionError()),
            lambda *args: seen.append(args) or "privateplan",
        )(claimed, scope)
        == "privateplan"
    )
    assert seen == [(ctx, claimed, scope)]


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
@pytest.mark.parametrize("change", ["trace", "tools", "delegation", "a0", "stage", "feature"])
def test_interpretation_dispatch_rejects_business_or_trace_authority(change):
    ctx, claimed, scope = setup()
    if change in {"stage", "feature"}:
        authority = {**ctx.identity.authority_context}
        authority.update(
            {"manager_stage": "plan"} if change == "stage" else {"manager_feature_id": "F03"}
        )
        invalid = replace(ctx, identity=replace(ctx.identity, authority_context=authority))
    else:
        values = {
            "trace": {"trace_policy_ref": "trace-redacted-v1"},
            "tools": {"allowed_tools": {"manager_margin_compute": "R2"}},
            "delegation": {"delegation_policy_ref": "delegation-policy:business"},
            "a0": {"allowed_a0_actions": ("send",)},
        }[change]
        invalid = replace(ctx, policy=replace(ctx.policy, **values))
    expected = "typed plan consumer" if change == "stage" else "interpretation profile"
    with pytest.raises(InvalidValue, match=expected):
        _for(invalid, lambda *args: (_ for _ in ()).throw(AssertionError()))(claimed, scope)
