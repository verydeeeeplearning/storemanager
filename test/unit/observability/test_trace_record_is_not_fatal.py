"""관측 실패가 tick 을 죽이지 않는가 (PLAN_51 Phase 1 · SC-7 · X-1).

## 이것은 미래 위험이 아니라 **현존 위반**이다

원안은 SC-7("트랜잭션 무해")을 Phase 5의 위험(R-1)으로 다뤘고, 근거로 `fail_closed=False`
(`composition.py:3565`)를 들었다. 그런데 그 플래그는 **export 다리만** 지배한다:

```
tracer.record()
  → _record_snapshot   _validate_envelope → ValueError (cost_ref·ref 형식·identity 불일치)
                       register_baseline → 내용 불일치 raise
  → publish_next
      → store.append_next   DB CHECK 위반·연결 실패 → raise (fail_closed 무관, **필수 저장소**)
      → _fan_out            ← 여기서부터만 fail_closed 가 지배한다
```

즉 raise 지점이 10곳 이상이고 대부분 `fail_closed` 앞에 있다. 그리고 tick 은 그것을 잡지
않는다 — `tick.py:196-206` 이 lease 를 반납하고 `raise` 하므로 **결정론적 무한 재시도**가 된다.

관측 실패로 모델 호출이 사라지면 안 된다. 반대로 **조용히** 사라져도 안 된다 — 그래서
삼키되 ERROR 로 남기고 카운터를 올린다.
"""

from __future__ import annotations

import logging

import pytest
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

# ⚠️ `readiness` 마커 미부착 — 이유는 `test_span_export_visibility.py` 상단과 동일하다
#    (출시 게이트 등재는 Phase 7 소유).


class _Trajectory:
    def register_baseline(self, **_values: object) -> None:
        return None


class _Publisher:
    def __init__(self, *, boom: BaseException | None = None) -> None:
        self.calls = 0
        self._boom = boom

    def publish_next(self, envelope, *_args, **_kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self._boom is not None:
            raise self._boom
        return TrajectoryAppendResult("event:1", True)


def _tracer(publisher: _Publisher) -> ActiveRuntimeTracer:
    return ActiveRuntimeTracer(
        publisher=publisher,
        trajectory_store=_Trajectory(),
        run_store=object(),
        conn_factory=lambda: None,
    )


def test_record_still_raises_so_tests_and_gates_can_see_failures() -> None:
    """`record` 자체는 계약을 바꾸지 않는다 — 봉쇄는 **호출 지점**의 결정이다."""
    publisher = _Publisher(boom=ValueError("model.turn requires a durable cost_ref"))

    with pytest.raises(ValueError):
        _tracer(publisher).record(make_run_context(run_id="r"), "agent.run", "k")


def test_record_guarded_contains_the_failure(caplog: pytest.LogCaptureFixture) -> None:
    publisher = _Publisher(boom=ValueError("model.turn requires a durable cost_ref"))
    tracer = _tracer(publisher)

    with caplog.at_level(logging.ERROR):
        result = tracer.record_guarded(make_run_context(run_id="run-guard"), "agent.run", "k:1")

    assert result is None, "봉쇄된 발화는 결과를 약속하지 않는다"
    assert publisher.calls == 1
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "agent.run" in messages, "무슨 span 이 유실됐는지 남지 않으면 조용한 실패다"
    assert "run-guard" in messages, "run_id 없이는 어느 run 이 관측을 잃었는지 모른다"
    assert "ValueError" in messages
    assert "cost_ref" not in messages, "예외 본문을 로그에 흘리지 않는다"


def test_record_guarded_counts_losses_for_readiness() -> None:
    publisher = _Publisher(boom=RuntimeError("db down"))
    tracer = _tracer(publisher)
    ctx = make_run_context(run_id="run-count")

    assert tracer.dropped_events == 0
    tracer.record_guarded(ctx, "agent.run", "k:1")
    tracer.record_guarded(ctx, "agent.step", "k:2")

    assert tracer.dropped_events == 2, "유실 건수를 세지 않으면 readiness 가 알 수 없다"


def test_record_guarded_passes_through_on_success() -> None:
    publisher = _Publisher()
    tracer = _tracer(publisher)

    result = tracer.record_guarded(make_run_context(run_id="run-ok"), "agent.run", "k:1")

    assert result is not None and result.created
    assert tracer.dropped_events == 0


#: tick 조립이 부를 수 있는 tracer 메서드 — **둘 다 raise 하지 않는 것이 계약**이다.
#: 여기에 이름을 추가하려면 그 메서드가 절대 raise 하지 않음을 먼저 테스트로 고정해야 한다.
NON_FATAL_TRACER_CALLS = {
    "record_guarded",  # 발화 — 실패를 삼키고 ERROR + dropped_events (Phase 1)
    "check_terminal_coverage",  # 커버리지 판정 — 미달을 경고 + coverage_shortfalls (Phase 6)
}


def test_tick_driver_never_calls_bare_record() -> None:
    """짝 센서 — 조립 지점이 봉쇄되지 않은 발화를 쓰면 실패한다.

    호출자가 기억해야 하는 규약은 지켜지지 않는다. 새 발화 지점이 늘어날 Phase 3~6에서
    이 센서가 유일한 방어다. 위치·문법이 아니라 **AST 의 속성 이름**으로 본다.

    🔑 이 센서는 Phase 6에서 실제로 빨개졌다 — `check_terminal_coverage` 를 추가하자마자
    잡았고, 그래서 *"이 메서드가 raise 하지 않는가"* 를 먼저 확인하고 허용 목록에 넣었다.
    센서가 추가를 **정당화하게 만드는** 것이 설계 의도다.
    """
    import ast
    from pathlib import Path

    source = (Path(__file__).resolve().parents[3] / "src/infrastructure/composition.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)

    builder = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_agent_tick_driver"
    )
    calls = [
        node.func.attr
        for node in ast.walk(builder)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracer"
    ]

    assert calls, "센서가 대상을 못 찾았다 — 배선이 바뀌었으면 센서를 먼저 고쳐라"
    unguarded = set(calls) - NON_FATAL_TRACER_CALLS
    assert unguarded == set(), (
        f"raise 할 수 있는 tracer 호출이 tick 에 들어왔다: {sorted(unguarded)}"
    )
    assert "record_guarded" in set(calls), "발화가 사라졌다 — run 이 관측 밖으로 나간다"


def test_every_tracer_double_implements_what_production_calls() -> None:
    """🔒 대역 누락을 **whack-a-mole 대신 센서로** 막는다.

    조립 지점의 tracer 메서드가 늘면 **다른 디렉터리**의 대역이 깨진다. 이 세션에서 4번
    반복했다(`record_guarded` 2곳 → `check_terminal_coverage` 2곳 → `record_many_guarded` 1곳).
    기능별 좁은 실행도, mypy 도 못 잡는다 — 대역은 Protocol 을 구현하지 않고 덕 타이핑으로
    꽂히기 때문이다(`[[narrow-test-runs-hide-broken-doubles]]`).

    그래서 규칙을 코드로 적는다: **production 이 부르는 발화 API 를 tracer 대역이 전부 갖는다.**
    "tracer 대역" 의 정의는 `record_guarded` 를 정의한 클래스다 — 그것이 이 역할의 표지다.
    """
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    src = (root / "src" / "infrastructure").rglob("*.py")
    production_calls = {
        node.func.attr
        for path in src
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr.endswith("_guarded")
    }
    assert production_calls, "양성 대조 실패: production 에서 봉쇄 발화 호출을 못 찾았다"

    # 🔑 대역 계열이 둘이다. 표지 메서드로 역할을 알아내고 그 역할이 갖춰야 할 것을 요구한다.
    #    `*_guarded` 는 production AST 에서 자동 발견되지만 `append_many` 는 접미사가 없어
    #    자동으로 잡히지 않는다 — 그래서 store 계열만 명시한다. 이 한 줄이 대역 **6개**를
    #    더 찾아냈다(전체 스위트가 초록인 상태에서 — 그 경로를 아직 아무 테스트도 안 밟았다).
    roles: dict[str, set[str]] = {
        "record_guarded": production_calls,  # tracer 대역 — 봉쇄 발화 전부
        "append_next": {"append_many"},  # trajectory store 대역 — 배치 경로
    }

    gaps: list[str] = []
    for path in (root / "test").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {child.name for child in node.body if isinstance(child, ast.FunctionDef)}
            for marker, required in roles.items():
                if marker not in methods:
                    continue
                for missing in sorted(required - methods):
                    gaps.append(f"{path.relative_to(root).as_posix()}::{node.name} -> {missing}")

    assert gaps == [], (
        "대역이 production 이 부르는 메서드를 갖고 있지 않다 — "
        "조립이 그 대역을 만나면 AttributeError 로 죽는다:\n  " + "\n  ".join(gaps)
    )
