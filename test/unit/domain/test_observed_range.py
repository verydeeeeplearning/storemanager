"""*"평소"* 를 어떻게 계산하는가 (PLAN_61 Phase 6.3).

🔴 **이 계산의 실패 모드는 오류가 아니라 서서히 눈이 머는 것이다.** 이상치가 범위를
넓히면 다음 이상치가 정상 범위 안에 들어오고, 그 다음은 더 넓어진다. 몇 주면 이 매장의
*"평소"* 는 **아무것도 이상하지 않은 범위**가 된다 — 그리고 그동안 시스템은 초록이다.

## 🔒 무엇을 재는가 — **시각이지 값이 아니다** (2026-08-31 실측)

    operation_item_evidence   값 컬럼 **없다** (내용은 `evidence_ref` 뒤)
    operation_session_items   `submitted_at` **있다** · sessions 에 `due_at` 있다

⇒ 지금 이 제품이 실제로 쌓는 항목별 수치 계열은 **기한 대비 분(minutes)** 하나뿐이다.
그래서 첫 `OBSERVED` 는 *"이 매장은 평소 마감 점검을 기한 10분 전쯤 한다"* 이다.
🔴 냉장고 온도 같은 **값** 계열은 넣을 자리가 아직 없다 — `[[readers-without-a-writer]]`
의 반대 모양이라, 산문으로 약속하지 않고 `test_industry_defaults.py` 가 공백으로 등재한다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.grounding import GroundingKind
from src.domain.errors import InvalidValue
from src.domain.services.observed_range import (
    MINIMUM_SAMPLES,
    ObservedMetric,
    derive_observed,
)

_WINDOW = 30


def _derive(samples: list[float], **kw: object) -> object:
    return derive_observed(
        tuple(samples),
        metric=ObservedMetric.MINUTES_FROM_DUE,
        window_days=_WINDOW,
        **kw,  # type: ignore[arg-type]
    )


def test_enough_samples_produce_an_observed_grounding() -> None:
    """표본이 충분하면 `(lo, hi, n, window)` 근거가 나온다."""
    grounding = _derive([-12.0, -9.0, -11.0, -8.0, -10.0, -13.0, -7.0, -10.0, -9.0, -11.0])

    assert grounding is not None
    assert grounding.kind is GroundingKind.OBSERVED
    assert grounding.observed_n == 10
    assert grounding.observed_window_days == _WINDOW
    assert grounding.observed_lo <= grounding.observed_hi
    assert grounding.maturity.can_block() is False, "M1 은 아무것도 못 막는다 (Q5)"


def test_too_few_samples_do_not() -> None:
    """🔴 3건으로 만든 *"평소"* 는 평소가 아니다 — **`None` 이지 예외가 아니다.**

    예외로 만들면 신규 매장의 파생 Job 이 통째로 죽고, 그 증상은 *"기준이 안 자란다"* 라
    원인과 닮지 않는다. 아직 모르는 것은 정상 상태다(M0).
    """
    assert _derive([-10.0, -9.0, -11.0]) is None


def test_the_floor_is_not_a_magic_number_in_the_caller() -> None:
    """🔒 하한을 호출자가 정하면 곧 **호출자마다 다른 '평소'** 가 된다."""
    assert MINIMUM_SAMPLES >= 10, "일간 항목의 한 달치 절반은 돼야 '평소' 라 부를 수 있다"
    assert _derive([0.0] * (MINIMUM_SAMPLES - 1)) is None
    assert _derive([0.0] * MINIMUM_SAMPLES) is not None


def test_one_outlier_does_not_widen_the_range() -> None:
    """🥇 **이것이 이 파일의 요점이다.**

    한 번의 이상치가 범위를 넓히면 다음 이상치가 정상이 되고, 시스템이 스스로 눈이 먼다.
    이상치가 있든 없든 범위가 거의 같아야 한다.
    """
    normal = [-10.0, -9.0, -11.0, -8.0, -12.0, -10.0, -9.0, -11.0, -10.0, -9.0, -10.0, -11.0]
    with_outlier = [*normal, 600.0]  # 열 시간 늦게 한 날 하루

    clean = _derive(normal)
    dirty = _derive(with_outlier)

    assert clean is not None and dirty is not None
    assert dirty.observed_hi < 60.0, f"이상치 하나가 범위를 {dirty.observed_hi}분까지 넓혔다"
    assert abs(dirty.observed_hi - clean.observed_hi) < 5.0


def test_a_real_shift_does_move_the_range() -> None:
    """🥇 **양성 대조.** 없으면 위 단언이 *"범위가 아무것도 반영 안 한다"* 로도 통과한다.

    이상치 **한 번**은 무시하되 매장이 정말 시간을 옮겼으면 따라가야 한다 — 안 그러면
    이번엔 반대로 눈이 먼다.
    """
    before = _derive([-10.0] * 6 + [-9.0] * 6)
    after = _derive([50.0] * 6 + [51.0] * 6)

    assert before is not None and after is not None
    assert after.observed_lo > before.observed_hi


def test_the_range_says_what_it_measured() -> None:
    """🔴 `lo=-15, hi=20` 만으로는 **분인지 도인지 모른다.**

    소비자가 단위를 추측하면, 두 번째 계열이 생기는 날 그 추측이 조용히 틀린다.
    """
    grounding = _derive([-10.0] * MINIMUM_SAMPLES)

    assert grounding is not None
    assert grounding.observed_metric == ObservedMetric.MINUTES_FROM_DUE


def test_an_unusable_sample_is_refused_not_coerced() -> None:
    """🔒 `None`·`NaN` 을 0 으로 접으면 **한가한 날이 '정시에 했다'** 가 된다."""
    with pytest.raises(InvalidValue):
        _derive([float("nan")] * MINIMUM_SAMPLES)


def test_a_window_must_be_positive() -> None:
    """관측 창이 0이면 *"언제부터의 평소"* 가 없다 — 도메인 생성자도 이것을 거부한다."""
    with pytest.raises(InvalidValue):
        derive_observed(
            tuple([-10.0] * MINIMUM_SAMPLES),
            metric=ObservedMetric.MINUTES_FROM_DUE,
            window_days=0,
        )
