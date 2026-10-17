"""Read approved current document originals for a bound product principal and store."""

from collections.abc import Callable
from hashlib import sha256
from typing import Any

from psycopg.rows import dict_row

from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    DocumentFileMetadata,
    DocumentFilePin,
    DocumentFileReaderPort,
    DocumentReadAccess,
    StoragePort,
    TenantScope,
)
from src.domain.services.knowledge_upload_policy import (
    accept_document,
    preferred_document_extension,
)
from src.infrastructure.okf.uploaded_document_search import CURRENT_DOCUMENT_FROM_WHERE, _verified
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.storage.supabase_storage import _normalize_storage_key


class PostgresDocumentFileReader(DocumentFileReaderPort):
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        access: DocumentReadAccess,
        store_id: str,
        storage: StoragePort,
    ) -> None:
        if (
            access.role not in {"owner", "hq_admin", "store_manager"}
            or store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("document files require current manager store access")
        self._connect, self._access, self._store, self._storage = (
            conn_factory,
            access,
            store_id,
            storage,
        )

    def _resolve(
        self, pin: DocumentFilePin, scope: TenantScope
    ) -> tuple[DocumentFileMetadata, str] | None:
        if scope.tenant_id != self._access.tenant_id:
            raise CrossTenantAccess("document file tenant differs from bound access")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(self._access.tenant_id, self._access.actor_id, self._access.role).apply(
                conn
            )
            cur.execute(
                "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "AND role=%s AND status='active' AND (store_id=%s OR "
                "(store_id IS NULL AND role IN ('owner','hq_admin')))",
                (self._access.tenant_id, self._access.actor_id, self._access.role, self._store),
            )
            if cur.fetchone() is None:
                return None
            cur.execute(
                "SELECT j.storage_key,j.content_type,j.content_hash,j.size_bytes,"
                "j.review_status,j.source_type,j.trust_level,j.sensitivity,m.digest,m.manifest "
                + CURRENT_DOCUMENT_FROM_WHERE
                + "AND j.track_id=%s AND NOT EXISTS(SELECT 1 FROM document_revision_requests r "
                "JOIN okf_ingest_jobs replacement ON replacement.tenant_id=r.tenant_id "
                "AND replacement.track_id=r.new_track_id WHERE r.tenant_id=j.tenant_id "
                "AND r.old_track_id=j.track_id AND r.state='processed' "
                "AND replacement.status='processed' AND replacement.content_hash<>j.content_hash)",
                (self._access.tenant_id, self._store, pin.track_id),
            )
            row = cur.fetchone()
        if (
            row is None
            or row["review_status"] != "approved"
            or row["sensitivity"] not in {"public", "internal"}
            or row["source_type"] == "agent_generated"
            or row["trust_level"] == "blocked"
            or row["content_hash"] != pin.content_sha256
            or row["digest"] != pin.manifest_digest
            or _verified(row["manifest"], row["digest"]) is None
        ):
            return None
        extension = preferred_document_extension(row["content_type"])
        if extension is None:
            return None
        try:
            key = _normalize_storage_key(row["storage_key"])
            if not key.startswith(self._access.tenant_id + "/"):
                return None
            meta = DocumentFileMetadata(
                pin,
                row["content_type"],
                extension,
                row["size_bytes"],
            )
        except (ValueError, InvalidValue):
            return None
        return meta, key

    def metadata(self, pin: DocumentFilePin, scope: TenantScope) -> DocumentFileMetadata | None:
        resolved = self._resolve(pin, scope)
        return None if resolved is None else resolved[0]

    def read(self, pin: DocumentFilePin, scope: TenantScope) -> bytes:
        resolved = self._resolve(pin, scope)
        if resolved is None:
            raise PermissionDenied("document original is no longer available under its source pin")
        meta, key = resolved
        body = self._storage.get(key)
        if len(body) != meta.size_bytes or sha256(body).hexdigest() != pin.content_sha256:
            raise PermissionDenied("document original bytes differ from their admitted source")
        accept_document(
            filename=f"attachment.{meta.extension}", data=body, content_type=meta.content_type
        )
        if self._resolve(pin, scope) != resolved:
            raise PermissionDenied(
                "document authority or source changed while reading the original"
            )
        return body
