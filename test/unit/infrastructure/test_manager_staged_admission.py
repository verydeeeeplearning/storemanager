"""PLAN_68 개발·검증 한정 mgr01 실행 허가는 운영에서 열 수 없다."""

import pytest
from src.infrastructure.composition.parts import manager_staged_admission


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("MANAGER_RUN_ADMISSION", raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    return monkeypatch


@pytest.mark.parametrize("value", [None, "", "none"])
def test_admission_is_closed_unless_explicitly_requested(env, value):
    if value is not None:
        env.setenv("MANAGER_RUN_ADMISSION", value)
    assert manager_staged_admission() == frozenset()


def test_dev_flag_admits_only_the_staged_manager_capability(env):
    env.setenv("MANAGER_RUN_ADMISSION", "dev")
    assert manager_staged_admission() == frozenset({"mgr01"})


@pytest.mark.parametrize("app_env", ["prod", "production"])
def test_production_refuses_to_start_with_the_dev_flag(env, app_env):
    env.setenv("APP_ENV", app_env)
    env.setenv("MANAGER_RUN_ADMISSION", "dev")
    with pytest.raises(RuntimeError, match="production"):
        manager_staged_admission()


def test_production_without_the_flag_stays_closed(env):
    env.setenv("APP_ENV", "prod")
    assert manager_staged_admission() == frozenset()


@pytest.mark.parametrize("value", ["mgr01", "true", "DEV "])
def test_unknown_admission_value_is_a_startup_error_not_a_silent_no_op(env, value):
    env.setenv("MANAGER_RUN_ADMISSION", value)
    with pytest.raises(RuntimeError, match="MANAGER_RUN_ADMISSION"):
        manager_staged_admission()
