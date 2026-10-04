"""RunContextResolver — 저장된 identity/policy로 RunContext 복원. DB 불요 단위."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from src.application.run_context import RunContextResolver
from src.domain.errors import InvalidValue, RunStopRequested
from src.domain.interfaces.ports import (
    PolicySnapshot,
    RuntimeControlKnobs,
    RuntimeIdentity,
    RuntimeState,
)
from src.domain.services.async_handoff import VersionUnavailable

from test.builders import make_identity, make_policy
from test.fakes import FakeTenantScope

_TENANT = "11111111-1111-1111-1111-111111111111"


class _FakeStore:
    def __init__(self, state: RuntimeState) -> None:
        self._state = state

    def load(self, run_id: str, scope: object) -> RuntimeState:
        return replace(self._state, run_id=run_id)


def _state(capability: str, policy: PolicySnapshot | None = None) -> RuntimeState:
    return RuntimeState(
        run_id="r1",
        run_version=0,
        status="CREATED",
        identity=make_identity(tenant_id=_TENANT),
        control=RuntimeControlKnobs(),
        policy=policy,
        capability=capability,
    )


def test_resolve_uses_pinned_policy_budget_and_capability():
    pinned = make_policy(
        tenant_id=_TENANT,
        budget_caps={
            "max_turns": 8,
            "step_budget": 40,
            "max_input_tokens": 200_000,
            "max_output_tokens": 40_000,
            "max_cost_krw": 5_000,
            "max_no_progress_turns": 3,
            "max_repeated_tool_calls": 4,
        },
    )
    resolver = RunContextResolver(run_store=_FakeStore(_state("mon03", pinned)))
    ctx = resolver.resolve("run-1", FakeTenantScope(_TENANT))

    assert ctx.capability == "mon03"
    assert ctx.policy is pinned
    assert ctx.control.token_budget is not None
    assert ctx.control.token_budget.max_input_tokens > 0  # 실 budget(default 0 아님)
    assert ctx.control.max_turns > 0
    assert ctx.control.max_no_progress_turns > 0
    assert ctx.control.max_repeated_tool_calls > 0
    assert ctx.control.timeout_policy is not None
    assert ctx.control.timeout_policy.hitl_approval_timeout_ms == 259_200_000
    assert ctx.identity.tenant_id == _TENANT
    assert ctx.identity.model_name == "claude"  # 생성 시 고정된 모델을 그대로 복원


def test_completed_manager_reference_restores_actual_budget_without_execution_lease():
    policy = make_policy(
        budget_caps={
            "max_turns": 4,
            "step_budget": 24,
            "max_input_tokens": 10000,
            "max_output_tokens": 2000,
            "max_cost_krw": 100,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
        }
    )
    state = replace(
        _state("mgr01", policy), status="completed", termination_reason="completed", run_version=2
    )
    resolver = RunContextResolver(run_store=_FakeStore(state))
    reference = resolver.resolve_reference("run-1", FakeTenantScope(_TENANT))
    assert reference.control.max_turns == 4 and reference.lease_owner is None
    assert reference.run_version == 2
    with pytest.raises(InvalidValue, match="not enabled"):
        resolver.resolve("run-1", FakeTenantScope(_TENANT))


@pytest.mark.parametrize(
    "status,reason", [("running", None), ("completed", "failed"), ("completed", "cancelled")]
)
def test_manager_reference_rejects_unsuccessful_history(status, reason):
    state = replace(_state("mgr01", make_policy()), status=status, termination_reason=reason)
    with pytest.raises(InvalidValue, match="successful completed"):
        RunContextResolver(run_store=_FakeStore(state)).resolve_reference(
            "run", FakeTenantScope(_TENANT)
        )


def test_resolve_fails_closed_on_missing_budget_cap():
    # 부분 정책(일부 cap 누락)은 예산 게이트를 조용히 끄므로 fail-closed(raise)여야 한다.
    partial = make_policy(tenant_id=_TENANT, budget_caps={"max_turns": 8})
    resolver = RunContextResolver(run_store=_FakeStore(_state("mon03", partial)))
    with pytest.raises(InvalidValue):
        resolver.resolve("run-1", FakeTenantScope(_TENANT))


@pytest.mark.parametrize(
    "thresholds",
    (
        {},
        {"hitl_approval_timeout_ms": "0"},
        {"hitl_approval_timeout_ms": "later"},
        {"hitl_approval_timeout_ms": None},
        {"hitl_approval_timeout_ms": object()},
    ),
)
def test_resolve_fails_closed_on_missing_or_invalid_hitl_timeout(
    thresholds: dict[str, object],
):
    pinned = make_policy(
        tenant_id=_TENANT,
        approval_thresholds=thresholds,
        budget_caps={
            "max_turns": 8,
            "step_budget": 40,
            "max_input_tokens": 200_000,
            "max_output_tokens": 40_000,
            "max_cost_krw": 5_000,
            "max_no_progress_turns": 3,
            "max_repeated_tool_calls": 4,
        },
    )
    resolver = RunContextResolver(run_store=_FakeStore(_state("mon03", pinned)))

    with pytest.raises(InvalidValue, match="hitl_approval_timeout_ms"):
        resolver.resolve("run-1", FakeTenantScope(_TENANT))


def test_resolve_rejects_legacy_state_without_policy_snapshot():
    resolver = RunContextResolver(run_store=_FakeStore(_state("mon03")))

    with pytest.raises(VersionUnavailable) as exc:
        resolver.resolve("run-1", FakeTenantScope(_TENANT))

    assert exc.value.failure_class == "version_unavailable"


def test_resolve_blocks_the_next_node_after_a_durable_stop_request():
    state = replace(
        _state("mon03", make_policy(tenant_id=_TENANT)),
        stop_requested_at=datetime(2026, 7, 14, tzinfo=UTC),
        stop_reason="manager.stop_after_step",
        stop_requested_by="owner",
        stop_requested_run_version=0,
    )

    with pytest.raises(RunStopRequested):
        RunContextResolver(run_store=_FakeStore(state)).resolve(
            "run-stop", FakeTenantScope(_TENANT)
        )


def test_resolve_rejects_run_whose_frozen_artifact_left_the_deployment():
    pinned = make_policy(tenant_id=_TENANT)
    checked: list[tuple[str, str]] = []

    def unavailable(capability: str, identity: RuntimeIdentity) -> bool:
        checked.append((capability, identity.graph_version))
        return False

    resolver = RunContextResolver(
        run_store=_FakeStore(_state("mon03", pinned)),
        artifact_available=unavailable,
    )

    with pytest.raises(VersionUnavailable, match="absent from this deployment"):
        resolver.resolve("run-old", FakeTenantScope(_TENANT))

    assert checked == [("mon03", "g1")]


def test_resolve_rejects_same_version_labels_with_a_different_executable_digest():
    pinned = make_policy(tenant_id=_TENANT)
    state = _state("mon03", pinned)
    image_digest = "sha256:" + ("2" * 64)
    assert state.identity.graph_version == "g1"
    assert state.identity.executable_digest != image_digest

    resolver = RunContextResolver(
        run_store=_FakeStore(state),
        artifact_available=lambda _capability, identity: identity.executable_digest == image_digest,
    )

    with pytest.raises(VersionUnavailable, match="absent from this deployment"):
        resolver.resolve("run-same-label-different-bytes", FakeTenantScope(_TENANT))


def test_dev_staged_admission_restores_a_manager_execution_context():
    """PLAN_68 개발 허가가 주입되면 tick 이 mgr01 run 을 복원할 수 있다."""
    caps = dict.fromkeys(
        (
            "max_turns",
            "step_budget",
            "max_input_tokens",
            "max_output_tokens",
            "max_cost_krw",
            "max_no_progress_turns",
            "max_repeated_tool_calls",
        ),
        4,
    )
    state = _state("mgr01", make_policy(budget_caps=caps))
    with pytest.raises(InvalidValue, match="not enabled"):
        RunContextResolver(run_store=_FakeStore(state)).resolve("run", FakeTenantScope(_TENANT))
    admitted = RunContextResolver(
        run_store=_FakeStore(state), staged_admission=frozenset({"mgr01"})
    )
    assert admitted.resolve("run", FakeTenantScope(_TENANT)).capability == "mgr01"
