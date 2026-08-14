"""알림 채널 어댑터.

초기 채널은 콘솔과 파일이다. 실채널(카카오·문자 등)은 후속. 어느 채널이든 계약은
같다 — 매장·케이스·claim이 채널에 도달한다. 알림은 케이스에 귀속되므로(설계서 3-3)
`case_id`를 함께 싣는다: 사장님이 답하면 그 케이스 스레드로 이어진다.

채널이 I/O 오류로 못 보내면 `NotifierError`로 옮긴다 — 조용히 삼키지 않는다.
발송 유스케이스가 그 신호를 받아 배송 실패를 원장에 남긴다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TextIO

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import NotifierError
from src.domain.agents.value_objects.ids import CaseId, StoreId


class NullNotifier:
    """아무 데도 보내지 않는다. 발송 자체가 관심사가 아닌 테스트의 자리표시자."""

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        return None


class ConsoleNotifier:
    """표준출력(또는 주입된 스트림)으로 알림을 낸다."""

    def __init__(self, *, stream: TextIO | None = None) -> None:
        self._stream = stream

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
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


class FileNotifier:
    """파일에 JSON 한 줄씩(JSONL) 알림을 append한다."""

    def __init__(self, *, path: Path) -> None:
        self._path = path

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        record = {
            "store_id": store_id.value,
            "case_id": case_id.value,
            "judgment_type": candidate.judgment_type.value,
            "claim": candidate.claim,
            "impact_score": candidate.impact_score,
        }
        line = json.dumps(record, ensure_ascii=False)
        try:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as exc:
            msg = f"파일 채널({self._path})에 쓰지 못했습니다: {exc}"
            raise NotifierError(msg) from exc
