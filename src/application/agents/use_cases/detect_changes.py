"""변화 감지 유스케이스 — 순수 코드, LLM 0회.

설계서 Phase 8: 목록·ID만 대조해 신규를 감지 큐에 쌓는다. 온라인 에이전트를 직접
부르지 않는다 — 감지와 판정을 분리해야 배치의 실패가 판정 루프를 오염시키지 않는다.

소스가 항목의 내용 지문을 주면, 이미 아는 항목이라도 지문이 달라졌을 때 개정(`revised`) 이벤트를
쌓는다. 예전에는 아는 ID를 무조건 건너뛰어서 마감일이 바뀐 공고가 처음 본 모습으로 남았다
(P71-F030 후보 2).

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
from src.domain.agents.value_objects.detection import (
    ChangeKind,
    DetectedChange,
    QueueHead,
    WatchedItem,
    should_promote,
)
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
        heads = self._queue.latest_heads(source.source_id)

        detected: list[DetectedChange] = []
        for item in source.list_items():
            classified = self._classify(item, heads.get(item.item_id))
            if classified is None:
                continue
            kind, sequence = classified
            change = DetectedChange(
                source_id=source.source_id,
                item_id=item.item_id,
                deadline=item.deadline,
                promote=should_promote(item.deadline, today=today),
                kind=kind,
                fingerprint=item.fingerprint or "",
                sequence=sequence,
            )
            self._queue.enqueue(change)
            detected.append(change)

        # 신규가 없어도 성공은 성공이다 — 시각을 남겨야 멈춤과 없음이 갈린다.
        self._health.record_success(source.source_id, now)
        return detected

    @staticmethod
    def _classify(item: WatchedItem, head: QueueHead | None) -> tuple[ChangeKind, int] | None:
        """이 항목이 큐에 새 이벤트를 쌓아야 하는가. 쌓을 필요가 없으면 `None`.

        - 큐에 없는 항목은 `new`(순번 0).
        - 소스가 지문을 주지 않거나 마지막 지문과 같으면 바뀐 것이 없다.
        - 마지막 이벤트가 지문을 몰랐던 기존 항목이면 바뀌었는지 알 수 없으므로 개정으로 세지 않고
          `baseline` 으로 지문만 기록한다.
        - 그 밖의 지문 변화는 `revised`. 순번이 올라가므로
          이전 내용으로 돌아가는 개정도 새 이벤트다.
        """
        if head is None:
            return "new", 0
        if item.fingerprint is None or item.fingerprint == head.fingerprint:
            return None
        kind: ChangeKind = "baseline" if head.fingerprint == "" else "revised"
        return kind, head.sequence + 1
