"""LawText → OKF concept 매퍼 — 법령 조문을 RuleReference 근거로 (PLAN_32B · §10.3).

법제처 조문(LawText)을 AgeOKFAdapter.upsert가 받는 concept dict으로 변환한다. 법령은 **근거**다
(인용·설명·"관련 조항" 링크) — 계산에 쓰지 않는다(§10.3). source_type=law_ref·trust_level=official·
review_status=approved(공식 출처). concept_id는 법령ID+조문번호로 **결정론**(재적재 멱등). 도메인
계약(OKFSearchResult Literal)과 정합하는 값만 쓴다.
"""

from __future__ import annotations

from typing import Any

from src.domain.value_objects.driver_data import LawText


def law_text_to_concept(
    law_text: LawText, *, law_name: str, reviewed: bool = True
) -> dict[str, Any]:
    """조문 1건 → OKF concept(전역 law_common 적재용). concept_id는 결정론(멱등).

    cid 디스크리미네이터는 조문키(article_key) 우선 — 가지조문(제50조의2)·편장절 row가 조문번호를
    공유해 발생하던 cid 충돌(데이터 유실)을 막는다. 키 없으면 조문번호 fallback.

    reviewed(9B sec-okf-corpus): 법제처는 공식 출처라 기본 reviewed=True(approved/sanitize). 단
    추출/파싱이 사람 검증되지 않은 corpus는 reviewed=False로 적재해 review_required/quarantine —
    검색측 injection 게이트(RetrieveKnowledgeUseCase)가 에이전트 컨텍스트에서 제외한다(미검토 차단).
    """
    discriminator = law_text.article_key or law_text.article_no
    cid = f"law:{law_text.law_id}:{discriminator}"
    title = f"{law_name} 제{law_text.article_no}조"
    if law_text.title:
        title += f"({law_text.title})"
    return {
        "concept_id": cid,
        "title": title,
        "body": law_text.body,
        "source_type": "law_ref",
        "trust_level": "official",
        "review_status": "approved" if reviewed else "review_required",
        "sensitivity": "public",  # 공개 법령 — PII 0(국외이전 게이트 무관)
        "injection_policy": "sanitize" if reviewed else "quarantine",
        "citation_ref": law_text.source_url,
        "source_url": law_text.source_url,
        "ttl_days": None,
    }
