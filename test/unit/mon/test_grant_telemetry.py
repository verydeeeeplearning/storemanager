"""매칭 정확도 telemetry + 업종별 개선 제안 (PLAN_04 Phase 5 · SPEC §6.3 · PLAN_31 T12-F9).

GREEN: GrantOutcomeEvent 스키마 검증, 업종별 정확도 집계, 저정확도 업종 → 개선 propose
(min_samples 미만/고정확도는 제안 안 함). 직접 쓰기 없이 propose만.
"""

import pytest
from src.application.use_cases.improve_matching import improve_matching, summarize_accuracy
from src.domain.events.grant_outcome import GrantOutcomeEvent


def _ev(biz_type="음식점", matched=True, awarded=False, **kw) -> GrantOutcomeEvent:
    base = dict(
        event="grant.outcome",
        tenant_id="t1",
        biz_type=biz_type,
        grant_id="g1",
        matched=matched,
        awarded=awarded,
    )
    base.update(kw)
    return GrantOutcomeEvent(**base)  # type: ignore[arg-type]


def test_event_schema_validation():
    e = _ev()
    assert e.event == "grant.outcome"
    with pytest.raises(ValueError):
        _ev(event="other")
    with pytest.raises(TypeError):
        _ev(matched="yes")
    with pytest.raises(TypeError):
        _ev(awarded=1)
    with pytest.raises(ValueError):
        _ev(biz_type="")


def test_summarize_accuracy():
    events = [
        _ev(awarded=True),
        _ev(awarded=False),
        _ev(awarded=False),
        _ev(awarded=False),
        _ev(biz_type="카페", awarded=True),
        _ev(biz_type="카페", awarded=True),
        _ev(biz_type="제조업", matched=False, awarded=False),  # 미매칭 → 집계 제외
    ]
    summary = summarize_accuracy(events)
    assert summary["음식점"].matched == 4 and summary["음식점"].awarded == 1
    assert summary["음식점"].accuracy == pytest.approx(0.25)
    assert summary["카페"].accuracy == pytest.approx(1.0)
    assert "제조업" not in summary  # matched=False만 있으면 제외


def test_improve_matching_proposes_for_low_accuracy_only():
    proposed: list[dict] = []
    events = [
        # 음식점 정확도 0.25 (4건 중 1건 수령).
        _ev(awarded=False),
        _ev(awarded=False),
        _ev(awarded=False),
        _ev(awarded=True),
        _ev(biz_type="카페", awarded=True),
        _ev(biz_type="카페", awarded=True),
        _ev(biz_type="카페", awarded=True),  # 카페 1.0 (제안 안 함)
        _ev(biz_type="편의점", awarded=False),  # 표본 1 < min → 제안 안 함
    ]
    out = improve_matching(events=events, propose=lambda pw: (proposed.append(pw), "pw-1")[1])
    assert out == ["pw-1"]  # 저정확도 업종 1건만
    assert proposed[0]["biz_type"] == "음식점"
    assert proposed[0]["kind"] == "matching_rule_improvement"
