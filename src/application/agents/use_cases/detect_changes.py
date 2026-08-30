"""변화 감지 유스케이스 — 순수 코드, LLM 0회.

설계서 Phase 8: 목록·ID만 대조해 신규를 감지 큐에 쌓는다. 온라인 에이전트를 직접
부르지 않는다 — 감지와 판정을 분리해야 배치의 실패가 판정 루프를 오염시키지 않는다.

성공할 때마다 소스별 성공 시각을 남긴다. 이것이 "3주 멈춤"과 "공고 없음"을 가른다 —
둘 다 큐가 비어 보이지만, 전자는 성공 시각이 낡았고 후자는 방금 갱신됐다.
"""

from __future__ import annotations

from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.watcher import (
    DetectionQueuePort,
    SourceHealthPort,
    WatchSourcePort,
)
from src.domain.agents.value_objects.detection import DetectedChange, should_promote
from src.domain.services.korea_time import kst_date


class DetectChangesUseCase:
    """소스의 신규 항목을 감지 큐에 쌓고 성공 시각을 남긴다."""

    def __init__(
        self,
        *,
        queue: DetectionQueuePort,
        health: SourceHealthPort,
        clock: ClockPort,
    ) -> None:
        self._queue = queue
        self._health = health
        self._clock = clock

    def detect(self, source: WatchSourcePort) -> list[DetectedChange]:
        now = self._clock.now()
        # 🔒 **한국 달력의 오늘.** `SystemClock` 은 UTC 를 돌려주므로 KST 00:00~09:00 에는
        #    하루 뒤처지고, 그러면 한국 기준 D-3 인 공고가 D-4 로 보여 승격되지 않는다.
        today = kst_date(now)
        known = self._queue.known_item_ids(source.source_id)

        detected: list[DetectedChange] = []
        for item in source.list_items():
            if item.item_id in known:
                continue
            change = DetectedChange(
                source_id=source.source_id,
                item_id=item.item_id,
                deadline=item.deadline,
                promote=should_promote(item.deadline, today=today),
            )
            self._queue.enqueue(change)
            detected.append(change)

        # 신규가 없어도 성공은 성공이다 — 시각을 남겨야 멈춤과 없음이 갈린다.
        self._health.record_success(source.source_id, now)
        return detected
