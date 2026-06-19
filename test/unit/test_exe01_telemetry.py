"""EXE-01 telemetry 이벤트 스키마 (PLAN_03 Phase 5 · PLAN_31 T12-F9).

GREEN: ManualCheckEvaluatedEvent 5필드 NOT NULL, status 3종 Literal, event 이름 고정,
타입 위반 거부. is_repeat_miss=True → detect 훅 호출.
"""
import pytest
from src.application.use_cases.detect_repeat_miss import emit_manual_check_evaluated
from src.domain.events.manual_check_evaluated import ManualCheckEvaluatedEvent


def _ev(**kw) -> ManualCheckEvaluatedEvent:
    base = dict(
        event="manual_check.evaluated", run_id="r1", tenant_id="t1",
        status="FAIL", confidence=0.4, is_repeat_miss=True,
    )
    base.update(kw)
    return ManualCheckEvaluatedEvent(**base)  # type: ignore[arg-type]


def test_event_schema_fields_and_literals():
    e = _ev()
    assert e.event == "manual_check.evaluated"
    assert e.status == "FAIL"
    assert e.run_id == "r1" and e.tenant_id == "t1"

    # status 3종 외 → ValueError.
    with pytest.raises(ValueError):
        _ev(status="MAYBE")
    # event 이름 고정 → ValueError.
    with pytest.raises(ValueError):
        _ev(event="other.event")
    # confidence 타입 오류 → TypeError (bool 포함 제외).
    with pytest.raises(TypeError):
        _ev(confidence="high")
    with pytest.raises(TypeError):
        _ev(confidence=True)
    # is_repeat_miss 타입 → TypeError.
    with pytest.raises(TypeError):
        _ev(is_repeat_miss="yes")
    # 필드 누락 → TypeError.
    with pytest.raises(TypeError):
        ManualCheckEvaluatedEvent(event="manual_check.evaluated", run_id="r1")  # type: ignore[call-arg]


def test_repeat_miss_triggers_detect_hook():
    sink: list = []
    hook: list = []
    emit_manual_check_evaluated(_ev(is_repeat_miss=True), telemetry_sink=sink.append,
                                on_repeat_miss=hook.append)
    assert len(sink) == 1  # telemetry 기록
    assert len(hook) == 1  # is_repeat_miss=True → detect_repeat_miss 호출

    hook2: list = []
    emit_manual_check_evaluated(_ev(is_repeat_miss=False), telemetry_sink=lambda _e: None,
                                on_repeat_miss=hook2.append)
    assert hook2 == []  # is_repeat_miss=False → 호출 안 함
