"""업로드 문서 쪽 단위 검색. 처리 완료된 문서의 manifest를 `OKFPort.search` 모양으로 돌려준다.

검색 결과는 `RetrieveKnowledgeUseCase`의 injection 게이트를 같은 경로로 지난다. 범위는 세 겹이다.
1. RLS: `app.can_read_document_manifest`가 테넌트, 처리 완료, `scope='tenant'`, 활성 멤버십의
   역할과 매장을 강제한다.
2. SQL 조건: 현재 매장 문서와 테넌트 공통 문서(`store_id IS NULL`)만 읽는다. 같은 테넌트의 다른
   매장 문서는 본사 역할이어도 이 경로로 나오지 않는다.
3. 버전: 처리된 개정으로 대체된 옛 버전은 제외하고, digest가 맞지 않는 manifest는 인용하지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from typing import Any, Final

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.document_revision import DocumentManifest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import DocumentReadAccess, OKFSearchResult, TenantScope
from src.domain.interfaces.ports.uploaded_document import UploadedDocumentHit
from src.domain.value_objects.document_citation import DocumentCitation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_MANAGER_ROLES: Final = frozenset({"owner", "hq_admin", "store_manager"})
_MAX_TOKENS: Final = 8
_MIN_TOKEN_CHARS: Final = 2
_MAX_DOCUMENTS: Final = 50
_SNIPPET_CHARS: Final = 200
_LIKE_ESCAPE = re.compile(r"([\\%_])")

CURRENT_DOCUMENT_FROM_WHERE: Final = (
    "FROM okf_ingest_jobs j JOIN document_page_manifests m "
    "ON m.tenant_id=j.tenant_id AND m.track_id=j.track_id "
    "WHERE j.tenant_id=%s AND j.status='processed' AND j.scope='tenant' "
    "AND (j.store_id IS NULL OR j.store_id=%s) "
    "AND NOT EXISTS(SELECT 1 FROM document_revision_requests r "
    "JOIN okf_ingest_jobs n ON n.tenant_id=r.tenant_id AND n.track_id=r.new_track_id "
    "WHERE r.tenant_id=j.tenant_id AND r.old_track_id=j.track_id AND r.state='processed' "
    "AND r.old_digest<>r.new_digest AND n.status='processed') "
)
_CURRENT_DOCUMENT_SQL: Final = (
    "SELECT j.track_id::text AS track_id,j.doc_id,j.uploader_context,j.source_type,"
    "j.trust_level,j.review_status,j.sensitivity,m.digest,m.manifest " + CURRENT_DOCUMENT_FROM_WHERE
)
# 읽을 문서 수를 제한하더라도 최신순이 아니라 질의 단어가 많이 맞는 순서로 고른다. 최신순으로 자르면
# 단어 하나만 맞는 새 문서가 많을 때 가장 잘 맞는 옛 문서가 오류 없이 결과에서 빠진다.
# 문서 전체에서 맞는 단어 수는 쪽 단위 수보다 작지 않으므로,
# 기준 미만인 문서는 어떤 쪽도 결과가 되지 못해 미리 뺀다.
_SQL: Final = (
    "SELECT * FROM (SELECT j.track_id::text AS track_id,j.doc_id,j.uploader_context,"
    "j.source_type,j.trust_level,j.review_status,j.sensitivity,m.digest,m.manifest,"
    "m.created_at,(SELECT count(*) FROM unnest(%s::text[]) AS p(pattern) "
    "WHERE m.manifest::text ILIKE p.pattern) AS document_matches "
    + CURRENT_DOCUMENT_FROM_WHERE
    + ") AS candidates WHERE document_matches >= %s "
    "ORDER BY document_matches DESC,created_at DESC,track_id LIMIT %s"
)


def query_tokens(query: str) -> list[str]:
    """질의를 정규화한 중복 없는 단어 목록. 한 글자 단어는 일치 판단에 쓰지 않는다."""
    normalized = unicodedata.normalize("NFC", query).lower()
    seen: dict[str, None] = {}
    for token in normalized.split():
        if len(token) >= _MIN_TOKEN_CHARS:
            seen.setdefault(token)
    return list(seen)[:_MAX_TOKENS]


def _snippet(text: str, tokens: list[str]) -> str:
    lowered = text.lower()
    positions = [lowered.find(token) for token in tokens if token in lowered]
    start = max(min(positions) - 40, 0) if positions else 0
    return text[start : start + _SNIPPET_CHARS].strip()


class PostgresUploadedDocumentSearch:
    """`OKFPort`의 읽기 전용 구현. 한 번의 매니저 run이 쥔 접수자와 현재 매장에 결속한다."""

    def __init__(
        self,
        conn_factory: Callable[[], Connection[Any]],
        *,
        access: ConversationAccess | DocumentReadAccess,
        store_id: str,
    ) -> None:
        if access.role not in _MANAGER_ROLES or store_id not in access.authorized_store_ids:
            raise PermissionDenied("document search requires a manager role covering its store")
        self._connect, self._access, self._store_id = conn_factory, access, store_id

    def search(
        self, query: str, type: str | None, tags: list[str] | None, scope: TenantScope
    ) -> list[OKFSearchResult]:
        if scope.tenant_id != self._access.tenant_id:
            raise CrossTenantAccess("document search scope differs from the bound access")
        if type is not None or tags:
            raise InvalidValue("uploaded document search has no type or tag filters")
        tokens = query_tokens(query)
        if not tokens:
            return []
        patterns = ["%" + _LIKE_ESCAPE.sub(r"\\\1", token) + "%" for token in tokens]
        needed = max(1, -(-len(tokens) // 2))
        with (
            self._connect() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(
                self._access.tenant_id, actor_id=self._access.actor_id, actor_role=self._access.role
            ).apply(conn)
            cur.execute(
                _SQL,
                (patterns, self._access.tenant_id, self._store_id, needed, _MAX_DOCUMENTS),
            )
            rows = cur.fetchall()
        hits: list[OKFSearchResult] = []
        for row in rows:
            manifest = _verified(row["manifest"], row["digest"])
            if manifest is None:
                continue
            for page in manifest.pages:
                lowered = page.text.lower()
                matched = sum(1 for token in tokens if token in lowered)
                if matched >= needed:
                    hits.append(
                        _hit(
                            row,
                            tenant_id=self._access.tenant_id,
                            manifest=manifest,
                            page_index=page.index,
                            text=page.text,
                            score=matched / len(tokens),
                            tokens=tokens,
                        )
                    )
        return hits

    def current_page(
        self, track_id: str, page_index: int, query: str, scope: TenantScope
    ) -> UploadedDocumentHit | None:
        """Re-resolve an admitted page through the same live ACL and revision boundary."""
        if scope.tenant_id != self._access.tenant_id:
            raise CrossTenantAccess("document page scope differs from the bound access")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(
                self._access.tenant_id, actor_id=self._access.actor_id, actor_role=self._access.role
            ).apply(conn)
            cur.execute(
                _CURRENT_DOCUMENT_SQL + "AND j.track_id=%s",
                (self._access.tenant_id, self._store_id, track_id),
            )
            row = cur.fetchone()
        if row is None:
            return None
        manifest = _verified(row["manifest"], row["digest"])
        if manifest is None or not 0 <= page_index < len(manifest.pages):
            return None
        return _hit(
            row,
            tenant_id=self._access.tenant_id,
            manifest=manifest,
            page_index=page_index,
            text=manifest.pages[page_index].text,
            score=1,
            tokens=query_tokens(query),
        )

    def view(self, concept_id: str, scope: TenantScope) -> Any:
        raise PermissionDenied("uploaded document search does not expose concept views")

    def propose_patch(self, concept_id: str, patch: Any, rationale: str) -> str:
        raise PermissionDenied("uploaded document search is read only")


def _verified(payload: Any, digest: str) -> DocumentManifest | None:
    """저장된 digest와 다시 계산한 digest가 같은 manifest만 인용한다."""
    try:
        if payload.get("canonicalization") != "text-pages-nfc-lf-v1":
            return None
        pages = payload["pages"]
        manifest = DocumentManifest.from_pages({p["index"]: p["text"] for p in pages})
    except (AttributeError, KeyError, TypeError, InvalidValue):
        return None
    return manifest if manifest.digest == digest and len(pages) == len(manifest.pages) else None


def _hit(  # noqa: PLR0913
    row: dict[str, Any],
    *,
    tenant_id: str,
    manifest: DocumentManifest,
    page_index: int,
    text: str,
    score: float,
    tokens: list[str],
) -> UploadedDocumentHit:
    citation = DocumentCitation(
        track_id=row["track_id"],
        doc_id=row["doc_id"],
        manifest_digest=manifest.digest,
        page_index=page_index,
        excerpt_hash=manifest.pages[page_index].digest,
    )
    return UploadedDocumentHit(
        concept_id=f"{row['track_id']}#{page_index}",
        tenant_id=tenant_id,
        scope="tenant",
        title=(row["uploader_context"] or "업로드 문서")[:300],
        snippet=_snippet(text, tokens),
        citation_ref=citation.ref,
        source_url=None,
        source_type=row["source_type"],
        trust_level=row["trust_level"],
        review_status=row["review_status"],
        sensitivity=row["sensitivity"],
        # 문서 본문은 데이터다. 게이트는 통과시키되 결과에 untrusted 표시를 붙여 돌려준다.
        injection_policy="sanitize",
        ttl_days=None,
        stale=False,
        score=score,
        citation=citation,
    )
