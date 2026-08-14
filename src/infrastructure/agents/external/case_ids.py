"""케이스 식별자 발급.

`thread_id = case_id`(설계서 8.1)이므로 발급된 ID는 대화 스레드 키가 된다.
재사용되면 서로 다른 사안의 승인 대화가 섞이므로, 충돌 가능성이 없는 방식을 쓴다.
"""

from __future__ import annotations

import uuid

from src.domain.agents.value_objects.ids import CaseId, StoreId


class UuidCaseIdFactory:
    """`CaseIdFactory` 구현. `case-<uuid4 hex>`."""

    def next_case_id(self, store_id: StoreId) -> CaseId:
        return CaseId(f"case-{uuid.uuid4().hex}")
