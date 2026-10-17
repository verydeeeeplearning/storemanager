"""매장 조회 리더의 관측 상태 (PLAN_55 Phase 5.B · PLAN70 Phase 8 8.7 2단계).

질문 패널의 규칙 분류기 시험(`test_assistant_classifier.py`)에 함께 있던 시험이다. 분류기는 지웠지만
리더(`PostgresStoreQueryReader`)는 매니저 도구 `manager_store_query`가 그대로 소비하므로 이 시험은
남긴다.
"""

from __future__ import annotations

from src.domain.entities.assistant import ObservationStatus
from src.infrastructure.assistant.postgres_reader import _status


def test_reader_never_reports_unknown_today() -> None:
    """⚠️ 조회 4종은 전부 `QueryMode.EXHAUSTIVE` 라 빈 결과가 *"없다"* 로 참이다.

    BEST_EFFORT 조회(문서 검색·외부 공고)를 붙이는 날 `_status` 가 갈라져야 한다.
    여기가 조용히 넓어지면 *"없습니다"* 가 거짓말이 된다.
    """
    assert _status(()) is ObservationStatus.ABSENT
    assert _status((1,)) is ObservationStatus.FOUND
