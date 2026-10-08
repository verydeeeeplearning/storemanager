"""운영에서 모델 게이트웨이를 조립하지 못하면 `/tick` worker 가 기동하지 않는다 (PLAN_70 4.16).

## 무엇이 비어 있었나

`build_tick_runtime` 은 게이트웨이 조립 예외를 운영에서도 경고 로그로 삼켰다. 그 뒤 에이전트
driver 가 만들어지지 않아 `/tick` 은 `driver_kind="unconfigured"` 로 기동했고, run 은 claim 되지만
모두 실패했다. 환경 변수 하나(`DEEPSEEK_MODEL` 이 `DEEPSEEK_ALLOWED_MODELS` 에 없는 경우 등)가
에이전트 전체를 조용히 끄는 모양이다.

## 규칙 (사용자 결정 2026-10-08)

MON-03 dossier worker(`build_dossier_worker_runtime`)와 같다. 운영(`APP_ENV=prod`)이면 예외를
올려 worker 가 기동하지 않게 하고, 개발과 시험 환경은 경고 후 기존 동작을 유지한다.

주입 지점은 `build_model_gateway` 다. 4.6 전후로 `/tick` 이 게이트웨이를 만드는 경로가 모두
이 함수를 지나므로, 구현을 바꿔도 이 시험의 주입은 그대로 유효하다.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

_INJECTED = "injected gateway failure"


@pytest.fixture
def _env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ("DEEPSEEK_API_KEY", "DEEPSEEK_ALLOWED_MODELS", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    # 체크포인트 보존 스위퍼는 DSN 이 있어야 만들어지고, 운영 모양은 그것을 요구한다.
    # 접속은 하지 않는다(스위퍼는 지연 접속이다).
    monkeypatch.setenv("DATABASE_URL", "postgresql://app:app@127.0.0.1:1/never_connected")
    return monkeypatch


def _stub_everything_except_the_gateway(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """게이트웨이 앞뒤의 조립을 대역으로 바꿔, 이 시험이 게이트웨이 한 가지만 재게 한다."""
    import src.infrastructure.composition as comp

    seen: dict[str, Any] = {}

    def _driver(app_factory: Any, **kwargs: Any) -> None:
        seen["driver_called"] = True
        seen.update(kwargs)

    monkeypatch.setattr(comp.runtime, "_build_default_agent_driver", _driver)
    monkeypatch.setattr(comp.runtime, "build_manager_message_runtime", lambda *_a, **_kw: None)
    monkeypatch.setattr(comp.runtime, "build_secure_mcp_runtime_from_env", lambda: None)
    monkeypatch.setattr(comp.parts, "build_remote_sandbox_from_env", lambda: None)
    # 운영 모양은 원격 샌드박스 없이는 dispatcher 를 만들지 않는다. 주입된 것을 그대로 쓴다.
    monkeypatch.setattr(
        comp.runtime, "build_authorized_tick_dispatcher", lambda _f, *, fallback, **_kw: fallback
    )
    return seen


def _build() -> Any:
    import src.infrastructure.composition as comp

    return comp.build_tick_runtime(
        app_factory=lambda: None,
        admin_factory=lambda: None,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        # 운영 모양은 이 둘을 스스로 만들며 매니페스트와 서명 키를 요구한다. 이 시험이 재는 것은
        # 게이트웨이 하나이므로 대역을 주입한다.
        aggregate_saga_worker=object(),
        canary_reconciler=object(),
    )


def _fail_the_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.infrastructure.composition as comp

    def _boom(*_args: Any, **_kwargs: Any) -> object:
        raise RuntimeError(_INJECTED)

    monkeypatch.setattr(comp.runtime, "build_model_gateway", _boom)


@pytest.mark.security
def test_production_refuses_to_start_when_the_model_gateway_cannot_be_built(
    _env: pytest.MonkeyPatch,
) -> None:
    """🔒 운영에서 게이트웨이 조립이 실패하면 예외가 올라와 worker 가 기동하지 않는다."""
    _env.setenv("APP_ENV", "prod")
    seen = _stub_everything_except_the_gateway(_env)
    _fail_the_gateway(_env)

    with pytest.raises(RuntimeError, match=_INJECTED):
        _build()

    assert "driver_called" not in seen, "게이트웨이 없이 에이전트 driver 조립까지 갔다"


def test_production_starts_when_the_model_gateway_builds(_env: pytest.MonkeyPatch) -> None:
    """대조 - 운영이라는 이유만으로 거부하지 않는다. 조립이 성공하면 기동한다."""
    import src.infrastructure.composition as comp

    _env.setenv("APP_ENV", "prod")
    seen = _stub_everything_except_the_gateway(_env)
    _env.setattr(comp.runtime, "build_model_gateway", lambda *_a, **_kw: object())

    assert _build() is not None
    assert seen["driver_called"] is True


def test_development_keeps_starting_without_a_model_gateway(
    _env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """대조 - 개발과 시험 환경은 지금처럼 경고만 남기고 기동한다."""
    _env.setenv("APP_ENV", "dev")
    seen = _stub_everything_except_the_gateway(_env)
    _fail_the_gateway(_env)

    with caplog.at_level(logging.WARNING):
        runner = _build()

    assert runner is not None, "개발 환경이 게이트웨이 실패로 기동하지 못한다"
    assert seen["driver_called"] is True
    assert "tick model gateway unavailable" in caplog.text
    assert _INJECTED not in caplog.text, "예외 메시지는 로그에 옮기지 않는다"


@pytest.mark.security
def test_the_agent_driver_fallback_refuses_in_production_and_degrades_in_development(
    _env: pytest.MonkeyPatch,
) -> None:
    """게이트웨이를 못 받아 직접 만드는 경로도 같은 규칙이다 - 운영은 예외, 개발은 `None`."""
    import src.infrastructure.composition as comp

    _env.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    _fail_the_gateway(_env)

    _env.setenv("APP_ENV", "dev")
    assert comp._build_default_agent_driver(lambda: None, tracer=object()) is None

    _env.setenv("APP_ENV", "prod")
    with pytest.raises(RuntimeError, match=_INJECTED):
        comp._build_default_agent_driver(lambda: None, tracer=object())
