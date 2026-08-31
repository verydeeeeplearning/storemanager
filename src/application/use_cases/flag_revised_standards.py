"""문서 개정 → 재승인 대기 (PLAN_61 Phase 7.3).

## 🔒 이 파일은 **얇아야 한다**

무엇을 올릴지 고르는 것은 도메인(`revision_impact.flag_affected_items`)이고, 담는 것은
어댑터다. 여기가 하는 일은 *"개정된 문서를 인용한 항목을 가져와 도메인에 물어보고 그
결과를 담는다"* 뿐이다.

🔴 판정 규칙이 이리로 새면 그것을 테스트하려고 DB 가 필요해진다 — 그러면 *"같은 문서의
다른 쪽만 바뀌면 올리지 않는다"* 같은 단언이 통합 테스트에만 살고, 규칙을 바꿀 때
빨라지는 것이 없다.
"""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.interfaces.ports import (
    DocumentGroundingReaderPort,
    StandardRevisionReviewPort,
)
from src.domain.services.revision_impact import flag_affected_items


def flag_revised_standards(
    *,
    tenant_id: str,
    revised: Mapping[tuple[str, int], str],
    groundings: DocumentGroundingReaderPort,
    reviews: StandardRevisionReviewPort,
) -> tuple[str, ...]:
    """`revised` = `(doc_id, page_idx) -> 새 excerpt_hash`. 반환 = **새로 열린** 대기 id.

    🔒 반환이 "영향받은 항목 수" 가 아니라 "새로 열린 것" 이다 — 인입은 재시도되는
    경로라, 재시도마다 같은 수를 보고하면 그 수가 소음이 된다.
    """
    if not revised:
        return ()
    # ⚠️ 개정된 문서로 **좁혀서** 묻는다. 테넌트 전체를 훑으면 개정 한 건에 표 전체를
    #    읽게 되고, 그 비용은 코퍼스가 자랄수록 조용히 커진다.
    doc_ids = sorted({doc_id for doc_id, _ in revised})
    spans = groundings.spans_for_documents(tenant_id=tenant_id, doc_ids=doc_ids)
    affected = flag_affected_items(tenant_id=tenant_id, groundings=spans, revised=revised)
    return reviews.open_reviews(affected)
