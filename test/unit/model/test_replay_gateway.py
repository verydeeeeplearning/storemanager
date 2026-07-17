from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest
from src.domain.interfaces.ports import PrivacyDecision, TokenBudget
from src.infrastructure.agents.model_replay import (
    InMemoryInnerModelReplayStore,
    ModelReplayConflict,
    ModelReplayPending,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.replay_gateway import (
    ReplayModelGateway,
    outer_model_replay_binding,
)
from test.builders import make_identity, make_model_request, make_model_usage, make_policy

_BUDGET = TokenBudget(
    max_input_tokens=10_000,
    max_output_tokens=2_000,
    max_cost_krw=10_000,
)


class _CountingLedger:
    def __init__(self) -> None:
        self.inner = InMemoryModelBudgetLedger()
        self.reserve_calls = 0
        self.settle_calls = 0

    def reserve(self, *args: Any, **kwargs: Any) -> Any:
        self.reserve_calls += 1
        return self.inner.reserve(*args, **kwargs)

    def settle(self, *args: Any, **kwargs: Any) -> None:
        self.settle_calls += 1
        self.inner.settle(*args, **kwargs)


def _request() -> Any:
    request_id = "mr:outer:replay:1"
    privacy = PrivacyDecision(
        decision_id="privacy:outer:1",
        request_id=request_id,
        purpose="manual_check",
        data_class="internal",
        allowed_provider_transfer=True,
        redaction_profile="default",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version="pv1",
        data_classification_row_id="DCM-001",
        data_classification_policy_ref="dc1",
    )
    return make_model_request(
        request_id=request_id,
        identity=make_identity(run_id="outer-replay-run", model_name="claude"),
        provider_allowlist=("anthropic",),
        privacy_decision=privacy,
        raw_payload={"input": "opaque reviewed context"},
        output_schema_ref="agent-decision.v2",
        lease_owner="worker-a",
        run_version=4,
    )


def _gateway() -> tuple[ReplayModelGateway, list[dict[str, Any]], _CountingLedger]:
    provider_calls: list[dict[str, Any]] = []
    ledger = _CountingLedger()
    provider_output = json.dumps(
        {
            "action": "NO_ACTION",
            "tool_name": None,
            "arguments": {},
            "evidence_refs": [],
            "reason": "reviewed result",
            "uncertainty": "low",
        },
        separators=(",", ":"),
    )

    def provider(payload: dict[str, Any]) -> tuple[str, Any]:
        provider_calls.append(payload)
        return provider_output, make_model_usage(model_name="claude")

    base = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
        budget_ledger=ledger,
    )
    return (
        ReplayModelGateway(
            gateway=base,
            replay_store=InMemoryInnerModelReplayStore(),
        ),
        provider_calls,
        ledger,
    )


def test_outer_checkpoint_retry_replays_exact_typed_result_without_gateway_reentry() -> None:
    gateway, provider_calls, ledger = _gateway()
    request = _request()
    policy = make_policy(
        provider_allowlist=("anthropic",),
        allowed_models=("claude",),
    )

    first = gateway.complete(request, policy, _BUDGET)
    replayed = gateway.complete(
        replace(request, lease_owner="worker-b", run_version=5),
        policy,
        _BUDGET,
    )

    assert replayed == first
    assert replayed.structured_output is not None
    assert len(provider_calls) == ledger.reserve_calls == ledger.settle_calls == 1


def test_outer_replay_binding_rejects_request_policy_and_budget_drift() -> None:
    gateway, provider_calls, ledger = _gateway()
    request = _request()
    policy = make_policy(
        provider_allowlist=("anthropic",),
        allowed_models=("claude",),
    )
    gateway.complete(request, policy, _BUDGET)

    drifted = (
        (replace(request, prompt_ref="prompt:drift"), policy, _BUDGET),
        (request, replace(policy, trace_policy_ref="trace:drift"), _BUDGET),
        (request, policy, replace(_BUDGET, max_output_tokens=1_999)),
    )
    for changed_request, changed_policy, changed_budget in drifted:
        with pytest.raises(ModelReplayConflict, match="binding collision"):
            gateway.complete(changed_request, changed_policy, changed_budget)

    assert len(provider_calls) == ledger.reserve_calls == ledger.settle_calls == 1


def test_pending_outer_claim_fails_closed_without_provider_or_budget_call() -> None:
    gateway, provider_calls, ledger = _gateway()
    request = _request()
    policy = make_policy(
        provider_allowlist=("anthropic",),
        allowed_models=("claude",),
    )
    store = gateway.replay_store
    store.claim(request, policy, outer_model_replay_binding(request, policy, _BUDGET))

    with pytest.raises(ModelReplayPending, match="unresolved durable claim"):
        gateway.complete(request, policy, _BUDGET)

    assert provider_calls == []
    assert ledger.reserve_calls == ledger.settle_calls == 0
