"""알림 채널 어댑터.

초기 채널은 콘솔이다(파일 채널 `FileNotifier` 는 호출처가 시험뿐이라
2026-10-07 PLAN_70 B3 에서 지웠다). 실채널(카카오·문자 등)은 후속. 어느 채널이든
계약은 같다 — 매장·케이스·claim이 채널에 도달한다. 알림은 케이스에 귀속되므로
(설계서 3-3) `case_id`를 함께 싣는다: 사장님이 답하면 그 케이스 스레드로 이어진다.

채널이 I/O 오류로 못 보내면 `NotifierError`로 옮긴다 — 조용히 삼키지 않는다.
발송 유스케이스가 그 신호를 받아 배송 실패를 원장에 남긴다.
"""

from __future__ import annotations

import sys
from typing import TextIO

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import NotifierError
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.driver_data import DeliveryResult


class ConsoleNotifier:
    """표준출력(또는 주입된 스트림)으로 알림을 낸다."""

    def __init__(self, *, stream: TextIO | None = None) -> None:
        self._stream = stream

    def send(
        self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate
    ) -> DeliveryResult:
        stream = self._stream if self._stream is not None else sys.stdout
        line = (
            f"[알림] store={store_id.value} case={case_id.value} "
            f"| {candidate.judgment_type.value} | {candidate.claim}"
        )
        try:
            print(line, file=stream)
        except OSError as exc:
            msg = f"콘솔 채널에 쓰지 못했습니다: {exc}"
            raise NotifierError(msg) from exc
        return DeliveryResult(
            status="unknown",
            channel="console",
            target_id=store_id.value,
            detail="console_only",
        )
