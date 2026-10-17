"""업로드 문서 검색 결과: OKF 검색 결과에 쪽 단위 인용을 더한 형태."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.knowledge import OKFSearchResult
from src.domain.interfaces.ports.state_runtime import TenantScope
from src.domain.services.knowledge_upload_policy import preferred_document_extension
from src.domain.value_objects.document_citation import DocumentCitation


@dataclass(frozen=True, slots=True)
class DocumentReadAccess:
    """Verified product principal and immutable document store scope; never browser input."""

    tenant_id: str
    actor_id: str
    authorized_store_ids: frozenset[str]
    role: str

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str) or not self.actor_id.strip():
            raise InvalidValue("document actor must be a nonblank product principal")
        if self.role not in {"owner", "hq_admin", "store_manager", "staff", "auditor"}:
            raise InvalidValue("document role must come from the verified product identity")
        if not isinstance(self.authorized_store_ids, frozenset):
            raise InvalidValue("document store scope must be immutable")
        try:
            UUID(self.tenant_id)
            for store in self.authorized_store_ids:
                UUID(store)
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("document tenant and stores must be UUIDs") from exc


@dataclass(frozen=True)
class UploadedDocumentHit(OKFSearchResult):
    """`OKFPort.search`가 돌려주는 업로드 문서 한 쪽.

    OKF 검색 결과의 모든 필드를 그대로 가지므로 `RetrieveKnowledgeUseCase`의 injection
    게이트를 같은 경로로 지난다. `citation`이 None이면 일반 OKF 개념이며 문서 인용이 아니다.
    """

    citation: DocumentCitation | None = None


@dataclass(frozen=True, slots=True)
class DocumentFilePin:
    """Bind the original uploaded bytes and their admitted parsed version."""

    track_id: str
    content_sha256: str
    manifest_digest: str

    def __post_init__(self) -> None:
        try:
            UUID(self.track_id)
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("document file track must be a UUID") from exc
        if not all(
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
            for value in (self.content_sha256, self.manifest_digest)
        ):
            raise InvalidValue("document file versions must be sha256")


@dataclass(frozen=True, slots=True)
class DocumentFileMetadata:
    pin: DocumentFilePin
    content_type: str
    extension: str
    size_bytes: int

    def __post_init__(self) -> None:
        if type(self.size_bytes) is not int or not 0 < self.size_bytes <= 20 * 1024 * 1024:
            raise InvalidValue("document file size must be known and within the upload limit")
        if (
            not isinstance(self.pin, DocumentFilePin)
            or not isinstance(self.content_type, str)
            or preferred_document_extension(self.content_type) is None
            or self.extension != preferred_document_extension(self.content_type)
        ):
            raise InvalidValue("document file type is unsupported")


class DocumentFileReaderPort(Protocol):
    """Bound product access; current ACL, approval, source version and bytes are rechecked."""

    def metadata(self, pin: DocumentFilePin, scope: TenantScope) -> DocumentFileMetadata | None: ...
    def read(self, pin: DocumentFilePin, scope: TenantScope) -> bytes: ...
