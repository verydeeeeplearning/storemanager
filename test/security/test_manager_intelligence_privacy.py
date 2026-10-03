"""Private intake policy is explicit and cannot change existing frozen DCM registries."""

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import ModelDecision
from src.infrastructure.agents.model_seam import build_agent_model_request
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_model_usage, make_run_context

pytestmark = pytest.mark.security


def request_and_policy(**changes):
    ctx = make_run_context(provider_allowlist=("openai",))
    ctx = replace(ctx, policy=replace(ctx.policy, data_classification_policy_ref="manager-dc-v1"))
    values = dict(
        purpose="manager_intake",
        data_class="confidential",
        data_classification_row_id="DCM-009",
        trace_policy="metrics_only",
        legal_basis="contract",
        allowed_provider_transfer=False,
        prompt_ref="manager:intake:v1",
        raw_payload={"messages": [{"role": "user", "content": "매장의 마진을 조사해 주세요."}]},
    )
    values.update(changes)
    return build_agent_model_request(ctx, **values), ctx.policy, ctx.control.token_budget


def gateway():
    seen = []

    def provider(payload):
        seen.append(payload)
        return "candidate", make_model_usage()

    return StaticModelGateway(provider=provider, provider_name="openai", model_name="claude"), seen


def test_private_intake_has_its_own_policy_and_no_payload_trace():
    request, policy, budget = request_and_policy()
    gw, seen = gateway()
    assert gw.complete(request, policy, budget).decision is ModelDecision.REDACT_AND_EXECUTE
    assert len(seen) == 1
    assert request.trace_policy == "metrics_only"


@pytest.mark.parametrize("policy_ref", ["dc1", "static-dc"])
def test_old_frozen_policies_do_not_acquire_a_new_private_transfer_row(policy_ref):
    request, policy, budget = request_and_policy()
    request = replace(
        request,
        privacy_decision=replace(
            request.privacy_decision, data_classification_policy_ref=policy_ref
        ),
    )
    policy = replace(policy, data_classification_policy_ref=policy_ref)
    gw, seen = gateway()
    assert gw.complete(request, policy, budget).decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    "changes",
    [
        {"purpose": "manual_check"},
        {"trace_policy": "redacted_trace"},
        {"legal_basis": "legitimate_interest"},
    ],
)
def test_private_row_cannot_be_borrowed_for_another_purpose_or_trace(changes):
    request, policy, budget = request_and_policy(**changes)
    gw, seen = gateway()
    assert gw.complete(request, policy, budget).decision is ModelDecision.BLOCK
    assert seen == []


def test_declared_personal_identity_in_unstructured_message_is_blocked_before_provider():
    request, policy, budget = request_and_policy(pii_categories=("personal_name", "staff_id"))
    gw, seen = gateway()
    assert gw.complete(request, policy, budget).decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    "category", ["credential_secret", "tax_document", "staff_photo", "national_id"]
)
def test_private_intake_row_cannot_lower_declared_restricted_data(category):
    request, policy, budget = request_and_policy(pii_categories=(category,))
    gw, seen = gateway()
    assert gw.complete(request, policy, budget).decision is ModelDecision.BLOCK
    assert seen == []
