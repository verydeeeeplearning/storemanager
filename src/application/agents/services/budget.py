"""예산 경합.

설계서 13장: 알림 지표에 무시율과 일일 알림 수가 있다. 하루에 알림이 너무 많이
나가면 개별 알림의 가치가 떨어지고, 결국 전부 무시된다.

다만 **하드 캡은 위험하다.** 사소한 알림 다섯 건이 먼저 나갔다는 이유로 법정 마감이
묻히면, 예산 규칙이 시스템의 존재 이유를 무너뜨린다. 그래서 아주 높은 영향도는
예산을 넘어설 수 있게 둔다.
"""

from __future__ import annotations

DEFAULT_OVERRIDE_THRESHOLD = 0.9
"""이 이상의 영향도는 일일 예산을 넘어서도 나간다.

`impact_score`가 0.0~1.0으로 고정되어 있으므로(Phase 3) 이 값이 의미를 갖는다.
"""


def within_daily_budget(
    emitted_today: int,
    daily_budget: int,
    impact_score: float,
    override_threshold: float = DEFAULT_OVERRIDE_THRESHOLD,
) -> bool:
    """지금 알림을 하나 더 내보낼 수 있는가."""
    if emitted_today < daily_budget:
        return True
    return impact_score >= override_threshold
