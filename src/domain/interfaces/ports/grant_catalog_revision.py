"""전역 공고 카탈로그의 개정 쓰기 포트 (P71-F030 후보 2).

`StateRepository` 는 query 와 insert 만 가진다. 이미 적재한 공고의 내용이 바뀐 채 다시 수집되면
행을 제자리에서 바꾸고 옛 내용을 이력으로 남겨야 하는데, 이 쓰기는 두 일(이력 보존과 갱신)이 한
트랜잭션에서 함께 성공하거나 함께 실패해야 한다. 그래서 공용 포트를 넓히지 않고 개정만 하는 좁은
포트를 둔다. 전역 행 쓰기이므로 구현은 플랫폼 service-role 경로여야 한다.
"""

from __future__ import annotations

from typing import Any, Protocol


class GrantCatalogRevisionPort(Protocol):
    def apply_revision(
        self,
        *,
        catalog_id: str,
        expected_revision: int,
        changes: dict[str, Any],
        changed_fields: tuple[str, ...],
        revised_at: str,
    ) -> dict[str, Any] | None:
        """행 `catalog_id` 의 개정 번호가 `expected_revision` 일 때만 개정한다.

        성공하면 (1) 개정 직전 행 전체를 이력에 남기고 (2) `changes` 를 행에 적용하고
        (3) 개정 번호를 하나 올린 뒤 갱신된 행을 돌려준다. 그 사이 다른 실행이 먼저 개정해
        번호가 달라졌으면 아무것도 바꾸지 않고 `None` 을 돌려준다(경쟁 갱신).
        """
        ...
