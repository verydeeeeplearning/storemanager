"""PLAN68 M1: the tick only gets a manager message runtime when dev admission is open."""

import pytest
from src.infrastructure.composition import parts, runtime


@pytest.fixture
def dev_env(monkeypatch):
    for name in (
        "MANAGER_RUN_ADMISSION",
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


def test_closed_admission_assembles_nothing(dev_env):
    def forbidden(*args, **kwargs):
        raise AssertionError("manager storage was assembled while admission is closed")

    dev_env.setattr(parts, "build_manager_message_processing_repository", forbidden)
    dev_env.setenv("MANAGER_INTENTS_ENABLED", "1")
    dev_env.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    assert build() is None


def test_dev_admission_without_manager_flags_assembles_nothing(dev_env):
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    assert build() is None


def test_missing_decision_storage_is_not_reported_as_a_configured_runtime(dev_env):
    """Publication writes the initial Decision in the same transaction; no store, no runtime."""
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    dev_env.setenv("RUNTIME_CANARY_SALT_VERSION", "synthetic-v1")
    dev_env.setenv("MANAGER_INTENTS_ENABLED", "1")
    for name in (
        "build_manager_message_processing_repository",
        "build_manager_message_input_source",
        "build_manager_work_sources",
        "build_runtime_tool_registry",
    ):
        dev_env.setattr(parts, name, lambda *args, **kwargs: object())
    dev_env.setattr(parts, "build_manager_decision_repository", lambda **kwargs: None)
    assert build() is None


def test_production_with_dev_admission_refuses_to_build(dev_env):
    dev_env.setenv("APP_ENV", "prod")
    dev_env.setenv("MANAGER_RUN_ADMISSION", "dev")
    with pytest.raises(RuntimeError, match="forbidden in production"):
        build()
