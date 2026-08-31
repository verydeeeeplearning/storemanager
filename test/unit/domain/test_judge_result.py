"""PLAN_61 Phase 5.5·5.6·5.12 — 성숙도가 **무엇을 말해도 되는지**를 정한다.

🔴 이 파일이 지키는 것은 문구가 아니라 **권한**이다. M1 이 단정하면 점주는 그것을 확정
기준으로 믿고, **우리가 지어낸 숫자가 그 매장의 기준으로 굳는다.** 그 다음에 그 기준이
차단을 하면 우리는 근거 없이 남의 영업을 막은 것이 된다.

🥇 그래서 불변식을 **생성자**에 뒀다. 검증 함수로 두면 부르는 것을 잊고, 프롬프트
가이드라인으로 두면 다음 프롬프트 수정에서 조용히 사라진다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.entities.judge_result import JudgeResult, ObservationRecord
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity

_HASH = "a" * 64
_OBSERVED = Grounding(
    kind=GroundingKind.OBSERVED,
    observed_lo=2.0,
    observed_hi=5.0,
    observed_n=30,
    observed_window_days=14,
    observed_metric=ObservedMetric.DEGREES_CELSIUS,
)
_DEFAULT = Grounding(kind=GroundingKind.DEFAULT, default_source="industry:cafe")
_CONFIRMED = Grounding(
    kind=GroundingKind.CONFIRMED,
    confirmed_by="owner-1",
    confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
)
_DOCUMENT = Grounding(
    kind=GroundingKind.DOCUMENT, doc_id="manual-2026", page_idx=7, excerpt_hash=_HASH
)


def _result(**kw: object) -> JudgeResult:
    base: dict[str, object] = {
        "subject_ref": "item:fridge",
        "confidence": 0.9,
        "groundings": (_CONFIRMED,),
        "rationale": "확인된 기준 5도 이하, 관측 9도",
        "status": "FAIL",
    }
    base.update(kw)
    return JudgeResult(**base)  # type: ignore[arg-type]


# ── 5.3 근거 없는 판정은 거부된다 ────────────────────────────────────────────


def test_an_ungrounded_judgment_is_rejected() -> None:
    """🔒 agent 가 근거 없이 `status` 만 내면 **결과로 채택하지 않는다.**"""
    with pytest.raises(InvalidValue, match="근거"):
        _result(groundings=())


def test_a_judgment_without_a_reason_is_rejected() -> None:
    """근거를 대고도 이유를 안 적으면 사람이 못 읽는다."""
    with pytest.raises(InvalidValue):
        _result(rationale="   ")


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_confidence_outside_the_unit_range_is_rejected(confidence: float) -> None:
    """🥇 범위 밖 confidence 는 임계값 비교를 **조용히 무의미하게** 만든다."""
    with pytest.raises(InvalidValue):
        _result(confidence=confidence)


# ── 5.5 성숙도별로 무엇을 내는가 ─────────────────────────────────────────────


def test_m0_records_observation_without_a_verdict() -> None:
    """🔴 근거가 하나도 없으면 판정하지 않고 **관측만 남긴다.** 실패가 아니라 설계다.

    🥇 아무 말도 안 하는 것과 관측을 기록하는 것은 다르다 — 기록해야 M1 이 자란다.
    """
    record = ObservationRecord(
        subject_ref="item:fridge", summary_ref="obs:1", signals=(("reading_c", "9"),)
    )

    assert record.summary_ref == "obs:1"
    # 그리고 같은 상황에서 판정을 만들려 하면 거부된다.
    with pytest.raises(InvalidValue):
        _result(groundings=(), status=None)


def test_m1_produces_a_signal_not_a_verdict() -> None:
    """M1 은 *"평소와 다릅니다"* 까지다. `PASS`/`FAIL` 로 단정하지 않는다."""
    result = _result(groundings=(_OBSERVED,), status=None, signal="평소와 다른데 맞나요?")

    assert result.maturity is Maturity.M1
    assert result.status is None
    assert result.signal


@pytest.mark.parametrize("grounding", [_OBSERVED, _DEFAULT])
def test_m1_may_not_assert_a_verdict(grounding: Grounding) -> None:
    """🔒 **불변식이지 지침이 아니다.** M1 근거로 `status` 를 실으면 생성이 거부된다."""
    with pytest.raises(InvalidValue, match="단정할 수 없다"):
        _result(groundings=(grounding,), status="PASS", signal=None)


def test_m2_produces_a_verdict() -> None:
    """사람이 한 번 확인하면 단정한다 — 그리고 **차단할 수 있다**(Q5)."""
    result = _result(groundings=(_CONFIRMED,), status="FAIL")

    assert result.maturity is Maturity.M2
    assert result.status == "FAIL"
    assert result.may_block


def test_m3_verdict_may_block() -> None:
    result = _result(groundings=(_DOCUMENT,), status="FAIL")

    assert result.maturity is Maturity.M3
    assert result.may_block


def test_m2_without_a_verdict_is_rejected() -> None:
    """🥇 **반대 방향도 막는다.** M2 인데 아무 말도 안 하면 화면이 *"아직 판정 전"* 으로
    그리는데, 판정은 이미 끝났다."""
    with pytest.raises(InvalidValue, match="판정을 내야"):
        _result(groundings=(_CONFIRMED,), status=None)


def test_a_signal_outside_m1_is_rejected() -> None:
    """🔒 두 채널이 겹치면 화면이 무엇을 보여야 할지 모른다."""
    with pytest.raises(InvalidValue, match="signal"):
        _result(groundings=(_CONFIRMED,), status="FAIL", signal="평소와 다릅니다")


def test_m1_without_a_signal_is_rejected() -> None:
    """M1 이 아무 말도 안 하면 **관측만도 못하다** — 관측은 최소한 기록이라도 남긴다."""
    with pytest.raises(InvalidValue, match="신호"):
        _result(groundings=(_OBSERVED,), status=None, signal=None)


# ── 5.6 임시 기준 표시 (Q4) ──────────────────────────────────────────────────


def test_a_default_only_judgment_is_provisional() -> None:
    """업종 기본값이 유일한 근거면 화면이 **'임시 기준'** 이라 말해야 한다(Q4)."""
    result = _result(groundings=(_DEFAULT,), status=None, signal="평소와 다른데 맞나요?")

    assert result.provisional is True


def test_an_observed_judgment_is_not_provisional() -> None:
    """🔴 **M1 이라고 전부 임시는 아니다.**

    `OBSERVED` 는 우리가 지어낸 것이 아니라 **그 매장에서 나온 값**이다. 둘을 같은 문구로
    말하면 점주가 자기 데이터를 우리 추측으로 오해한다.
    """
    result = _result(groundings=(_OBSERVED,), status=None, signal="평소와 다른데 맞나요?")

    assert result.provisional is False


def test_a_confirmed_judgment_is_not_provisional() -> None:
    assert _result(groundings=(_CONFIRMED,), status="FAIL").provisional is False


def test_mixed_groundings_are_not_provisional() -> None:
    """🥇 기본값 **말고도** 근거가 있으면 임시가 아니다 — `all()` 이지 `any()` 가 아니다."""
    result = _result(groundings=(_DEFAULT, _CONFIRMED), status="PASS")

    assert result.maturity is Maturity.M2
    assert result.provisional is False


# ── 성숙도는 파생값이다 ──────────────────────────────────────────────────────


def test_maturity_cannot_be_set_by_hand() -> None:
    """🔒 쓰기 가능한 필드로 두면 언젠가 시드가 M2 를 박고, **확인받지 않은 기준이 차단
    권한을 갖는다.**"""
    import dataclasses

    names = {f.name for f in dataclasses.fields(JudgeResult)}

    assert "maturity" not in names, "성숙도가 저장 필드가 됐다 — 손으로 올릴 수 있게 됐다"
    assert "provisional" not in names
