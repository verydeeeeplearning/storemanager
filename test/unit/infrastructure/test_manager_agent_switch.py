"""`MANAGER_AGENT_ENABLED`는 옛 경로 선택기가 아니라 끄기 스위치다 (P71-C09 묶음 C).

옛 단계 조립을 지웠으므로 이 플래그를 끄면 옛 경로로 돌아가지 않고 매니저 실행 조립을 하지
않는다. 끈 상태에서는 tick이 매니저 run을 만들거나 구동하지 않아야 한다.
"""

from __future__ import annotations

import dataclasses
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, NoReturn

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.composition import manager_agent, parts, runtime
from test.builders import make_run_context
from test.fakes import FakeTenantScope

_WORKER_ENV = {
    "MANAGER_RUN_ADMISSION": "dev",
    "MANAGER_MESSAGE_PROCESSING_ENABLED": "1",
    "MANAGER_INTENTS_ENABLED": "1",
    "MANAGER_MESSAGE_MAINTENANCE_DSN": "postgresql://maintenance",
    "RUNTIME_CANARY_SALT_VERSION": "synthetic-v1",
    "RUNTIME_ARTIFACT_MANIFEST_JSON": "{}",
    "SERVICE_VERSION": "test",
    "MANAGER_RETENTION_POLICY_REF": "policy",
    "MANAGER_RETENTION_SECONDS": "3600",
    "MANAGER_SOURCE_FRESHNESS_SECONDS": "600",
    "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF": "accepted",
    "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS": "3600",
}


@pytest.fixture
def switch_off(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("APP_ENV", "dev")
    for name, value in _WORKER_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MANAGER_AGENT_ENABLED", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://state")
    return monkeypatch


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("the manager was assembled while MANAGER_AGENT_ENABLED is off")


def _build() -> Any:
    return runtime.build_manager_message_runtime(
        lambda: None, artifacts=object(), mcp_runtime=None, gateway=object(), worker_id="w"
    )


@pytest.mark.parametrize("value", [None, "", "0", "false", "off"])
def test_the_runtime_assembles_nothing_while_the_switch_is_off(
    switch_off: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is not None:
        switch_off.setenv("MANAGER_AGENT_ENABLED", value)
    switch_off.setattr(manager_agent, "build_manager_agent_message_runtime", _refuse)
    # 옛 단계 조립이 남아 있다면 호출했을 빌더다. 지워졌다면 속성이 없어도 통과한다.
    for name in (
        "build_manager_message_processing_repository",
        "build_manager_message_input_source",
        "build_manager_work_sources",
    ):
        switch_off.setattr(parts, name, _refuse, raising=False)
    assert _build() is None


def test_the_runtime_is_assembled_by_the_native_owner_when_the_switch_is_on(
    switch_off: pytest.MonkeyPatch,
) -> None:
    switch_off.setenv("MANAGER_AGENT_ENABLED", "true")
    sentinel = object()
    switch_off.setattr(
        manager_agent, "build_manager_agent_message_runtime", lambda *_a, **_k: sentinel
    )
    assert _build() is sentinel


def test_message_intake_is_not_ready_while_the_switch_is_off(
    switch_off: pytest.MonkeyPatch,
) -> None:
    """tick이 아무것도 조립하지 않는데 대화 입구만 열리면 접수한 메시지가 처리되지 않는다."""
    assert parts.manager_message_worker_configured() is False
    switch_off.setenv("MANAGER_AGENT_ENABLED", "true")
    assert parts.manager_message_worker_configured() is True


def test_the_review_api_is_closed_while_the_switch_is_off(
    switch_off: pytest.MonkeyPatch,
) -> None:
    switch_off.setattr(parts, "manager_message_worker_configured", lambda: True)
    for name in (
        "build_manager_message_processing_repository",
        "build_manager_intent_repository",
        "build_manager_intent_acceptance_repository",
    ):
        switch_off.setattr(parts, name, _refuse, raising=False)
    switch_off.setattr(manager_agent, "build_manager_agent_services", _refuse)
    assert runtime.build_default_manager_intents_service(lambda: None, artifacts=object()) is None


def test_the_next_check_promise_follows_the_native_switch(
    switch_off: pytest.MonkeyPatch,
) -> None:
    from src.domain.services.manager_next_check_display import NextCheckConsumerState

    switch_off.setattr(parts, "manager_message_worker_configured", lambda: True)
    switch_off.setattr(parts, "manager_worker_delayed", lambda: False)
    assert parts.manager_next_check_consumer() is NextCheckConsumerState.DISCONNECTED
    switch_off.setenv("MANAGER_AGENT_ENABLED", "true")
    assert parts.manager_next_check_consumer() is NextCheckConsumerState.HEALTHY


def test_the_runtime_carries_only_native_fields() -> None:
    names = {field.name for field in dataclasses.fields(runtime.ManagerMessageRuntime)}
    assert names == {
        "staged_admission",
        "run_pass",
        "wakeup_pass",
        "source_event_pass",
        "record_heartbeat",
        "agent_for",
    }


def _claimed_manager_run(stage: str) -> tuple[Any, Any, Any]:
    ctx = make_run_context(capability="mgr01")
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity,
            authority_context={"manager_stage": stage, "manager_instruction_ref": "manager.v1"},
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


@pytest.mark.parametrize("stage", ["interpret", "plan", "recheck", "reassess", "round", "other"])
def test_the_tick_driver_refuses_every_manager_stage_except_the_native_agent(stage: str) -> None:
    ctx, claimed, scope = _claimed_manager_run(stage)

    def forbidden(*_a: object, **_k: object) -> NoReturn:
        raise AssertionError("a legacy manager stage reached the donor branch")

    driver = runtime.build_agent_tick_driver(
        resolve_context=lambda *_a, **_k: ctx,
        approvals=None,
        gateway=None,
        instruction_for=forbidden,
        checkpointer_for=forbidden,
        prepared_decision_for=forbidden,
        kernel_tools_for=forbidden,
        manager_agent_for=lambda *_a: "native",
    )
    with pytest.raises(InvalidValue, match="unsupported manager stage"):
        driver(claimed, scope)
