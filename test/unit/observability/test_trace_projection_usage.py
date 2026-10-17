"""투영의 사용량 입력 (PLAN_71 P71-C08). 금액은 받지 않고 토큰 수만 닫힌 키로 받는다."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

import pytest
from src.domain.services.trace_causal_source import projection_source_from_envelope
from src.domain.services.trace_projection import (
    TRACE_SINK_LANGSMITH,
    TraceRouteBindingV1,
    find_egress_leaks,
    is_valid_usage_metadata,
    project_trace_event,
)

from test.support.trace_sink_kit import USAGE, record_run, tracer_for


def _has_cost_amount(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(_has_cost_amount(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_cost_amount(item) for item in value)
    return value in (USAGE["estimated_cost_krw"], str(USAGE["estimated_cost_krw"]))


def _binding() -> TraceRouteBindingV1:
    return TraceRouteBindingV1(
        operation_ref="operation:op-1",
        sink=TRACE_SINK_LANGSMITH,
        endpoint_ref="endpoint:e",
        workspace_ref="workspace:w",
        project_ref="project:p",
        credential_ref="credential:c",
        projection_policy_ref="lsproj-prod-refs-v1",
        created_at="2026-10-10T00:00:00Z",
        retention_policy_ref="ls-retention-default-v1",
    )


def _source(**extra: Any) -> dict[str, Any]:
    return {
        "source_event_ref": "event:e-1",
        "execution_binding_ref": "execution:x-1",
        "name": "model.turn",
        "run_type": "llm",
        "started_at": "2026-10-10T00:00:00Z",
        **extra,
    }


def test_counts_become_input_output_and_total() -> None:
    result = project_trace_event(_source(usage_counts={"input": 7, "output": 3}), _binding())
    assert result.projection is not None
    assert result.projection.usage_counts == {"input": 7, "output": 3, "total": 10}
    assert find_egress_leaks(dataclasses.asdict(result.projection)) == (), (
        "투영 안에서는 token 이라는 이름이 없어 일반 민감 키 검사를 그대로 통과한다"
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"input": -1},
        {"input": "7"},
        {"input": True},
        {"input": 1.5},
        {"input": 1, "cost": 3},
        {"input_tokens": 3},
        {},
        [1, 2],
        {"input": 2_000_000_000},
    ],
)
def test_malformed_counts_block_the_whole_event(bad: Any) -> None:
    result = project_trace_event(_source(usage_counts=bad), _binding())
    assert result.projection is None and result.blocked_reasons == ("usage_counts_invalid",)


def test_a_source_without_usage_has_no_counts() -> None:
    result = project_trace_event(_source(), _binding())
    assert result.projection is not None and result.projection.usage_counts == {}


def test_usage_metadata_shape_is_exact() -> None:
    assert is_valid_usage_metadata({"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})
    assert is_valid_usage_metadata({"input_tokens": 0})
    for bad in ({}, {"x": 1}, {"input_tokens": -1}, {"input_tokens": "1"}, [], None, "1"):
        assert not is_valid_usage_metadata(bad)


def test_the_envelope_adapter_carries_tokens_and_never_the_amount() -> None:
    tracer, store = tracer_for(_Collect())
    record_run(tracer)
    turn = next(e for e in store.envelopes if e.event_name == "model.turn")
    turn = dataclasses.replace(
        turn,
        started_at="2026-10-14T07:44:41.772746+00:00",
        ended_at="2026-10-14T07:44:41.777746+00:00",
    )

    source = projection_source_from_envelope(turn, usage=USAGE, termination_reason="completed")

    assert source["usage_counts"] == {"input": 120, "output": 30}
    assert source["metadata"]["termination_reason"] == "completed"
    assert not _has_cost_amount(source) and "cost_krw" not in repr(source)
    assert "usage_counts" not in projection_source_from_envelope(turn)
    assert (
        "termination_reason"
        not in projection_source_from_envelope(turn, termination_reason="Has Spaces!")["metadata"]
    )


@pytest.mark.parametrize("amount", [77, "77"])
def test_the_amount_guard_accepts_clock_and_refs_but_rejects_nested_money(amount: Any) -> None:
    source = {
        "started_at": "2026-10-14T07:44:41.777746+00:00",
        "usage_refs": ["model-budget:req-77"],
    }
    assert not _has_cost_amount(source)
    assert _has_cost_amount({**source, "metadata": {"hidden": [amount]}})


class _Collect:
    def export(self, *_a: object, **_k: object) -> bool:
        return False
