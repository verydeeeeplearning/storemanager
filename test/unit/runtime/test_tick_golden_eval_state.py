"""PLAN_70 Phase 3 D-20 - `/tick` 이 골든 평가를 돌릴 수 있는지 정직하게 말한다.

운영 worker 는 `golden_eval_runtime_factory` 를 넘기지 않는다. 종전에는 그 모양에서도
`golden_eval_configured` 가 참이었고 매 tenant 마다 `golden:<tid>` 오류가 쌓여 `/tick` 이 1분마다
500 이었다. 이제 '구성됐는가' 와 '건너뛴 사유' 는 두 입력(아티팩트 해석기, 실행기 팩토리)에서만
나온다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from src.infrastructure.composition.runtime import exception_origin, golden_eval_state


def _factory(_tenant_id: str) -> object:
    return object()


@pytest.mark.parametrize(
    ("artifacts", "factory", "expected"),
    [
        (object(), _factory, (True, None)),
        (object(), None, (False, "golden_runtime_factory_missing")),
        (None, _factory, (False, "artifact_resolver_missing")),
        (None, None, (False, "artifact_resolver_missing")),
    ],
    ids=["configured", "no_factory", "no_artifacts", "nothing"],
)
def test_golden_eval_is_configured_only_with_artifacts_and_a_runtime_factory(
    artifacts: object | None, factory: object | None, expected: tuple[bool, str | None]
) -> None:
    assert golden_eval_state(artifacts=artifacts, runtime_factory=factory) == expected  # type: ignore[arg-type]


def test_an_injected_driver_does_not_make_golden_evaluation_configured() -> None:
    """종전 식은 `driver is None or factory is not None` 이라 driver 유무가 결과를 바꿨다.

    이제 입력에 driver 가 없다 - 실행기 팩토리가 없으면 어떤 driver 여도 구성되지 않은 것이다.
    """
    import inspect

    assert set(inspect.signature(golden_eval_state).parameters) == {"artifacts", "runtime_factory"}


def test_production_startup_no_longer_requires_the_golden_runtime() -> None:
    """운영 기동 거부 조건을 걷었다 - 센서가 아니라 보고(`golden_eval_skipped_reason`)로 말한다."""
    source = (
        Path(__file__).resolve().parents[3] / "src/infrastructure/composition/runtime.py"
    ).read_text(encoding="utf-8")

    assert "production /tick requires the golden evaluation runtime" not in source


def _raise_here() -> None:
    raise RuntimeError("secret-token-0123456789")


def test_exception_origin_names_the_raising_frame_and_never_the_message() -> None:
    """BUG-QA-002 - 로그가 예외 타입만 남기면 같은 `RuntimeError` 의 출처를 알 수 없다.

    메시지는 비밀을 담을 수 있어 싣지 않는다. 타입과 던진 자리(파일, 줄, 함수)만 싣는다.
    """
    try:
        _raise_here()
    except RuntimeError as exc:
        origin = exception_origin(exc)

    assert origin.startswith("RuntimeError at test_tick_golden_eval_state.py:")
    assert origin.endswith(" in _raise_here")
    assert "secret-token" not in origin


def test_exception_origin_survives_an_exception_without_a_traceback() -> None:
    assert exception_origin(ValueError("never raised")) == "ValueError"
