"""A detached Studio host freezes explicit limits without changing other producers."""

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.composition import decision_routing, parts
from src.infrastructure.composition.runtime import build_runtime_policy_provider
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import _DEFAULT_BUDGET_CAPS
from test.builders import make_identity
from test.unit.policy.test_postgres_policy_provider import _Cursor


@pytest.fixture(autouse=True)
def routes(monkeypatch):
    monkeypatch.setattr(parts, "_embedding_route", lambda **kwargs: None)
    monkeypatch.setattr(decision_routing, "policy_grants", lambda: ((), ()))


def test_worker_limits_are_frozen_and_do_not_change_default_producers():
    limits = {
        "max_turns": 8,
        "max_output_tokens_per_call": 2048,
        "max_output_tokens": 2048 * 8,
        "max_cost_krw": 300,
    }
    provider = build_runtime_policy_provider(
        lambda: None, registry=StaticToolRegistry(specs={}), budget_limits=limits
    )
    limits["max_turns"] = 99
    snapshot = provider.snapshot_from_cursor(
        _Cursor([]), make_identity(model_name="model-a"), capability="mon03"
    )
    assert snapshot.budget_caps["max_turns"] == 8
    assert snapshot.budget_caps["max_output_tokens_per_call"] == 2048
    assert snapshot.budget_caps["max_output_tokens"] == 2048 * 8
    assert snapshot.budget_caps["max_cost_krw"] == 300
    default = build_runtime_policy_provider(lambda: None, registry=StaticToolRegistry(specs={}))
    assert default._budget_caps == dict(_DEFAULT_BUDGET_CAPS)


def test_requested_caps_can_only_reduce_existing_caps():
    provider = build_runtime_policy_provider(
        lambda: None, registry=StaticToolRegistry(specs={}), budget_limits={"max_turns": 10**9}
    )
    assert provider._budget_caps["max_turns"] == _DEFAULT_BUDGET_CAPS["max_turns"]


@pytest.mark.parametrize(
    "limits",
    [
        {"unknown": 1},
        {"max_turns": True},
        {"max_turns": "8"},
        {"max_turns": 0},
        {"max_cost_krw": -1},
    ],
)
def test_worker_limits_reject_unknown_and_nonpositive_or_coerced_values(limits):
    with pytest.raises(InvalidValue):
        build_runtime_policy_provider(
            lambda: None, registry=StaticToolRegistry(specs={}), budget_limits=limits
        )
