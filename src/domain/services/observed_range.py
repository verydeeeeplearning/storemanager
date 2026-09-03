"""*"평소"* 를 계산한다 — 관측 표본 → `OBSERVED` 근거 (PLAN_61 Phase 6.3).

🔴 **이 계산의 실패 모드는 오류가 아니라 서서히 눈이 머는 것이다.** 이상치가 범위를
넓히면 다음 이상치가 정상 범위 안에 들어오고, 그 다음은 더 넓어진다. 몇 주면 이 매장의
*"평소"* 는 **아무것도 이상하지 않은 범위**가 된다 — 그리고 그동안 시스템은 초록이다.
그래서 평균±표준편차가 아니라 **분위수 절단**을 쓴다: 양 끝 10% 를 잘라내면 이상치
하나가 범위를 못 움직이고, 매장이 정말 시간을 옮기면 분포째로 따라간다.

🔒 **표본이 모자라면 `None` 이지 예외가 아니다.** 예외로 만들면 신규 매장의 파생 Job 이
통째로 죽고, 그 증상은 *"기준이 안 자란다"* 라 원인과 닮지 않는다. 아직 모르는 것은
이 제품의 정상 상태다(M0).

외부 무의존(Clean Arch).
"""

from __future__ import annotations

import math

from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.errors import InvalidValue

#: 🔒 계열의 정의는 **근거 스키마의 일부**라 엔티티가 소유한다. 여기서 다시 정의하면
#: 두 벌이 되고, DB CHECK 와 맞춰야 하는 쪽이 어느 것인지 흐려진다. 계산기가 생산자이므로
#: 여기서도 부를 수 있게 재수출만 한다.
__all__ = ["MINIMUM_SAMPLES", "ObservedMetric", "derive_observed"]


#: 🔒 *"평소"* 라 부르기 위한 최소 표본. 일간 항목의 한 달 창에서 열흘은 해야
#: 그 매장이 **실제로 하는 일**이라고 말할 수 있다. 호출자가 정하게 두면 곧
#: 호출자마다 다른 *"평소"* 가 된다.
MINIMUM_SAMPLES = 10

#: 양 끝에서 잘라내는 비율. 🥇 이것이 *"이상치가 범위를 넓히지 못한다"* 의 전부다.
_TRIM = 0.10

#: 범위의 소수 자리수.
_PRECISION = 2


def _quantile(ordered: list[float], fraction: float) -> float:
    """정렬된 표본의 분위수 — 선형 보간(inclusive).

    ⚠️ `statistics.quantiles` 를 쓰지 않는다. 그것은 표본을 n+1 구간으로 나누는 다른
    관례라 같은 이름의 분위수가 **다른 값**이 되고, 그 차이는 작아서 눈에 안 띈다.
    """
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def derive_observed(
    samples: tuple[float, ...],
    *,
    metric: ObservedMetric,
    window_days: int,
    minimum_samples: int = MINIMUM_SAMPLES,
) -> Grounding | None:
    """표본에서 *"평소"* 범위를 만든다. 표본이 모자라면 `None`.

    🔒 `observed_n` 은 **자른 뒤가 아니라 전체 표본 수**다 — 사람이 보는 것은
    *"지난 30일 15번 중"* 이지 *"잘라내고 남은 12번 중"* 이 아니다.
    """
    if window_days <= 0:
        raise InvalidValue(f"관측 창은 양수여야 한다: {window_days}")
    for value in samples:
        if not math.isfinite(value):
            # 🔒 0 으로 접으면 **한 번도 안 한 날이 '정시에 했다'** 가 된다.
            raise InvalidValue(f"관측 표본에 쓸 수 없는 값이 있다: {value!r}")
    if len(samples) < minimum_samples:
        return None

    ordered = sorted(samples)
    return Grounding(
        kind=GroundingKind.OBSERVED,
        # 🔒 자리수를 고정한다. 이유가 둘이다 — ① *"평소"* 를 소수점 아래 열 자리로
        #    말하지 않는다 ② 저장(numeric)에서 **정확히 왕복**해야 재계산이 같은 값을
        #    내고, 같은 값이라야 append-only 표가 매일 자라지 않는다.
        observed_lo=round(_quantile(ordered, _TRIM), _PRECISION),
        observed_hi=round(_quantile(ordered, 1.0 - _TRIM), _PRECISION),
        observed_n=len(samples),
        observed_window_days=window_days,
        observed_metric=metric,
    )
