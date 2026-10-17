"""PLAN68 M1 / PLAN70 8.4: the tick only gets a manager message runtime when the native manager
is switched on and dev admission is open.

옛 단계 조립(결정 저장소, 해석, 계획 게시)을 지웠으므로, 이 파일은 native 조립이 열리는 조건과
닫혀 있을 때 아무 저장소도 조립하지 않는 동작만 확인한다.
"""

from types import SimpleNamespace
from typing import NoReturn

import pytest
from src.infrastructure.composition import manager_agent, parts, runtime


@pytest.fixture
def dev_env(monkeypatch):
    for name in (
        "MANAGER_RUN_ADMISSION",
        "MANAGER_AGENT_ENABLED",
        "MANAGER_INTENTS_ENABLED",
        "MANAGER_MESSAGE_PROCESSING_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    return monkeypatch


def build():
    return runtime.build_manager_message_runtime(
        lambda: None, artifacts=object(), mcp_runtime=None, gateway=object(), worker_id="w"
    )


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("manager storage was assembled while the manager is closed")


def test_closed_admission_assembles_nothing(dev_env):
    dev_env.setenv("MANAGER_AGENT_ENABLED", "1")
    dev_env.setenv("MANAGER_INTENTS_ENABLED", "1")
    dev_env.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    for name in ("build_manager_work_sources", "build_manager_memory_service"):
        dev_env.setattr(parts, name, _refuse)
    assert build() is None


def test_dev_admission_without_manager_flags_assembles_nothing(dev_env):
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    assert build() is None


def test_an_incomplete_worker_configuration_is_not_reported_as_a_configured_runtime(dev_env):
    """A missing worker setting assembles nothing instead of half a runtime."""
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    dev_env.setenv("MANAGER_AGENT_ENABLED", "1")
    dev_env.setenv("MANAGER_INTENTS_ENABLED", "1")
    dev_env.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    dev_env.setattr(parts.config, "state_db_dsn", lambda: "postgresql://state")
    dev_env.delenv("MANAGER_MESSAGE_MAINTENANCE_DSN", raising=False)
    for name in ("build_manager_work_sources", "build_manager_memory_service"):
        dev_env.setattr(parts, name, _refuse)
    assert parts.manager_message_worker_configured() is False
    assert build() is None


def test_production_with_dev_admission_refuses_to_build(dev_env):
    dev_env.setenv("APP_ENV", "prod")
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    dev_env.setenv("MANAGER_AGENT_ENABLED", "1")
    with pytest.raises(RuntimeError, match="forbidden in production"):
        build()


def build_intents():
    return runtime.build_default_manager_intents_service(lambda: None, artifacts=object())


def test_review_api_is_closed_while_the_tick_cannot_publish_drafts(dev_env):
    dev_env.setenv("MANAGER_AGENT_ENABLED", "1")
    dev_env.setattr(parts, "manager_message_worker_configured", lambda: False)
    dev_env.setattr(manager_agent, "build_manager_agent_services", _refuse)
    assert build_intents() is None


def test_review_api_uses_the_review_owner_of_the_native_services(dev_env):
    dev_env.setenv("MANAGER_AGENT_ENABLED", "1")
    dev_env.setattr(parts, "manager_message_worker_configured", lambda: True)
    dev_env.setattr(
        manager_agent,
        "build_manager_agent_services",
        lambda *_a, **_k: SimpleNamespace(intents="native-intents"),
    )
    assert build_intents() == "native-intents"
