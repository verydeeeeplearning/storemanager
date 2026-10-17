"""매장 조회 어댑터 (PLAN_55 Phase 5.B · PLAN70 Phase 8 8.7 2단계).

질문 패널의 분류기와 문장 다시 쓰기 어댑터는 지웠다. 남은 것은 읽기 전용 리더이고, 매니저 도구
`manager_store_query`가 소비한다(`manager_store_query.py`).
"""

from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader

__all__ = ["PostgresStoreQueryReader"]
