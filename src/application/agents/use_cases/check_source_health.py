"""소스 헬스 점검 유스케이스.

설계서 Phase 8: 소스별 마지막 성공 시각을 SLO와 대조해 위반 소스를 골라낸다. 운영자
알림 발화 자체는 바깥(배치)의 몫이고, 여기서는 "무엇이 멈췄나"만 결정론으로 판정한다.
"""

from __future__ import annotations

from datetime import timedelta

from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.watcher import SourceHealthPort
from src.domain.agents.value_objects.source_health import slo_violated


class CheckSourceHealthUseCase:
    """등록된 소스들의 신선도를 점검해 SLO 위반 소스를 돌려준다."""

    def __init__(self, *, health: SourceHealthPort, clock: ClockPort, slo: timedelta) -> None:
        self._health = health
        self._clock = clock
        self._slo = slo

    def check(self, source_ids: list[str]) -> list[str]:
        """위반 소스 id 목록. 순서는 입력 순서를 따른다(결정론)."""
        now = self._clock.now()
        return [
            source_id
            for source_id in source_ids
            if slo_violated(self._health.last_success(source_id), now=now, slo=self._slo)
        ]
