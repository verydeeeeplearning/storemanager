"""업로드 문서 인용: 문서 id, 버전(manifest digest), 쪽을 하나의 고정된 형식으로 가리킨다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from src.domain.errors import InvalidValue

_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_MAX_PAGES = 10000


@dataclass(frozen=True, slots=True)
class DocumentCitation:
    """처리 완료된 업로드 문서의 한 쪽을 가리키는 불변 인용.

    `manifest_digest`가 문서 버전이고 `excerpt_hash`가 그 쪽 본문의 digest다.
    기준 항목의 출처 연결(`standard_document_sources`)과 같은 값을 쓰므로 둘을 대조할 수 있다.
    """

    track_id: str
    doc_id: str
    manifest_digest: str
    page_index: int
    excerpt_hash: str

    def __post_init__(self) -> None:
        try:
            UUID(self.track_id)
        except (TypeError, ValueError):
            raise InvalidValue("citation track_id must be a UUID") from None
        if not self.doc_id.strip() or "#" in self.doc_id or "@" in self.doc_id:
            raise InvalidValue("citation doc_id must be a plain document identifier")
        if not _DIGEST.fullmatch(self.manifest_digest) or not _DIGEST.fullmatch(self.excerpt_hash):
            raise InvalidValue("citation digests must be lowercase sha256 hex")
        if type(self.page_index) is not int or not 0 <= self.page_index < _MAX_PAGES:
            raise InvalidValue("citation page_index is outside the supported range")

    @property
    def ref(self) -> str:
        return f"doc:{self.doc_id}@{self.manifest_digest[:12]}#p{self.page_index}"

    @property
    def page_number(self) -> int:
        """사람이 읽는 쪽 번호(1부터)."""
        return self.page_index + 1
