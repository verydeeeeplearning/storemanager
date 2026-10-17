"""Verified parsed sources, bounded revision processing and audited human decisions."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.flag_revised_standards import flag_revised_standards
from src.domain.entities.document_revision import (
    DocumentManifest,
    DocumentRevisionConflict,
    revision_hashes,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.domain.services.revision_impact import DocumentSpan, ItemGrounding, StandardRevisionReview
from src.infrastructure.api.authz import active_membership_store_ids
from src.infrastructure.persistence.tenant_scope import GucTenantScope


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def _manifest(payload: dict[str, Any], digest: str) -> DocumentManifest:
    if payload.get("canonicalization") != "text-pages-nfc-lf-v1":
        raise DocumentRevisionConflict("unsupported document manifest")
    pages = payload["pages"]
    result = DocumentManifest.from_pages({p["index"]: p["text"] for p in pages})
    if len(pages) != len(result.pages) or result.digest != digest:
        raise DocumentRevisionConflict("parsed document manifest has changed")
    return result


def capture_document_manifest(
    conn: Connection,
    *,
    track_id: str,
    manifest: DocumentManifest,
) -> None:
    """Use the ingestion transaction; no commit and no user-provided page evidence."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT tenant_id::text FROM okf_ingest_jobs WHERE track_id=%s FOR UPDATE", (track_id,)
        )
        job = cur.fetchone()
        if job is None:
            raise KeyError("ingestion job")
        cur.execute(
            "INSERT INTO document_page_manifests(tenant_id,track_id,digest,manifest) "
            "VALUES(%s,%s,%s,%s) ON CONFLICT(tenant_id,track_id) DO NOTHING",
            (job["tenant_id"], track_id, manifest.digest, Jsonb(manifest.payload())),
        )
        cur.execute(
            "SELECT digest FROM document_page_manifests WHERE tenant_id=%s AND track_id=%s",
            (job["tenant_id"], track_id),
        )
        stored = cur.fetchone()
        if stored is None or stored["digest"] != manifest.digest:
            raise DocumentRevisionConflict("reindex cannot overwrite immutable parsed evidence")


def _authorize(cur: Any, identity: AuthoringIdentity, *, write: bool = False) -> None:
    roles = {"owner", "hq_admin"} if write else {"owner", "hq_admin", "store_manager", "auditor"}
    if identity.role not in roles:
        raise PermissionDenied("document revision action is outside the current role")
    active_membership_store_ids(cur, identity)


def _document(cur: Any, identity: AuthoringIdentity, track_id: str) -> dict[str, Any]:
    cur.execute(
        "SELECT j.track_id::text,j.doc_id,j.store_id,j.content_type,m.digest,m.manifest "
        "FROM okf_ingest_jobs j JOIN document_page_manifests m "
        "ON m.tenant_id=j.tenant_id AND m.track_id=j.track_id "
        "WHERE j.tenant_id=%s AND j.track_id=%s AND j.status='processed' AND j.scope='tenant' "
        "FOR SHARE OF j",
        (identity.tenant_id, str(UUID(track_id))),
    )
    row = cur.fetchone()
    if row is None:
        raise KeyError("processed document not found")
    if identity.store_id is not None and row["store_id"] not in {None, identity.store_id}:
        raise PermissionDenied("document is outside the verified store binding")
    _manifest(row["manifest"], row["digest"])
    return row


def _is_deleted(cur: Any, identity: AuthoringIdentity, track_id: str) -> bool:
    """문서 job 행이 없거나 파기 중이면 삭제된 문서다. 읽을 수 없는 다른 사유와 구분한다."""
    cur.execute(
        "SELECT status FROM okf_ingest_jobs WHERE tenant_id=%s AND track_id=%s",
        (identity.tenant_id, str(UUID(track_id))),
    )
    row = cur.fetchone()
    return row is None or row["status"] in {"purge_pending", "purging"}


def _parent(cur: Any, identity: AuthoringIdentity, template: str, version: int) -> dict[str, Any]:
    cur.execute(
        "SELECT store_id::text,operation_kind FROM operation_templates "
        "WHERE tenant_id=%s AND template_id=%s AND version=%s",
        (identity.tenant_id, template, version),
    )
    row = cur.fetchone()
    if row is None:
        raise KeyError("declaration not found")
    if identity.store_id is not None and row["store_id"] != identity.store_id:
        raise PermissionDenied("declaration is outside the verified store binding")
    return row


def _request_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "revisionId": str(row["revision_id"]),
        "state": row["state"],
        "openedReviewIds": [str(value) for value in row["opened_review_ids"]],
        "error": row["error"],
    }


class PostgresDocumentRevisions:
    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory

    @contextmanager
    def _cursor(self, identity: AuthoringIdentity, *, write: bool = False):
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(
                identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
            ).apply(conn)
            _authorize(cur, identity, write=write)
            yield cur

    def documents(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]:
        with self._cursor(identity) as cur:
            cur.execute(
                "SELECT j.track_id::text,j.doc_id,j.store_id,j.content_type,"
                "j.uploader_context,j.created_at,m.digest,"
                "jsonb_array_length(m.manifest->'pages') AS pages "
                "FROM okf_ingest_jobs j JOIN document_page_manifests m "
                "ON m.tenant_id=j.tenant_id AND m.track_id=j.track_id "
                "WHERE j.tenant_id=%s AND j.status='processed' "
                "AND (%s::text IS NULL OR j.store_id IS NULL OR j.store_id=%s) "
                "ORDER BY m.created_at DESC,j.track_id LIMIT 100",
                (identity.tenant_id, identity.store_id, identity.store_id),
            )
            return tuple(
                {
                    "trackId": row["track_id"],
                    "docId": row["doc_id"],
                    "storeId": row["store_id"],
                    "contentType": row["content_type"],
                    "manifestDigest": row["digest"],
                    "pageCount": row["pages"],
                    "title": row["uploader_context"][:300] or "업로드 문서",
                    "uploadedAt": row["created_at"].isoformat(),
                }
                for row in cur.fetchall()
            )

    def document(self, identity: AuthoringIdentity, *, track_id: str) -> dict[str, Any]:
        with self._cursor(identity) as cur:
            row = _document(cur, identity, track_id)
            return {
                "trackId": row["track_id"],
                "docId": row["doc_id"],
                "manifestDigest": row["digest"],
                "manifest": row["manifest"],
            }

    def link_source(
        self,
        identity: AuthoringIdentity,
        *,
        template_id: str,
        template_version: int,
        item_id: str,
        track_id: str,
        page_idx: int,
        manifest_digest: str,
    ) -> dict[str, Any]:
        with self._cursor(identity, write=True) as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,6611))",
                (f"{identity.tenant_id}:{track_id}",),
            )
            parent = _parent(cur, identity, template_id, template_version)
            document = _document(cur, identity, track_id)
            if document["store_id"] is not None and document["store_id"] != parent["store_id"]:
                raise PermissionDenied("a store source cannot become another scope's provenance")
            manifest = _manifest(document["manifest"], document["digest"])
            if manifest_digest != manifest.digest or not 0 <= page_idx < len(manifest.pages):
                raise DocumentRevisionConflict("source page or parsed manifest changed")
            cur.execute(
                "SELECT 1 FROM operation_template_items WHERE tenant_id=%s "
                "AND template_id=%s AND template_version=%s AND item_id=%s",
                (identity.tenant_id, template_id, template_version, item_id),
            )
            if cur.fetchone() is None:
                raise KeyError("declaration item")
            cur.execute(
                "SELECT 1 FROM standard_document_sources WHERE tenant_id=%s "
                "AND template_id=%s AND template_version=%s AND item_id=%s "
                "AND track_id=%s AND page_idx=%s",
                (identity.tenant_id, template_id, template_version, item_id, track_id, page_idx),
            )
            existing = cur.fetchone()
            if existing is None:
                cur.execute(
                    "SELECT 1 FROM document_revision_requests WHERE tenant_id=%s "
                    "AND old_track_id=%s AND state='processed' AND old_digest<>new_digest",
                    (identity.tenant_id, track_id),
                )
                if cur.fetchone() is not None:
                    raise DocumentRevisionConflict(
                        "choose the revised document before linking a new source"
                    )
            cur.execute(
                "INSERT INTO standard_document_sources(tenant_id,template_id,template_version,"
                "item_id,track_id,page_idx,manifest_digest,excerpt_hash,linked_by) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (
                    identity.tenant_id,
                    template_id,
                    template_version,
                    item_id,
                    track_id,
                    page_idx,
                    manifest.digest,
                    manifest.pages[page_idx].digest,
                    identity.actor_id,
                ),
            )
            return {
                "templateId": template_id,
                "templateVersion": template_version,
                "itemId": item_id,
                "trackId": track_id,
                "pageIndex": page_idx,
                "manifestDigest": manifest.digest,
                "maturityPromoted": False,
            }

    def submit(
        self,
        identity: AuthoringIdentity,
        *,
        revision_id: str,
        old_track_id: str,
        new_track_id: str,
        old_digest: str,
        new_digest: str,
        page_mapping: tuple[tuple[int, int], ...],
    ) -> dict[str, Any]:
        command = _digest([old_track_id, new_track_id, old_digest, new_digest, page_mapping])
        with self._cursor(identity, write=True) as cur:
            old = _document(cur, identity, old_track_id)
            new = _document(cur, identity, new_track_id)
            if (
                old["digest"] != old_digest
                or new["digest"] != new_digest
                or old["store_id"] != new["store_id"]
            ):
                raise DocumentRevisionConflict("source manifests or document scopes differ")
            original = _manifest(old["manifest"], old_digest)
            updated = _manifest(new["manifest"], new_digest)
            revision_hashes(old["doc_id"], original, updated, page_mapping)
            # Every original page is accounted for; inserted pages require explicit mapping.
            if {pair[0] for pair in page_mapping} != set(range(len(original.pages))):
                raise InvalidValue("map every original page before requesting revision review")
            cur.execute(
                "INSERT INTO document_revision_requests(tenant_id,revision_id,old_track_id,"
                "new_track_id,old_digest,new_digest,page_mapping,command_digest,submitted_by,"
                "submitted_role,submitted_store_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT(tenant_id,revision_id) DO NOTHING",
                (
                    identity.tenant_id,
                    str(UUID(revision_id)),
                    old_track_id,
                    new_track_id,
                    old_digest,
                    new_digest,
                    Jsonb(page_mapping),
                    command,
                    identity.actor_id,
                    identity.role,
                    identity.store_id,
                ),
            )
            cur.execute(
                "SELECT * FROM document_revision_requests WHERE tenant_id=%s AND revision_id=%s",
                (identity.tenant_id, revision_id),
            )
            row = cur.fetchone()
            if row["command_digest"] != command:
                raise DocumentRevisionConflict("revision ID already belongs to another relation")
            return _request_view(row)

    def requests(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]:
        with self._cursor(identity) as cur:
            cur.execute(
                "SELECT * FROM document_revision_requests WHERE tenant_id=%s "
                "AND (%s::uuid IS NULL OR submitted_store_id=%s) "
                "ORDER BY submitted_at DESC LIMIT 100",
                (identity.tenant_id, identity.store_id, identity.store_id),
            )
            return tuple(_request_view(row) for row in cur.fetchall())

    def successor(self, identity: AuthoringIdentity, *, review_id: str) -> dict[str, Any] | None:
        with self._cursor(identity) as cur:
            cur.execute(
                "SELECT * FROM standard_revision_reviews WHERE tenant_id=%s "
                "AND review_id=%s AND document_revision_id IS NOT NULL",
                (identity.tenant_id, review_id),
            )
            row = cur.fetchone()
            if row is None:
                raise KeyError("document review")
            self._review(cur, identity, row)
            cur.execute(
                "SELECT p.draft_id::text,p.template_id::text,p.template_version "
                "FROM hq_work_plan_publications p JOIN hq_work_plan_drafts d "
                "ON p.tenant_id=d.tenant_id AND p.draft_id=d.draft_id "
                "WHERE p.tenant_id=%s AND p.template_id=%s "
                "AND p.template_version=%s AND d.base_version=%s",
                (
                    identity.tenant_id,
                    row["template_id"],
                    row["template_version"] + 1,
                    row["template_version"],
                ),
            )
            publication = cur.fetchone()
            return (
                None
                if publication is None
                else {
                    "draftId": publication["draft_id"],
                    "templateId": publication["template_id"],
                    "templateVersion": publication["template_version"],
                }
            )

    @staticmethod
    def _review(cur: Any, identity: AuthoringIdentity, row: dict[str, Any]) -> dict[str, Any]:
        parent = _parent(cur, identity, str(row["template_id"]), row["template_version"])
        old_gone = _is_deleted(cur, identity, str(row["old_track_id"]))
        new_gone = _is_deleted(cur, identity, str(row["new_track_id"]))
        # 삭제된 쪽은 본문을 읽을 수 없다. 목록에서 사라지게 두지 않고 표시만 남긴다.
        old = None if old_gone else _document(cur, identity, str(row["old_track_id"]))
        new = None if new_gone else _document(cur, identity, str(row["new_track_id"]))
        cur.execute(
            "SELECT old_digest,new_digest FROM document_revision_requests "
            "WHERE tenant_id=%s AND revision_id=%s",
            (identity.tenant_id, row["document_revision_id"]),
        )
        request = cur.fetchone()
        if request is None:
            raise KeyError("document revision request")
        cur.execute(
            "SELECT * FROM standard_document_review_decisions WHERE tenant_id=%s AND review_id=%s",
            (identity.tenant_id, row["review_id"]),
        )
        decision = cur.fetchone()
        cur.execute(
            "SELECT label FROM operation_template_items WHERE tenant_id=%s "
            "AND template_id=%s AND template_version=%s AND item_id=%s",
            (identity.tenant_id, row["template_id"], row["template_version"], row["item_id"]),
        )
        item = cur.fetchone()
        return {
            "reviewId": str(row["review_id"]),
            "state": row["state"],
            "templateId": str(row["template_id"]),
            "templateVersion": row["template_version"],
            "itemId": row["item_id"],
            "itemLabel": item["label"] if item else row["item_id"],
            "operationKind": parent["operation_kind"],
            "storeId": parent["store_id"],
            "oldTrackId": str(row["old_track_id"]),
            "newTrackId": str(row["new_track_id"]),
            "oldPageIndex": row["page_idx"],
            "newPageIndex": row["new_page_idx"],
            "oldDigest": request["old_digest"],
            "newDigest": request["new_digest"],
            # 삭제된 쪽의 본문은 빈 문자열이다. 화면 계약(문자열)을 유지하고 sourceDeleted로 알린다.
            "oldText": "" if old is None else old["manifest"]["pages"][row["page_idx"]]["text"],
            "newText": "" if new is None else new["manifest"]["pages"][row["new_page_idx"]]["text"],
            "sourceDeleted": old_gone or new_gone,
            "decision": None
            if decision is None
            else {
                "decisionId": str(decision["decision_id"]),
                "action": decision["decision"],
                "reason": decision["reason"],
                "decidedBy": decision["decided_by"],
                "decidedAt": decision["decided_at"].isoformat(),
                "publicationDraftId": (
                    str(decision["publication_draft_id"])
                    if decision["publication_draft_id"]
                    else None
                ),
            },
        }

    def reviews(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]:
        with self._cursor(identity) as cur:
            cur.execute(
                "SELECT r.* FROM standard_revision_reviews r JOIN operation_templates p "
                "ON p.tenant_id=r.tenant_id AND p.template_id=r.template_id "
                "AND p.version=r.template_version WHERE r.tenant_id=%s "
                "AND r.document_revision_id IS NOT NULL "
                "AND (%s::uuid IS NULL OR p.store_id=%s::uuid) "
                "ORDER BY r.created_at DESC,r.review_id LIMIT 100",
                (identity.tenant_id, identity.store_id, identity.store_id),
            )
            return tuple(self._review(cur, identity, row) for row in cur.fetchall())

    def withdrawn_sources(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]:
        """삭제된 문서를 근거로 삼았던 기준 항목. 남은 다른 출처가 있는지도 함께 준다."""
        with self._cursor(identity) as cur:
            cur.execute(
                "SELECT w.*,p.operation_kind,p.store_id::text AS store_id,i.label,"
                "EXISTS(SELECT 1 FROM standard_document_sources s "
                "WHERE s.tenant_id=w.tenant_id AND s.template_id=w.template_id "
                "AND s.template_version=w.template_version AND s.item_id=w.item_id) AS grounded "
                "FROM standard_source_withdrawals w "
                "JOIN operation_templates p ON p.tenant_id=w.tenant_id "
                "AND p.template_id=w.template_id AND p.version=w.template_version "
                "LEFT JOIN operation_template_items i ON i.tenant_id=w.tenant_id "
                "AND i.template_id=w.template_id AND i.template_version=w.template_version "
                "AND i.item_id=w.item_id "
                "WHERE w.tenant_id=%s AND (%s::uuid IS NULL OR p.store_id=%s::uuid) "
                "ORDER BY w.withdrawn_at DESC,w.template_id,w.item_id,w.page_idx LIMIT 100",
                (identity.tenant_id, identity.store_id, identity.store_id),
            )
            return tuple(
                {
                    "templateId": str(row["template_id"]),
                    "templateVersion": row["template_version"],
                    "itemId": row["item_id"],
                    "itemLabel": row["label"] or row["item_id"],
                    "operationKind": row["operation_kind"],
                    "storeId": row["store_id"],
                    "docId": row["doc_id"],
                    "trackId": str(row["track_id"]),
                    "pageIndex": row["page_idx"],
                    "manifestDigest": row["manifest_digest"],
                    "excerptHash": row["excerpt_hash"],
                    "reason": row["reason"],
                    "withdrawnAt": row["withdrawn_at"].isoformat(),
                    "stillGrounded": row["grounded"],
                }
                for row in cur.fetchall()
            )

    def decide(
        self,
        identity: AuthoringIdentity,
        *,
        review_id: str,
        decision_id: str,
        decision: str,
        reason: str,
        publication_draft_id: str | None,
    ) -> dict[str, Any]:
        if decision not in {"keep", "replace"} or not 1 <= len(reason.strip()) <= 2000:
            raise InvalidValue("a bounded reason and explicit keep/replace decision are required")
        if (decision == "replace") != (publication_draft_id is not None):
            raise InvalidValue("replace requires the successor publication")
        command = _digest([review_id, decision_id, decision, reason, publication_draft_id])
        with self._cursor(identity, write=True) as cur:
            cur.execute(
                "SELECT * FROM standard_revision_reviews WHERE tenant_id=%s "
                "AND review_id=%s AND document_revision_id IS NOT NULL FOR UPDATE",
                (identity.tenant_id, str(UUID(review_id))),
            )
            row = cur.fetchone()
            if row is None:
                raise KeyError("document review")
            view = self._review(cur, identity, row)  # recheck both sources and exact parent
            cur.execute(
                "SELECT command_digest FROM standard_document_review_decisions "
                "WHERE tenant_id=%s AND review_id=%s",
                (identity.tenant_id, review_id),
            )
            previous = cur.fetchone()
            if previous is not None:
                if previous["command_digest"] != command:
                    raise DocumentRevisionConflict("review was already decided differently")
                return view
            if view["sourceDeleted"]:
                raise DocumentRevisionConflict("a deleted source document cannot be decided on")
            if row["state"] != "pending":
                raise DocumentRevisionConflict("review is no longer pending")
            cur.execute(
                "SELECT 1 FROM document_revision_requests newer "
                "JOIN document_revision_requests old "
                "ON old.tenant_id=newer.tenant_id AND old.old_track_id=newer.old_track_id "
                "WHERE old.tenant_id=%s AND old.revision_id=%s "
                "AND newer.submitted_at>old.submitted_at AND newer.new_digest<>old.new_digest",
                (identity.tenant_id, row["document_revision_id"]),
            )
            if cur.fetchone() is not None:
                raise DocumentRevisionConflict("a newer document revision requires review")
            if publication_draft_id is not None:
                cur.execute(
                    "SELECT 1 FROM hq_work_plan_publications p JOIN hq_work_plan_drafts d "
                    "ON d.tenant_id=p.tenant_id AND d.draft_id=p.draft_id "
                    "JOIN standard_document_sources s ON s.tenant_id=p.tenant_id "
                    "AND s.template_id=p.template_id AND s.template_version=p.template_version "
                    "WHERE p.tenant_id=%s AND p.draft_id=%s AND p.template_id=%s "
                    "AND d.base_version=%s AND p.template_version=%s "
                    "AND s.item_id=%s AND s.track_id=%s AND s.page_idx=%s AND s.excerpt_hash=%s",
                    (
                        identity.tenant_id,
                        str(UUID(publication_draft_id)),
                        row["template_id"],
                        row["template_version"],
                        row["template_version"] + 1,
                        row["item_id"],
                        row["new_track_id"],
                        row["new_page_idx"],
                        row["new_excerpt_hash"],
                    ),
                )
                if cur.fetchone() is None:
                    raise DocumentRevisionConflict(
                        "publication must revise this exact item and source"
                    )
            cur.execute(
                "SELECT id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "AND role=%s AND status='active' ORDER BY id LIMIT 1 FOR SHARE",
                (identity.tenant_id, identity.actor_id, identity.role),
            )
            membership = cur.fetchone()
            if membership is None:
                raise PermissionDenied("current membership is unavailable")
            cur.execute(
                "INSERT INTO standard_document_review_decisions(tenant_id,review_id,"
                "decision_id,decision,reason,publication_draft_id,decided_by,membership_id,"
                "command_digest) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    identity.tenant_id,
                    review_id,
                    str(UUID(decision_id)),
                    decision,
                    reason,
                    publication_draft_id,
                    identity.actor_id,
                    membership["id"],
                    command,
                ),
            )
            row["state"] = "accepted" if decision == "replace" else "rejected"
            cur.execute(
                "UPDATE standard_revision_reviews SET state=%s WHERE tenant_id=%s AND review_id=%s",
                (row["state"], identity.tenant_id, review_id),
            )
            return self._review(cur, identity, row)


class _RevisionTransaction:
    """One cursor implements the existing use case's reader and writer ports."""

    def __init__(self, cur: Any, request: dict[str, Any], mapping: dict[int, int]) -> None:
        self.cur, self.request, self.mapping = cur, request, mapping

    def spans_for_documents(
        self, *, tenant_id: str, doc_ids: Sequence[str]
    ) -> tuple[ItemGrounding, ...]:
        self.cur.execute(
            "SELECT s.*,j.doc_id FROM standard_document_sources s JOIN okf_ingest_jobs j "
            "ON j.tenant_id=s.tenant_id AND j.track_id=s.track_id "
            "JOIN operation_templates p ON p.tenant_id=s.tenant_id AND p.template_id=s.template_id "
            "AND p.version=s.template_version "
            "WHERE s.tenant_id=%s AND s.track_id=%s AND j.doc_id=ANY(%s) "
            "AND (%s::uuid IS NULL OR p.store_id=%s)",
            (
                tenant_id,
                self.request["old_track_id"],
                list(doc_ids),
                self.request["submitted_store_id"],
                self.request["submitted_store_id"],
            ),
        )
        return tuple(
            ItemGrounding(
                str(r["template_id"]),
                r["template_version"],
                r["item_id"],
                DocumentSpan(r["doc_id"], r["page_idx"], r["excerpt_hash"]),
            )
            for r in self.cur.fetchall()
        )

    def open_reviews(self, reviews: Sequence[StandardRevisionReview]) -> tuple[str, ...]:
        opened = []
        for review in reviews:
            self.cur.execute(
                "INSERT INTO standard_revision_reviews(tenant_id,review_id,template_id,"
                "template_version,item_id,doc_id,page_idx,old_excerpt_hash,new_excerpt_hash,"
                "document_revision_id,old_track_id,new_track_id,new_page_idx) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING "
                "RETURNING review_id::text",
                (
                    review.tenant_id,
                    review.review_id,
                    review.template_id,
                    review.template_version,
                    review.item_id,
                    review.doc_id,
                    review.page_idx,
                    review.old_excerpt_hash,
                    review.new_excerpt_hash,
                    self.request["revision_id"],
                    self.request["old_track_id"],
                    self.request["new_track_id"],
                    self.mapping[review.page_idx],
                ),
            )
            row = self.cur.fetchone()
            if row:
                opened.append(row["review_id"])
        return tuple(opened)


if TYPE_CHECKING:
    from src.domain.interfaces.ports import StandardRevisionReviewPort

    def _revision_transaction_satisfies_the_review_port(
        transaction: _RevisionTransaction,
    ) -> StandardRevisionReviewPort:
        """타입 검사 전용. 재승인 대기를 여는 운영 구현이 포트를 그대로 만족하는지 mypy 가 확인한다.

        PLAN_70 Phase 2(B7m): 시험만 쓰던 어댑터 `PostgresStandardRevisionReviews` 를 지우면서,
        포트의 운영 구현이 이 클래스라는 사실을 이름으로 남긴다.
        """
        return transaction


def drain_document_revisions(conn: Connection, *, max_jobs: int = 50) -> int:
    """Claim, detect, record reviews and finish atomically; crash rolls everything back."""
    from src.application.use_cases.product_actions import ProductIdentity

    processed = 0
    for _ in range(max_jobs):
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM document_revision_requests WHERE state='pending' "
                "ORDER BY submitted_at,revision_id FOR UPDATE SKIP LOCKED LIMIT 1"
            )
            row = cur.fetchone()
            if row is None:
                break
            identity = ProductIdentity(
                str(row["tenant_id"]),
                row["submitted_by"],
                row["submitted_role"],
                str(row["submitted_store_id"]) if row["submitted_store_id"] else None,
            )
            try:
                # Row-level savepoint keeps a denied request from poisoning the drain.
                with conn.transaction():
                    _authorize(cur, identity, write=True)
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,6611))",
                        (f"{identity.tenant_id}:{row['old_track_id']}",),
                    )
                    old = _document(cur, identity, str(row["old_track_id"]))
                    new = _document(cur, identity, str(row["new_track_id"]))
                    old_manifest = _manifest(old["manifest"], row["old_digest"])
                    new_manifest = _manifest(new["manifest"], row["new_digest"])
                    mapping = tuple(row["page_mapping"])
                    revised = revision_hashes(old["doc_id"], old_manifest, new_manifest, mapping)
                    transaction = _RevisionTransaction(cur, row, dict(mapping))
                    opened = flag_revised_standards(
                        tenant_id=identity.tenant_id,
                        revised=revised,
                        groundings=transaction,
                        reviews=transaction,
                    )
                    cur.execute(
                        "UPDATE document_revision_requests SET state='processed',"
                        "processed_at=now(),opened_review_ids=%s::uuid[] "
                        "WHERE tenant_id=%s AND revision_id=%s",
                        (list(opened), identity.tenant_id, row["revision_id"]),
                    )
            except (KeyError, PermissionDenied, InvalidValue, DocumentRevisionConflict) as exc:
                cur.execute(
                    "UPDATE document_revision_requests SET state='failed',error=%s "
                    "WHERE tenant_id=%s AND revision_id=%s",
                    (type(exc).__name__, identity.tenant_id, row["revision_id"]),
                )
            processed += 1
    return processed
