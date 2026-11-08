"""지식 플레인 인입 계약 값객체 — DocumentRef·IngestStatus (PLAN_32 §2.1).

OKF 문서 인입(RAG-Anything)의 도메인 경계. **외부 의존 0**(stdlib만) — RAG-Anything/LightRAG/MinerU
어댑터는 infrastructure에만(Clean Arch). 검색측 OKFSearchResult는 ports 패키지.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class IngestStatus(StrEnum):
    """문서 인입 lifecycle — LightRAG DocStatus 7값 + 파기 lifecycle 2값 (PLAN_32 §2.1·#7).

    delete(GDPR/파기)는 행을 즉시 지우지 않고 PURGE_PENDING으로 전이한다 — 워커가
    KP측 인덱스(adelete_by_doc_id)를 파기(PURGING)한 뒤 행을 제거한다(full lifecycle).
    """

    PENDING = "pending"
    PARSING = "parsing"
    ANALYZING = "analyzing"
    PROCESSING = "processing"
    PREPROCESSED = "preprocessed"
    PROCESSED = "processed"
    FAILED = "failed"
    PURGE_PENDING = "purge_pending"
    PURGING = "purging"


@dataclass(frozen=True)
class DocumentRef:
    """인입 대상 문서 참조 — 신원·테넌트격리·중복키·HITL-context (PLAN_32 §2.1 · D12).

    content_hash는 원본 바이트의 해시이며 중복 키는 호출자가 현재 범위에 맞게 정한다.
    scope='global'은 법령 등 전역 지식. uploader_context는
    업로더(store_mgr+)가 제공하는 신뢰 grounding(목적·도메인·용어집·엔티티힌트) — doc 본문은 여전히
    untrusted(D10 격리 유지). store_id는 다매장 테넌트의 매장 스코프(store_mgr는 자기 매장만).
    """

    tenant_id: str
    scope: Literal["tenant", "global"]
    doc_id: str
    storage_key: str
    content_type: str
    content_hash: str
    source_type: str
    trust_level: str
    review_status: str
    sensitivity: str
    uploader_actor_id: str = ""
    uploader_role: str = ""
    store_id: str | None = None
    uploader_context: str = ""
    # 원본 바이트 크기 — 테넌트 용량 상한의 근거(결정 c, 2026-08-18). 0 = 모름.
    size_bytes: int = 0
