"""`/tick` 에이전트 경로의 모델 게이트웨이가 durable 예산 원장을 쓴다 (PLAN_70 Phase 4 · 4.1, 4.6).

## 무엇이 비어 있었나

`build_tick_runtime` 과 `_build_default_agent_driver` 가 인자 없는 `build_model_gateway()` 로
게이트웨이를 만들었다. 인자가 없으면 `StaticModelGateway.budget_ledger` 의 기본값인 메모리
원장이 붙는다. 그 결과 세 가지가 `/tick` 에이전트 경로에서 빠졌다.

1. run 누적 사용량이 프로세스 메모리에만 있어서, worker 인스턴스가 바뀌면 0부터 다시 쌓인다.
2. 테넌트 월 예산(`tenant_policies.monthly_model_budget_krw`)을 집행하지 않는다.
3. 모델 호출 감사(`audit_log`)가 남지 않는다.

## 이 파일이 지키는 것

호출 모양을 읽는 센서(소스 스캔)와 값이 도착하는지 보는 센서(조립 결과)를 짝으로 둔다. 호출부에
원장이 적혀 있어도 빌더가 그 값을 버리면 소스 스캔만으로는 초록이기 때문이다. 누적이 실제로
이어지는지는 `test/integration/test_tick_gateway_budget_pg.py` 가 실 Postgres 로 본다.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[3]
_SRC = _REPO / "src"


def _gateway_calls(source: str) -> list[ast.Call]:
    """소스 안의 `build_model_gateway(...)` 호출을 모두 찾는다 (이름 또는 속성 접근)."""
    calls: list[ast.Call] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name == "build_model_gateway":
            calls.append(node)
    return calls


def _is_bare(call: ast.Call) -> bool:
    """위치 인자도 `conn_factory`, `budget_ledger` 키워드도 없으면 메모리 원장 게이트웨이다."""
    if call.args:
        return False
    return not any(keyword.arg in {"conn_factory", "budget_ledger"} for keyword in call.keywords)


def test_the_scanner_tells_a_bare_call_from_a_durable_one() -> None:
    """양성 대조 - 스캐너가 인자 없는 호출을 잡고, 원장이 붙는 두 모양은 통과시킨다."""
    assert [_is_bare(call) for call in _gateway_calls("build_model_gateway()")] == [True]
    assert [_is_bare(call) for call in _gateway_calls("x.build_model_gateway()")] == [True]
    assert [_is_bare(call) for call in _gateway_calls("build_model_gateway(app_factory)")] == [
        False
    ]
    assert [_is_bare(call) for call in _gateway_calls("build_model_gateway(budget_ledger=l)")] == [
        False
    ]
    assert [_is_bare(call) for call in _gateway_calls("build_model_gateway(text_model='m')")] == [
        True
    ]


def test_the_scanner_sees_the_real_call_sites_in_the_composition_root() -> None:
    """스캔이 공허하지 않다는 증거 - 실제 조립 파일에서 두 가지 정상 모양을 모두 찾는다."""
    calls = _gateway_calls((_SRC / "infrastructure/composition/runtime.py").read_text("utf-8"))
    assert any(call.args for call in calls), "conn_factory 를 위치 인자로 넘기는 호출을 못 찾았다"
    assert any(
        any(keyword.arg == "budget_ledger" for keyword in call.keywords) for call in calls
    ), "budget_ledger 키워드로 넘기는 호출(대화 경로)을 못 찾았다"


@pytest.mark.security
def test_no_bare_build_model_gateway_call_in_src() -> None:
    """🔒 `src` 어디에도 원장 없는 `build_model_gateway()` 호출이 없다.

    그런 호출은 메모리 예산 원장 게이트웨이를 만든다. 대화 경로는 `budget_ledger=` 로,
    run 위의 경로는 `conn_factory` 로 원장을 붙여야 한다.
    """
    bare: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        source = path.read_text("utf-8")
        if "build_model_gateway" not in source:
            continue
        for call in _gateway_calls(source):
            if _is_bare(call):
                bare.append(f"{path.relative_to(_REPO).as_posix()}:{call.lineno}")
    assert bare == [], (
        f"원장 없는 build_model_gateway() 호출이 {len(bare)}곳이다: {bare} - "
        "메모리 원장이라 worker 인스턴스가 바뀌면 누적 사용량이 0부터 다시 쌓이고, "
        "테넌트 월 예산과 모델 호출 감사가 빠진다."
    )


def _ledgers_of(gateway: Any) -> list[object]:
    """조립된 게이트웨이가 쥔 예산 원장 전부. 라우터면 모델별 게이트웨이와 임베딩까지 본다."""
    factory = getattr(gateway, "text_gateway_factory", None)
    if factory is None:
        return [gateway.budget_ledger]
    models = sorted(gateway.allowed_text_models)
    assert models, "라우터에 허용 모델이 없다 - 이 단언은 공허하다"
    return [gateway.embedding_gateway.budget_ledger, *(factory(m).budget_ledger for m in models)]


def _audit_sinks_of(gateway: Any) -> list[object]:
    factory = getattr(gateway, "text_gateway_factory", None)
    if factory is None:
        return [gateway.audit_sink]
    models = sorted(gateway.allowed_text_models)
    return [gateway.embedding_gateway.audit_sink, *(factory(m).audit_sink for m in models)]


def _assert_durable(gateway: Any) -> None:
    from src.infrastructure.model.audit_sink import RepositoryAuditSink
    from src.infrastructure.model.budget_ledger import (
        InMemoryModelBudgetLedger,
        PostgresModelBudgetLedger,
    )

    ledgers = _ledgers_of(gateway)
    assert all(isinstance(ledger, PostgresModelBudgetLedger) for ledger in ledgers), (
        f"예산 원장이 {[type(ledger).__name__ for ledger in ledgers]} 다 - "
        "durable 원장(PostgresModelBudgetLedger)이어야 한다"
    )
    assert not any(isinstance(ledger, InMemoryModelBudgetLedger) for ledger in ledgers)
    sinks = _audit_sinks_of(gateway)
    assert all(isinstance(sink, RepositoryAuditSink) for sink in sinks), (
        f"감사 sink 가 {[type(sink).__name__ for sink in sinks]} 다 - 모델 호출이 audit_log 에 "
        "남지 않는다"
    )


@pytest.fixture
def _dev_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "DATABASE_URL",
        "STOREOS_APP_DSN",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_ALLOWED_MODELS",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")


@pytest.mark.security
def test_tick_runtime_hands_a_durable_gateway_to_the_agent_driver(
    monkeypatch: pytest.MonkeyPatch, _dev_env: None
) -> None:
    """🥇 `build_tick_runtime` 이 에이전트 driver 에 넘기는 게이트웨이를 **조립 결과로** 본다.

    소스에 `build_runtime_model_gateway` 가 적혀 있는지가 아니라, driver 가 받는 객체의 원장이
    무엇인지를 본다. 헬퍼만 시험하면 `build_tick_runtime` 이 그 헬퍼를 부르지 않아도 초록이다.
    """
    import src.infrastructure.composition as comp

    captured: dict[str, Any] = {}

    def _capture(app_factory: Any, **kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(comp.runtime, "_build_default_agent_driver", _capture)
    monkeypatch.setattr(comp.runtime, "build_manager_message_runtime", lambda *_a, **_kw: None)

    comp.build_tick_runtime(
        app_factory=lambda: None,
        admin_factory=lambda: None,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
    )

    assert "gateway" in captured, "driver 조립이 불리지 않았다 - 이 센서는 공허하다"
    _assert_durable(captured["gateway"])


@pytest.mark.security
def test_the_default_agent_driver_fallback_also_builds_a_durable_gateway(
    monkeypatch: pytest.MonkeyPatch, _dev_env: None
) -> None:
    """`_build_default_agent_driver` 가 게이트웨이를 못 받았을 때 직접 만드는 경로도 같다."""
    import src.infrastructure.composition as comp

    captured: dict[str, Any] = {}

    def _capture(**kwargs: Any) -> object:
        captured.update(kwargs)
        return lambda _claimed, _scope: None

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", _capture)

    comp._build_default_agent_driver(lambda: None, tracer=object())

    assert "gateway" in captured, "driver 조립이 불리지 않았다 - 이 센서는 공허하다"
    _assert_durable(captured["gateway"])
