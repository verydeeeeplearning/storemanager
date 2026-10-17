"""Purpose-bound dossier document reuse and live verification of frozen page evidence."""

import re
from collections.abc import Callable, Mapping, Sequence
from hashlib import sha256
from typing import Any, cast

from psycopg.rows import dict_row

from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ContextFact, DocumentReadAccess, TenantScope
from src.domain.interfaces.ports.uploaded_document import UploadedDocumentHit
from src.domain.services.safe_model_data import (
    contains_sensitive_identity_data,
    sanitize_model_text,
)
from src.infrastructure.okf.uploaded_document_search import PostgresUploadedDocumentSearch
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_QUERIES = {
    "biz_type": "사업자 업종",
    "region": "소재지 지역",
    "annual_revenue_krw": "연매출 매출",
    "employee_count": "상시근로자 직원",
}
_REF = re.compile(
    r"^document:approved:([0-9a-f-]{36}):([0-9a-f]{64}):([0-9a-f]{64}):"
    r"p([0-9]{1,4}):([0-9a-f]{64}):(biz_type|region|annual_revenue_krw|employee_count)$"
)


def _fact(hit: UploadedDocumentHit, field: str) -> ContextFact | None:
    citation = hit.citation
    if (
        citation is None
        or hit.review_status != "approved"
        or hit.sensitivity not in {"public", "internal"}
    ):
        return None
    try:
        text = sanitize_model_text(hit.snippet, max_bytes=2048)
    except ValueError:
        return None
    if (
        not text.strip()
        or hit.source_type == "agent_generated"
        or hit.trust_level == "blocked"
        or contains_sensitive_identity_data({"excerpt": text, "citation_ref": citation.ref})
    ):
        return None
    ref = (
        f"document:approved:{citation.track_id}:{sha256(citation.doc_id.encode()).hexdigest()}:"
        f"{citation.manifest_digest}:p{citation.page_index}:{citation.excerpt_hash}:{field}"
    )
    return ContextFact(ref, text, citation.ref, "internal", "reviewed")


class PostgresDossierDocuments:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def _reader(self, case: Mapping[str, Any]) -> PostgresUploadedDocumentSearch | None:
        tenant, store, actor = (str(case[key]) for key in ("tenant_id", "store_id", "created_by"))
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(tenant).apply(conn)
            cur.execute(
                "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "AND status='active' AND (store_id IS NULL OR store_id=%s) "
                "AND role IN ('owner','hq_admin','store_manager') "
                "ORDER BY CASE role WHEN 'owner' THEN 0 WHEN 'hq_admin' THEN 1 ELSE 2 END LIMIT 1",
                (tenant, actor, store),
            )
            membership = cur.fetchone()
        if membership is None:
            return None
        return PostgresUploadedDocumentSearch(
            self._connect,
            access=DocumentReadAccess(tenant, actor, frozenset({store}), membership["role"]),
            store_id=store,
        )

    def facts(self, case: Mapping[str, Any]) -> tuple[ContextFact, ...]:
        reader = self._reader(case)
        if reader is None:
            return ()
        retrieval = RetrieveKnowledgeUseCase(reader)
        scope = cast(TenantScope, GucTenantScope(str(case["tenant_id"])))
        facts: dict[str, ContextFact] = {}
        for field, query in _QUERIES.items():
            result = retrieval.retrieve(query, scope)
            admitted = 0
            for hit in result.results:
                if isinstance(hit, UploadedDocumentHit) and (fact := _fact(hit, field)) is not None:
                    facts[fact.fact_ref] = fact
                    admitted += 1
                    if admitted == 5:
                        break
        return tuple(facts.values())

    def assert_current(self, case: Mapping[str, Any], facts: Sequence[Mapping[str, Any]]) -> None:
        documents = [
            fact for fact in facts if str(fact.get("fact_ref", "")).startswith("document:")
        ]
        if not documents:
            return
        reader = self._reader(case)
        if reader is None:
            raise PermissionDenied("dossier document authority no longer active")
        scope = cast(TenantScope, GucTenantScope(str(case["tenant_id"])))
        for frozen in documents:
            match = _REF.fullmatch(str(frozen["fact_ref"]))
            if match is None:
                raise PermissionDenied("dossier document evidence binding is unavailable")
            track, _doc_hash, _manifest, page, _excerpt, field = match.groups()
            hit = reader.current_page(track, int(page), _QUERIES[field], scope)
            current = None if hit is None else _fact(hit, field)
            if (
                current is None
                or current.fact_ref != frozen["fact_ref"]
                or current.text != frozen.get("text")
                or current.citation_ref != frozen.get("citation_ref")
            ):
                raise PermissionDenied("dossier document source changed or was withdrawn")
