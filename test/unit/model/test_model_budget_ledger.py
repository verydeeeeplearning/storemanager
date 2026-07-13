from dataclasses import replace

from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from test.builders import make_model_request, make_model_usage, make_policy

_CAPS = {
    "max_input_tokens": 100,
    "max_output_tokens": 100,
    "max_cost_krw": 100,
}


def test_reservation_rejects_missing_estimator_version():
    reservation = InMemoryModelBudgetLedger().reserve(
        make_model_request(request_id="m1"),
        make_policy(budget_caps=_CAPS),
        TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100),
        estimator_version=" ",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=10,
    )

    assert reservation.allowed is False
    assert reservation.reason == "invalid model budget reservation"


def test_remaining_budget_uses_settled_usage_and_blocks_duplicate_request():
    ledger = InMemoryModelBudgetLedger()
    budget = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
    policy = make_policy(budget_caps=_CAPS)
    first = make_model_request(request_id="m1")

    reservation = ledger.reserve(
        first,
        policy,
        budget,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=80,
        reserved_cost_krw=20,
    )
    assert reservation.allowed is True
    assert (
        ledger.reserve(
            first,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=80,
            reserved_cost_krw=20,
        ).allowed
        is False
    )

    ledger.settle(
        first,
        make_model_usage(input_tokens=10, output_tokens=30, estimated_cost_krw=10),
    )
    second = replace(first, request_id="m2")
    assert (
        ledger.reserve(
            second,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=80,
            reserved_cost_krw=20,
        ).allowed
        is False
    )


def test_settlement_is_idempotent_but_changed_usage_is_rejected():
    ledger = InMemoryModelBudgetLedger()
    budget = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
    request = make_model_request(request_id="m1")
    policy = make_policy(budget_caps=_CAPS)
    usage = make_model_usage(input_tokens=10, output_tokens=20, estimated_cost_krw=5)
    assert (
        ledger.reserve(
            request,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=50,
            reserved_cost_krw=20,
        ).allowed
        is True
    )

    ledger.settle(request, usage)
    ledger.settle(request, usage)

    try:
        ledger.settle(request, {**usage, "output_tokens": 21})
    except ValueError as exc:
        assert "different usage" in str(exc)
    else:
        raise AssertionError("changed settlement must fail")


def test_in_memory_ledger_binds_full_identity_policy_and_settlement():
    ledger = InMemoryModelBudgetLedger()
    budget = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
    policy = make_policy(budget_caps=_CAPS)
    request = make_model_request(request_id="m1")
    assert (
        ledger.reserve(
            request,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=10,
            reserved_cost_krw=10,
        ).allowed
        is True
    )

    forged_identity = replace(
        request, request_id="m2", identity=replace(request.identity, actor_id="x")
    )
    forged_policy = replace(policy, approval_thresholds={"forged": "R0"})
    assert (
        ledger.reserve(
            forged_identity,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=10,
            reserved_cost_krw=10,
        ).allowed
        is False
    )
    assert (
        ledger.reserve(
            replace(request, request_id="m3"),
            forged_policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=10,
            reserved_cost_krw=10,
        ).allowed
        is False
    )

    try:
        ledger.settle(
            replace(request, identity=replace(request.identity, actor_id="x")),
            make_model_usage(),
        )
    except ValueError as exc:
        assert "identity mismatch" in str(exc)
    else:
        raise AssertionError("forged settlement identity must fail")


def test_one_frozen_run_can_budget_text_and_embedding_models_separately():
    ledger = InMemoryModelBudgetLedger()
    budget = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
    policy = make_policy(
        budget_caps=_CAPS,
        provider_allowlist=("anthropic", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    )
    text_request = make_model_request(request_id="text-1")
    embedding_request = replace(
        text_request,
        request_id="embed-1",
        provider_allowlist=("openai",),
        model_route="embedding",
    )

    assert ledger.reserve(
        text_request,
        policy,
        budget,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=10,
    ).allowed
    assert ledger.reserve(
        embedding_request,
        policy,
        budget,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=0,
        reserved_cost_krw=1,
    ).allowed
    ledger.settle(
        embedding_request,
        make_model_usage(model_name="text-embedding-3-small", output_tokens=0),
    )
