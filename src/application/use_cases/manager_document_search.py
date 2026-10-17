"""매니저의 업로드 문서 검색: 기존 OKF 검색 게이트를 거친 쪽 단위 인용만 돌려준다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import TenantScope
from src.domain.interfaces.ports.uploaded_document import UploadedDocumentHit
from src.domain.value_objects.document_citation import DocumentCitation

MAX_QUERY_CHARS: Final = 500
DEFAULT_MAX_HITS: Final = 5


@dataclass(frozen=True, slots=True)
class CitedPage:
    citation: DocumentCitation
    title: str
    snippet: str
    score: float


@dataclass(frozen=True, slots=True)
class DocumentSearchOutcome:
    status: Literal["found", "absent"]
    citations: tuple[CitedPage, ...]
    blocked_count: int


@dataclass(frozen=True)
class ManagerDocumentSearch:
    """한 번의 매니저 run에 결속한 검색.

    매장과 권한 범위는 `retrieval`을 만든 어댑터가 정한다. 모델 인자에는 질의만 있다.
    """

    retrieval: RetrieveKnowledgeUseCase
    scope: TenantScope
    max_hits: int = DEFAULT_MAX_HITS

    def search(self, query: str) -> DocumentSearchOutcome:
        text = query.strip() if isinstance(query, str) else ""
        if not text or len(text) > MAX_QUERY_CHARS:
            raise InvalidValue(f"document query must be 1 to {MAX_QUERY_CHARS} characters")
        result = self.retrieval.retrieve(text, self.scope)
        blocked = result.blocked_count
        cited: list[CitedPage] = []
        for item in result.results:
            if not isinstance(item, UploadedDocumentHit) or item.citation is None:
                blocked += 1
                continue
            cited.append(CitedPage(item.citation, item.title, item.snippet, item.score))
        cited.sort(key=lambda page: page.score, reverse=True)
        pages = tuple(cited[: self.max_hits])
        return DocumentSearchOutcome("found" if pages else "absent", pages, blocked)
