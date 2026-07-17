from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from src.domain.interfaces.ports import AgentDecision, ModelDecision, ModelResult
from src.infrastructure.agents.model_replay import (
    InMemoryInnerModelReplayStore,
    ModelReplayConflict,
    ModelReplayPending,
)
from test.builders import make_model_request, make_model_usage, make_policy


def _result(request_id: str, *, reason: str = "bounded result") -> ModelResult:
    return ModelResult(
        request_id=request_id,
        decision=ModelDecision.EXECUTE,
        output_ref='{"action":"NO_ACTION"}',
        structured_output=AgentDecision(
            "NO_ACTION",
            None,
            {},
            ("fact:1",),
            reason,
        ),
        usage=make_model_usage(model_name="claude"),
    )


def test_concurrent_claim_allows_one_provider_owner_and_fails_closed_for_peer() -> None:
    store = InMemoryInnerModelReplayStore()
    request = make_model_request(request_id="inner:concurrent:1")
    policy = make_policy()

    def claim() -> str:
        try:
            value = store.claim(request, policy, "a" * 64)
        except ModelReplayPending:
            return "pending"
        return "owner" if value.owner_token else "replay"

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda _: claim(), range(8)))

    assert outcomes.count("owner") == 1
    assert outcomes.count("pending") == 7


def test_completed_result_replays_exactly_and_binding_collision_fails_closed() -> None:
    store = InMemoryInnerModelReplayStore()
    request = make_model_request(request_id="inner:replay:1")
    policy = make_policy()
    claim = store.claim(request, policy, "b" * 64)
    assert claim.owner_token is not None
    saved = store.complete(
        request,
        policy,
        "b" * 64,
        claim.owner_token,
        _result(request.request_id),
    )

    replayed = store.claim(request, policy, "b" * 64).result

    assert replayed == saved
    with pytest.raises(ModelReplayConflict, match="binding collision"):
        store.claim(request, policy, "c" * 64)


def test_pii_result_is_never_completed_into_replay_storage() -> None:
    store = InMemoryInnerModelReplayStore()
    request = make_model_request(request_id="inner:pii:1")
    policy = make_policy()
    claim = store.claim(request, policy, "d" * 64)
    assert claim.owner_token is not None

    with pytest.raises(ModelReplayConflict, match="PII"):
        store.complete(
            request,
            policy,
            "d" * 64,
            claim.owner_token,
            _result(request.request_id, reason="contact owner@example.com"),
        )

    with pytest.raises(ModelReplayPending):
        store.claim(request, policy, "d" * 64)
    assert "owner@example.com" not in repr(store._records)


def test_generic_person_name_field_is_never_completed_into_replay_storage() -> None:
    store = InMemoryInnerModelReplayStore()
    request = make_model_request(request_id="inner:pii:name:1")
    policy = make_policy()
    claim = store.claim(request, policy, "f" * 64)
    assert claim.owner_token is not None
    base = _result(request.request_id)
    result = ModelResult(
        request_id=base.request_id,
        decision=base.decision,
        output_ref=base.output_ref,
        structured_output=AgentDecision(
            "NO_ACTION",
            None,
            {"name": "Jane Doe"},
            ("fact:1",),
            "bounded result",
        ),
        usage=base.usage,
        reason=base.reason,
    )

    with pytest.raises(ModelReplayConflict, match="PII"):
        store.complete(request, policy, "f" * 64, claim.owner_token, result)

    with pytest.raises(ModelReplayPending):
        store.claim(request, policy, "f" * 64)
    assert "Jane Doe" not in repr(store._records)


def test_inconsistent_cost_evidence_is_never_completed() -> None:
    store = InMemoryInnerModelReplayStore()
    request = make_model_request(request_id="inner:cost:1")
    policy = make_policy()
    claim = store.claim(request, policy, "e" * 64)
    assert claim.owner_token is not None
    result = _result(request.request_id)
    result = ModelResult(
        request_id=result.request_id,
        decision=result.decision,
        output_ref=result.output_ref,
        structured_output=result.structured_output,
        usage={**result.usage, "estimated_cost_krw": result.usage["estimated_cost_krw"] + 1},
        reason=result.reason,
    )

    with pytest.raises(ModelReplayConflict, match="cost evidence"):
        store.complete(request, policy, "e" * 64, claim.owner_token, result)

    with pytest.raises(ModelReplayPending):
        store.claim(request, policy, "e" * 64)
