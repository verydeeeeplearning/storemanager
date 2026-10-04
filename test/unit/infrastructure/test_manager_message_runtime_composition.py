"""PLAN68 M1: the tick only gets a manager message runtime when dev admission is open."""

from typing import NoReturn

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


def build_intents():
    return runtime.build_default_manager_intents_service(lambda: None, artifacts=object())


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("manager storage was assembled while the review API is closed")


@pytest.fixture
def worker_ready(dev_env):
    dev_env.setattr(parts, "manager_message_worker_configured", lambda: True)
    return dev_env


def test_review_api_is_closed_while_the_tick_cannot_publish_drafts(dev_env):
    dev_env.setattr(parts, "manager_message_worker_configured", lambda: False)
    dev_env.setattr(parts, "build_manager_message_processing_repository", _refuse)
    assert build_intents() is None


def test_review_api_is_closed_without_message_processing_storage(worker_ready):
    worker_ready.setattr(parts, "build_manager_message_processing_repository", lambda: None)
    worker_ready.setattr(parts, "build_manager_decision_repository", _refuse)
    assert build_intents() is None


def test_review_api_is_closed_without_decision_storage(worker_ready):
    dev_env = worker_ready
    for name in (
        "build_manager_message_processing_repository",
        "build_manager_work_sources",
        "build_runtime_tool_registry",
    ):
        dev_env.setattr(parts, name, lambda *args, **kwargs: object())
    dev_env.setattr(parts, "build_manager_decision_repository", lambda **kwargs: None)
    assert build_intents() is None


def test_review_api_shares_one_decision_owner_with_drafts_and_acceptance(worker_ready):
    dev_env = worker_ready
    owners = {name: object() for name in ("processing", "sources", "registry", "decisions")}
    seen = {}
    dev_env.setattr(
        parts, "build_manager_message_processing_repository", lambda: owners["processing"]
    )
    dev_env.setattr(parts, "build_manager_work_sources", lambda **kwargs: owners["sources"])
    dev_env.setattr(parts, "build_runtime_tool_registry", lambda *a, **k: owners["registry"])
    dev_env.setattr(parts, "build_manager_decision_repository", lambda **k: owners["decisions"])

    def intents(**kwargs):
        seen["intents"] = kwargs
        return "drafts"

    def acceptance(**kwargs):
        seen["acceptance"] = kwargs
        return "acceptance"

    dev_env.setattr(parts, "build_manager_intent_repository", intents)
    dev_env.setattr(parts, "build_manager_intent_acceptance_repository", acceptance)
    dev_env.setattr(parts, "build_manager_intents_service", lambda **kwargs: kwargs)
    assert build_intents() == {"drafts": "drafts", "acceptance": "acceptance"}
    assert seen["intents"] == {
        "processing": owners["processing"],
        "decisions": owners["decisions"],
    }
    assert seen["acceptance"]["intents"] == "drafts"
    assert seen["acceptance"]["manager_sources"] is owners["sources"]
