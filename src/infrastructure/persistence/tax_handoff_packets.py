"""F027: 원천을 고정한 뒤 파일 저장을 확인하는 PostgreSQL 저장소."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, fields
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath
from typing import Any, Literal, cast
from uuid import uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.document_revision import DocumentRevisionConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import StoragePort, TaxHandoffActor
from src.domain.services.knowledge_quota import (
    DEFAULT_MAX_DOCUMENTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DEFAULT_MAX_UPLOADS_PER_HOUR,
    TenantCorpusUsage,
    check_within_quota,
    check_within_rate_limit,
)
from src.domain.services.knowledge_upload_policy import storage_key_for
from src.domain.services.tax_handoff import HandoffInput
from src.domain.services.tax_handoff_packet import OriginalDocument, build_packet
from src.domain.value_objects.knowledge import IngestStatus
from src.domain.value_objects.tax_handoff_packet import (
    DocumentEvidence,
    OwnerHandoverReceipt,
    PacketApproval,
    TaxHandoffDocumentChoice,
    TaxHandoffEvidenceLink,
    TaxHandoffEvidenceLinkChange,
    TaxHandoffEvidencePolicy,
    TaxHandoffPacket,
    TaxHandoffRecipient,
    TaxHandoffSavedPacket,
    TaxHandoffUpload,
    TaxHandoffWorkspace,
    TaxPacketUnavailable,
    apply_evidence_link_change,
    approve_packet,
    assert_evidence_selection_current,
    record_owner_handover,
    tax_evidence_revision,
)
from src.domain.value_objects.tax_original import TaxHandoffOriginal
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence.document_revisions import _manifest
from src.infrastructure.persistence.tax_handoff_repository import PostgresTaxHandoffSource
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_SOURCE = TypeAdapter(HandoffInput)
_LINK_STATE_SQL = (
    "SELECT l.*,c.change_ref,c.version,c.active,c.reason,c.changed_by,c.changed_at "
    "FROM tax_handoff_evidence_links l LEFT JOIN LATERAL("
    "SELECT change_ref,version,active,reason,changed_by,changed_at "
    "FROM tax_handoff_evidence_link_changes c WHERE c.tenant_id=l.tenant_id "
    "AND c.store_id=l.store_id AND c.link_ref=l.link_ref ORDER BY c.version DESC LIMIT 1"
    ") c ON true "
)
_ORIGINAL_COLUMNS = (
    "tenant_id,store_id,original_ref,filename,content_type,extension,original_sha256,"
    "byte_size,manifest,manifest_sha256,blob_key,created_by,created_at,storage_state,stored_at"
)


def _blob_key(tenant: str, store: str, reference: str, digest: str) -> str:
    return f"{tenant}/stores/{store}/tax-handoff/{reference}/{digest}.zip"


class PostgresTaxHandoffPackets:
    def __init__(
        self,
        connect: Callable[[], Connection],
        *,
        source: PostgresTaxHandoffSource,
        storage: StoragePort | None,
        clock: Callable[[], datetime],
        max_packets: int = DEFAULT_MAX_DOCUMENTS,
        max_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
        max_per_hour: int = DEFAULT_MAX_UPLOADS_PER_HOUR,
    ) -> None:
        self._connect, self._source, self._storage, self._clock = connect, source, storage, clock
        self._max_packets, self._max_bytes, self._max_per_hour = (
            max_packets,
            max_bytes,
            max_per_hour,
        )

    @contextmanager
    def _cursor(
        self, actor: TaxHandoffActor, store_id: str, *, snapshot: bool = False
    ) -> Iterator[Any]:
        with self._connect() as conn:
            if snapshot:
                # 잠금을 얻은 뒤 snapshot을 시작해야 앞선 준비본과 사용량이 보인다.
                conn.autocommit = True
                conn.execute(
                    "SELECT pg_advisory_lock(hashtextextended(%s,0))",
                    (f"tax-handoff:{actor.tenant_id}",),
                )
            try:
                with conn.transaction():
                    if snapshot:
                        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    GucTenantScope(
                        actor.tenant_id, actor_id=actor.actor_id, actor_role=actor.role
                    ).apply(conn)
                    with conn.cursor(row_factory=dict_row) as cur:
                        if actor.role not in {"owner", "hq_admin"} or (
                            actor.store_id is not None and actor.store_id != store_id
                        ):
                            raise PermissionDenied(
                                "tax original packets require the verified owner scope"
                            )
                        identity = ProductIdentity(
                            actor.tenant_id,
                            actor.actor_id,
                            cast(ProductRole, actor.role),
                            actor.store_id,
                        )
                        require_store_in_scope(cur, identity, store_id)
                        require_store_feature(cur, identity, store_id, feature="F05")
                        if not snapshot:
                            cur.execute(
                                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                                (f"tax-handoff:{actor.tenant_id}",),
                            )
                        yield cur
            finally:
                if snapshot:
                    conn.execute(
                        "SELECT pg_advisory_unlock(hashtextextended(%s,0))",
                        (f"tax-handoff:{actor.tenant_id}",),
                    )

    @staticmethod
    def _original_value(row: Any) -> TaxHandoffOriginal:
        if row is None:
            raise KeyError("tax original")
        values = {item.name: row[item.name] for item in fields(TaxHandoffOriginal) if item.init}
        for name in ("tenant_id", "store_id", "original_ref"):
            values[name] = str(values[name])
        value = TaxHandoffOriginal(**values)
        if (
            value.manifest_sha256 != row["manifest_sha256"]
            or value.manifest() != row["manifest"]
            or value.blob_key() != row["blob_key"]
        ):
            raise IllegalTransition("private original differs from its immutable manifest")
        return value

    @staticmethod
    def _original_row(
        cur: Any,
        tenant: str,
        store: str,
        reference: str,
        *,
        update: bool = False,
        body: bool = False,
    ) -> Any:
        cur.execute(
            "SELECT "
            + _ORIGINAL_COLUMNS
            + (",pending_content" if body else "")
            + " FROM tax_handoff_originals WHERE tenant_id=%s AND store_id=%s "
            "AND original_ref=%s " + ("FOR UPDATE" if update else "FOR SHARE"),
            (tenant, store, reference),
        )
        return cur.fetchone()

    @staticmethod
    def _tax_usage(cur: Any, tenant: str) -> Any:
        cur.execute(
            "SELECT count(*) AS count,COALESCE(sum(footprint_bytes),0) AS bytes FROM ("
            "SELECT footprint_bytes FROM tax_handoff_packets WHERE tenant_id=%s UNION ALL "
            "SELECT footprint_bytes FROM tax_handoff_originals WHERE tenant_id=%s) sources",
            (tenant, tenant),
        )
        return cur.fetchone()

    def store_original(
        self, actor: TaxHandoffActor, original: TaxHandoffOriginal, data: bytes
    ) -> TaxHandoffOriginal:
        self._storage_required()
        if (
            (original.tenant_id, original.created_by) != (actor.tenant_id, actor.actor_id)
            or original.storage_state != "pending"
            or not isinstance(data, bytes)
            or hashlib.sha256(data).hexdigest() != original.original_sha256
            or len(data) != original.byte_size
        ):
            raise IllegalTransition("original upload differs from the accepted source")
        with self._cursor(actor, original.store_id, snapshot=True) as cur:
            row = self._original_row(
                cur, actor.tenant_id, original.store_id, original.original_ref, update=True
            )
            if row is None:
                footprint = len(data) + len(
                    json.dumps(original.manifest(), ensure_ascii=False).encode()
                )
                usage = self._tax_usage(cur, actor.tenant_id)
                check_within_quota(
                    TenantCorpusUsage(usage["count"], usage["bytes"]),
                    incoming_bytes=footprint,
                    max_documents=self._max_packets,
                    max_total_bytes=self._max_bytes,
                )
                cur.execute(
                    "INSERT INTO tax_handoff_originals(tenant_id,store_id,original_ref,filename,"
                    "content_type,extension,original_sha256,byte_size,footprint_bytes,manifest,"
                    "manifest_sha256,blob_key,pending_content,storage_state,created_by,created_at) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s)",
                    (
                        original.tenant_id,
                        original.store_id,
                        original.original_ref,
                        original.filename,
                        original.content_type,
                        original.extension,
                        original.original_sha256,
                        original.byte_size,
                        footprint,
                        Jsonb(original.manifest()),
                        original.manifest_sha256,
                        original.blob_key(),
                        data,
                        actor.actor_id,
                        original.created_at,
                    ),
                )
            else:
                current = self._original_value(row)
                if (current.original_sha256, current.byte_size) != (
                    original.original_sha256,
                    len(data),
                ):
                    raise IllegalTransition("original reference already has other bytes")
        # 입력 바이트를 먼저 커밋하므로 저장 중 프로세스가 끝나도 같은 원본으로 재개합니다.
        return self.retry_original(
            actor, store_id=original.store_id, original_ref=original.original_ref
        )

    def get_original(
        self, actor: TaxHandoffActor, *, store_id: str, original_ref: str
    ) -> TaxHandoffOriginal:
        with self._cursor(actor, store_id) as cur:
            return self._original_value(
                self._original_row(cur, actor.tenant_id, store_id, original_ref)
            )

    def retry_original(
        self, actor: TaxHandoffActor, *, store_id: str, original_ref: str
    ) -> TaxHandoffOriginal:
        storage = self._storage_required()
        with self._cursor(actor, store_id) as cur:
            row = self._original_row(cur, actor.tenant_id, store_id, original_ref, update=True)
            value = self._original_value(row)
            if value.storage_state == "ready":
                return value
            cur.execute(
                "SELECT (SELECT count(*) FROM tax_handoff_original_storage_attempts "
                "WHERE tenant_id=%s AND created_at>now()-interval '1 hour')+"
                "(SELECT count(*) FROM tax_handoff_packets WHERE tenant_id=%s "
                "AND created_at>now()-interval '1 hour') AS recent",
                (actor.tenant_id, actor.tenant_id),
            )
            check_within_rate_limit(cur.fetchone()["recent"], max_per_window=self._max_per_hour)
            attempt = str(uuid4())
            cur.execute(
                "INSERT INTO tax_handoff_original_storage_attempts "
                "(tenant_id,store_id,attempt_ref,original_ref,created_by,created_at,outcome) "
                "VALUES(%s,%s,%s,%s,%s,statement_timestamp(),'started')",
                (actor.tenant_id, store_id, attempt, original_ref, actor.actor_id),
            )
        # 시도 기록을 먼저 남기고, 실제 저장 직전에 권한을 다시 잠급니다.
        with self._cursor(actor, store_id) as cur:
            row = self._original_row(
                cur, actor.tenant_id, store_id, original_ref, update=True, body=True
            )
            value = self._original_value(row)
            outcome = "already_ready"
            if value.storage_state == "pending":
                data = bytes(row["pending_content"])
                if (
                    len(data) != value.byte_size
                    or hashlib.sha256(data).hexdigest() != value.original_sha256
                ):
                    raise IllegalTransition("pending original bytes changed")
                try:
                    if not storage.exists(value.blob_key()):
                        try:
                            storage.put(value.blob_key(), data, content_type=value.content_type)
                        except Exception:
                            # 응답만 유실됐을 수 있으므로 같은 키의 실제 바이트를 확인합니다.
                            pass
                    stored = storage.get(value.blob_key())
                    confirmed = isinstance(stored, bytes) and stored == data
                except Exception:
                    confirmed = False
                outcome = "confirmed" if confirmed else "unconfirmed"
                if confirmed:
                    cur.execute(
                        "UPDATE tax_handoff_originals SET storage_state='ready',"
                        "pending_content=NULL,stored_at=clock_timestamp() "
                        "WHERE tenant_id=%s AND store_id=%s AND original_ref=%s",
                        (actor.tenant_id, store_id, original_ref),
                    )
            cur.execute(
                "UPDATE tax_handoff_original_storage_attempts "
                "SET outcome=%s,finished_at=clock_timestamp() "
                "WHERE tenant_id=%s AND store_id=%s AND attempt_ref=%s",
                (outcome, actor.tenant_id, store_id, attempt),
            )
            return self._original_value(
                self._original_row(cur, actor.tenant_id, store_id, original_ref)
            )

    @staticmethod
    def _recipient(
        cur: Any, actor: TaxHandoffActor, store: str, reference: str
    ) -> TaxHandoffRecipient:
        cur.execute(
            "SELECT r.*,v.created_at AS revoked_at FROM tax_handoff_recipients r "
            "LEFT JOIN tax_handoff_recipient_revocations v USING(tenant_id,store_id,recipient_ref) "
            "WHERE r.tenant_id=%s AND r.store_id=%s AND r.recipient_ref=%s FOR SHARE OF r",
            (actor.tenant_id, store, reference),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError("tax recipient")
        return TaxHandoffRecipient(
            str(row["recipient_ref"]),
            str(row["store_id"]),
            row["display_name"],
            row["created_by"],
            row["created_at"],
            row["revoked_at"],
        )

    def save_recipient(
        self, actor: TaxHandoffActor, recipient: TaxHandoffRecipient
    ) -> TaxHandoffRecipient:
        with self._cursor(actor, recipient.store_id) as cur:
            cur.execute(
                "INSERT INTO tax_handoff_recipients "
                "(tenant_id,store_id,recipient_ref,display_name,created_by,"
                "created_at) VALUES(%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT DO NOTHING",
                (
                    actor.tenant_id,
                    recipient.store_id,
                    recipient.recipient_ref,
                    recipient.display_name,
                    actor.actor_id,
                    recipient.created_at,
                ),
            )

            result = self._recipient(cur, actor, recipient.store_id, recipient.recipient_ref)
            if result.display_name != recipient.display_name or result.revoked_at is not None:
                raise IllegalTransition("recipient reference cannot be reassigned or revived")
            return result

    def workspace(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        period_start: date,
        period_end: date,
        observed_at: datetime,
    ) -> TaxHandoffWorkspace:
        with self._cursor(actor, store_id, snapshot=True) as cur:
            try:
                policy = self._policy(cur, actor, store_id, period_start, period_end)
            except KeyError:
                policy = None
            cur.execute(
                "SELECT tenant_id::text,store_id::text,packet_ref::text,recipient_ref::text,"
                "policy_ref::text,period_start,period_end,required_kinds,source_gaps,documents,state,"
                "content_sha256,fingerprint,byte_size,created_at,stored_at,evidence_revision "
                "FROM tax_handoff_packets "
                "WHERE tenant_id=%s AND store_id=%s AND period_start=%s AND period_end=%s "
                "ORDER BY created_at DESC,packet_ref DESC LIMIT %s",
                (actor.tenant_id, store_id, period_start, period_end, self._max_packets + 1),
            )
            packet_rows = cur.fetchall()
            if len(packet_rows) > self._max_packets:
                raise InvalidValue("tax packet list exceeds the configured holding limit")
            references = [row["packet_ref"] for row in packet_rows]
            recipients = [row["recipient_ref"] for row in packet_rows]
            cur.execute(
                "SELECT r.*,v.created_at AS revoked_at FROM tax_handoff_recipients r "
                "LEFT JOIN tax_handoff_recipient_revocations v "
                "USING(tenant_id,store_id,recipient_ref) "
                "WHERE r.tenant_id=%s AND r.store_id=%s AND (v.recipient_ref IS NULL "
                "OR r.recipient_ref=ANY(%s::uuid[])) "
                "ORDER BY r.created_at,r.recipient_ref LIMIT %s",
                (
                    actor.tenant_id,
                    store_id,
                    recipients,
                    DEFAULT_MAX_DOCUMENTS + self._max_packets + 1,
                ),
            )
            recipient_rows = cur.fetchall()
            if len(recipient_rows) > DEFAULT_MAX_DOCUMENTS + self._max_packets:
                raise InvalidValue("tax recipient list exceeds its bounded limit")
            recipient_values = tuple(
                TaxHandoffRecipient(
                    str(row["recipient_ref"]),
                    store_id,
                    row["display_name"],
                    row["created_by"],
                    row["created_at"],
                    row["revoked_at"],
                )
                for row in recipient_rows
            )
            recipient_by_ref = {value.recipient_ref: value for value in recipient_values}
            links = self._links(cur, actor, store_id, period_start, period_end)
            revision = tax_evidence_revision(
                tenant_id=actor.tenant_id,
                store_id=store_id,
                period_start=period_start,
                period_end=period_end,
                links=links,
            )
            cur.execute(
                "SELECT j.track_id::text,j.store_id,j.doc_id,j.uploader_context,j.created_at,"
                "j.content_hash,m.digest FROM okf_ingest_jobs j JOIN document_page_manifests m "
                "USING(tenant_id,track_id) WHERE j.tenant_id=%s AND j.status='processed' "
                "AND j.scope='tenant' AND (j.store_id IS NULL OR j.store_id=%s) AND NOT EXISTS("
                "SELECT 1 FROM document_revision_requests r WHERE r.tenant_id=j.tenant_id "
                "AND r.old_track_id=j.track_id AND r.state='processed' "
                "AND r.old_digest<>r.new_digest) "
                "ORDER BY j.created_at DESC,j.track_id LIMIT %s",
                (actor.tenant_id, store_id, DEFAULT_MAX_DOCUMENTS + 1),
            )
            document_rows = cur.fetchall()
            if len(document_rows) > DEFAULT_MAX_DOCUMENTS:
                raise InvalidValue("tax document choices exceed the corpus holding limit")
            documents = tuple(
                TaxHandoffDocumentChoice(
                    row["track_id"],
                    row["store_id"],
                    row["doc_id"],
                    row["uploader_context"][:300] or "업로드 문서",
                    row["created_at"],
                    row["content_hash"],
                    row["digest"],
                )
                for row in document_rows
            )
            cur.execute(
                "SELECT " + _ORIGINAL_COLUMNS + " FROM tax_handoff_originals WHERE tenant_id=%s "
                "AND store_id=%s ORDER BY created_at DESC,original_ref LIMIT %s",
                (actor.tenant_id, store_id, DEFAULT_MAX_DOCUMENTS + 1),
            )
            original_rows = cur.fetchall()
            if len(original_rows) > DEFAULT_MAX_DOCUMENTS:
                raise InvalidValue("private tax originals exceed the holding limit")
            private_originals = tuple(self._original_value(row) for row in original_rows)
            documents = documents + tuple(
                TaxHandoffDocumentChoice(
                    value.original_ref,
                    value.store_id,
                    f"tax-original:{value.original_ref}",
                    value.filename,
                    value.created_at,
                    value.original_sha256,
                    value.manifest_sha256,
                )
                for value in private_originals
                if value.storage_state == "ready"
            )
            if len(documents) > DEFAULT_MAX_DOCUMENTS:
                raise InvalidValue("tax document choices exceed the combined holding limit")
            documents_by_track = {value.track_id: value for value in documents}
            cur.execute(
                "SELECT track_id::text,store_id,uploader_context,created_at,status "
                "FROM okf_ingest_jobs WHERE tenant_id=%s AND scope='tenant' "
                "AND (store_id IS NULL OR store_id=%s) "
                "AND status NOT IN ('purge_pending','purging') "
                "ORDER BY created_at DESC,track_id LIMIT %s",
                (actor.tenant_id, store_id, DEFAULT_MAX_DOCUMENTS + 1),
            )
            upload_rows = cur.fetchall()
            if len(upload_rows) > DEFAULT_MAX_DOCUMENTS:
                raise InvalidValue("tax upload jobs exceed the corpus holding limit")
            uploads = tuple(
                TaxHandoffUpload(
                    row["track_id"],
                    row["store_id"],
                    row["uploader_context"][:300] or "업로드 문서",
                    row["created_at"],
                    IngestStatus(row["status"]),
                )
                for row in upload_rows
            )
            cur.execute(
                "SELECT DISTINCT ON(packet_ref) * FROM tax_handoff_packet_approvals "
                "WHERE tenant_id=%s AND store_id=%s AND packet_ref=ANY(%s::uuid[]) "
                "ORDER BY packet_ref,approved_at DESC,approval_ref DESC",
                (actor.tenant_id, store_id, references),
            )
            approvals = {
                str(row["packet_ref"]): PacketApproval(
                    str(row["approval_ref"]),
                    row["packet_fingerprint"],
                    row["approver_ref"],
                    row["approved_at"],
                    row["expires_at"],
                )
                for row in cur.fetchall()
            }
            cur.execute(
                "SELECT DISTINCT ON(packet_ref) * FROM tax_handoff_owner_reports "
                "WHERE tenant_id=%s AND store_id=%s AND packet_ref=ANY(%s::uuid[]) "
                "ORDER BY packet_ref,reported_at DESC,report_ref DESC",
                (actor.tenant_id, store_id, references),
            )
            reports = {
                str(row["packet_ref"]): OwnerHandoverReceipt(
                    str(row["report_ref"]),
                    str(row["packet_ref"]),
                    row["packet_fingerprint"],
                    str(row["approval_ref"]),
                    row["owner_ref"],
                    row["handed_over_at"],
                    row["reported_at"],
                )
                for row in cur.fetchall()
            }
            packets = []
            for row in packet_rows:
                restriction: (
                    Literal[
                        "recipient_revoked",
                        "policy_changed",
                        "source_unavailable",
                        "evidence_changed",
                    ]
                    | None
                ) = None
                if recipient_by_ref[row["recipient_ref"]].revoked_at is not None:
                    restriction = "recipient_revoked"
                elif policy is None or policy.policy_ref != row["policy_ref"]:
                    restriction = "policy_changed"
                elif any(
                    (source := documents_by_track.get(item["revision_ref"])) is None
                    or (source.original_sha256, source.manifest_sha256)
                    != (item["original_sha256"], item["manifest_sha256"])
                    for item in row["documents"]
                ):
                    restriction = "source_unavailable"
                if restriction is None:
                    try:
                        self._current_evidence(row, links)
                    except IllegalTransition:
                        restriction = "evidence_changed"
                covered = {kind for item in row["documents"] for kind in item["kind_keys"]}
                packets.append(
                    TaxHandoffSavedPacket(
                        actor.tenant_id,
                        store_id,
                        row["packet_ref"],
                        row["recipient_ref"],
                        row["policy_ref"],
                        row["period_start"],
                        row["period_end"],
                        row["fingerprint"],
                        row["content_sha256"],
                        row["byte_size"],
                        row["created_at"],
                        row["stored_at"],
                        row["state"],
                        tuple(row["required_kinds"]),
                        tuple(kind for kind in row["required_kinds"] if kind not in covered),
                        tuple(row["source_gaps"]),
                        restriction,
                        approvals.get(row["packet_ref"]),
                        reports.get(row["packet_ref"]),
                        row["evidence_revision"],
                    )
                )
            return TaxHandoffWorkspace(
                actor.tenant_id,
                store_id,
                period_start,
                period_end,
                observed_at,
                recipient_values,
                policy,
                documents,
                links,
                tuple(packets),
                revision,
                uploads=uploads,
                originals=private_originals,
            )

    def revoke_recipient(
        self, actor: TaxHandoffActor, *, store_id: str, recipient_ref: str, revoked_at: datetime
    ) -> TaxHandoffRecipient:
        with self._cursor(actor, store_id) as cur:
            self._recipient(cur, actor, store_id, recipient_ref)
            cur.execute(
                "INSERT INTO tax_handoff_recipient_revocations "
                "(tenant_id,store_id,recipient_ref,created_by,created_at) VALUES(%s,%s,%s,%s,%s) "
                "ON CONFLICT DO NOTHING",
                (actor.tenant_id, store_id, recipient_ref, actor.actor_id, revoked_at),
            )
            return self._recipient(cur, actor, store_id, recipient_ref)

    @staticmethod
    def _policy_value(row: Any) -> TaxHandoffEvidencePolicy:
        return TaxHandoffEvidencePolicy(
            str(row["policy_ref"]),
            str(row["store_id"]),
            row["period_start"],
            row["period_end"],
            tuple(row["required_kinds"]),
            row["approval_valid_for_seconds"],
            row["created_by"],
            row["created_at"],
        )

    def save_policy(
        self, actor: TaxHandoffActor, policy: TaxHandoffEvidencePolicy
    ) -> TaxHandoffEvidencePolicy:
        with self._cursor(actor, policy.store_id) as cur:
            cur.execute(
                "INSERT INTO tax_handoff_evidence_policies "
                "(tenant_id,store_id,policy_ref,period_start,period_end,required_kinds,"
                "approval_valid_for_seconds,created_by,created_at) VALUES(%s,%s,"
                "%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT DO NOTHING",
                (
                    actor.tenant_id,
                    policy.store_id,
                    policy.policy_ref,
                    policy.period_start,
                    policy.period_end,
                    list(policy.required_kinds),
                    policy.approval_valid_for_seconds,
                    actor.actor_id,
                    policy.created_at,
                ),
            )
            cur.execute(
                "SELECT * FROM tax_handoff_evidence_policies WHERE tenant_id=%s "
                "AND store_id=%s AND policy_ref=%s",
                (actor.tenant_id, policy.store_id, policy.policy_ref),
            )
            result = self._policy_value(cur.fetchone())
            if (
                result.period_start,
                result.period_end,
                result.required_kinds,
                result.approval_valid_for_seconds,
            ) != (
                policy.period_start,
                policy.period_end,
                policy.required_kinds,
                policy.approval_valid_for_seconds,
            ):
                raise IllegalTransition("evidence policy reference already has another value")
            return result

    def _policy(
        self, cur: Any, actor: TaxHandoffActor, store: str, start: date, end: date
    ) -> TaxHandoffEvidencePolicy:
        cur.execute(
            "SELECT * FROM tax_handoff_evidence_policies WHERE tenant_id=%s AND store_id=%s "
            "AND period_start=%s AND period_end=%s ORDER BY sequence DESC LIMIT 1 FOR SHARE",
            (actor.tenant_id, store, start, end),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError("tax evidence policy")
        return self._policy_value(row)

    def _storage_required(self) -> StoragePort:
        if self._storage is None:
            raise TaxPacketUnavailable()
        return self._storage

    def save_evidence_link(
        self, actor: TaxHandoffActor, link: TaxHandoffEvidenceLink
    ) -> TaxHandoffEvidenceLink:
        with self._cursor(actor, link.store_id) as cur:
            document = self._document(cur, actor, link.store_id, link.track_id)
            private = document["source_kind"] == "private"
            cur.execute(
                "INSERT INTO tax_handoff_document_sources(tenant_id,document_ref,store_id,"
                "legacy_track_id,private_original_ref,created_by,created_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (
                    actor.tenant_id,
                    link.track_id,
                    document["store_id"],
                    None if private else link.track_id,
                    link.track_id if private else None,
                    actor.actor_id,
                    link.created_at,
                ),
            )
            cur.execute(
                "SELECT * FROM tax_handoff_document_sources WHERE tenant_id=%s AND document_ref=%s",
                (actor.tenant_id, link.track_id),
            )
            binding = cur.fetchone()
            if binding is None or (
                str(binding["store_id"]) if binding["store_id"] is not None else None,
                str(binding["private_original_ref"])
                if binding["private_original_ref"] is not None
                else None,
            ) != (document["store_id"], link.track_id if private else None):
                raise IllegalTransition("tax source reference is already bound to another original")
            cur.execute(
                "INSERT INTO tax_handoff_evidence_links "
                "(tenant_id,store_id,link_ref,period_start,period_end,kind_key,"
                "track_id,created_by,created_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (
                    actor.tenant_id,
                    link.store_id,
                    link.link_ref,
                    link.period_start,
                    link.period_end,
                    link.kind_key,
                    link.track_id,
                    actor.actor_id,
                    link.created_at,
                ),
            )
            cur.execute(
                "SELECT * FROM tax_handoff_evidence_links WHERE tenant_id=%s AND "
                "store_id=%s AND link_ref=%s",
                (actor.tenant_id, link.store_id, link.link_ref),
            )
            row = cur.fetchone()
            if row is None or (
                row["period_start"],
                row["period_end"],
                row["kind_key"],
                str(row["track_id"]),
            ) != (link.period_start, link.period_end, link.kind_key, link.track_id):
                raise IllegalTransition("evidence link reference already has another value")
            return self._link(cur, actor, link.store_id, link.link_ref)

    @staticmethod
    def _change_value(row: Any) -> TaxHandoffEvidenceLinkChange:
        return TaxHandoffEvidenceLinkChange(
            str(row["change_ref"]),
            str(row["store_id"]),
            str(row["link_ref"]),
            row["version"],
            row["active"],
            row["reason"],
            row["changed_by"],
            row["changed_at"],
        )

    @classmethod
    def _link_value(cls, row: Any) -> TaxHandoffEvidenceLink:
        return TaxHandoffEvidenceLink(
            str(row["link_ref"]),
            str(row["store_id"]),
            str(row["track_id"]),
            row["kind_key"],
            row["period_start"],
            row["period_end"],
            row["created_by"],
            row["created_at"],
            None if row["change_ref"] is None else cls._change_value(row),
        )

    @classmethod
    def _link(
        cls, cur: Any, actor: TaxHandoffActor, store: str, reference: str
    ) -> TaxHandoffEvidenceLink:
        cur.execute(
            _LINK_STATE_SQL + "WHERE l.tenant_id=%s AND l.store_id=%s AND l.link_ref=%s",
            (actor.tenant_id, store, reference),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError("tax evidence link")
        return cls._link_value(row)

    @classmethod
    def _links(
        cls, cur: Any, actor: TaxHandoffActor, store: str, start: date, end: date
    ) -> tuple[TaxHandoffEvidenceLink, ...]:
        cur.execute(
            _LINK_STATE_SQL + "WHERE l.tenant_id=%s AND l.store_id=%s "
            "AND l.period_start=%s AND l.period_end=%s ORDER BY l.created_at,l.link_ref LIMIT 1001",
            (actor.tenant_id, store, start, end),
        )
        rows = cur.fetchall()
        if len(rows) > 1000:
            raise InvalidValue("tax evidence list exceeds its bounded row limit")
        return tuple(cls._link_value(row) for row in rows)

    def save_evidence_link_change(
        self, actor: TaxHandoffActor, change: TaxHandoffEvidenceLinkChange
    ) -> TaxHandoffEvidenceLinkChange:
        with self._cursor(actor, change.store_id) as cur:
            cur.execute(
                "SELECT * FROM tax_handoff_evidence_link_changes "
                "WHERE tenant_id=%s AND store_id=%s AND change_ref=%s",
                (actor.tenant_id, change.store_id, change.change_ref),
            )
            existing = cur.fetchone()
            if existing is not None:
                result = self._change_value(existing)
                if any(
                    getattr(result, name) != getattr(change, name)
                    for name in ("link_ref", "version", "active", "reason", "changed_by")
                ):
                    raise IllegalTransition("evidence change reference already has another value")
                return result
            current = self._link(cur, actor, change.store_id, change.link_ref)
            apply_evidence_link_change(current, change)
            if change.active:
                self._document(cur, actor, change.store_id, current.track_id)
            cur.execute(
                "INSERT INTO tax_handoff_evidence_link_changes "
                "(tenant_id,store_id,change_ref,link_ref,version,active,reason,"
                "changed_by,changed_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    actor.tenant_id,
                    change.store_id,
                    change.change_ref,
                    change.link_ref,
                    change.version,
                    change.active,
                    change.reason,
                    actor.actor_id,
                    change.changed_at,
                ),
            )
            return change

    @staticmethod
    def _document(cur: Any, actor: TaxHandoffActor, store: str, track: str) -> Any:
        cur.execute(
            "SELECT " + _ORIGINAL_COLUMNS + " FROM tax_handoff_originals "
            "WHERE tenant_id=%s AND original_ref=%s FOR SHARE",
            (actor.tenant_id, track),
        )
        private_row = cur.fetchone()
        if private_row is not None:
            value = PostgresTaxHandoffPackets._original_value(private_row)
            if value.store_id != store or value.storage_state != "ready":
                raise IllegalTransition("private tax original is not ready in this store")
            return {
                "track_id": value.original_ref,
                "doc_id": f"tax-original:{value.original_ref}",
                "store_id": value.store_id,
                "storage_key": value.blob_key(),
                "content_hash": value.original_sha256,
                "digest": value.manifest_sha256,
                "source_kind": "private",
            }
        cur.execute(
            "SELECT j.track_id::text,j.doc_id,j.store_id::text,j.storage_key,"
            "j.content_hash,m.digest,m.manifest "
            "FROM okf_ingest_jobs j JOIN document_page_manifests m USING(tenant_id,track_id) "
            "WHERE j.tenant_id=%s AND j.track_id=%s AND j.status='processed' AND j.scope='tenant' "
            "AND (j.store_id IS NULL OR j.store_id=%s) FOR SHARE OF j",
            (actor.tenant_id, track, store),
        )
        row = cur.fetchone()
        if row is None:
            raise IllegalTransition("tax original is missing, withdrawn, or outside the store")
        try:
            _manifest(row["manifest"], row["digest"])
        except DocumentRevisionConflict as exc:
            raise IllegalTransition("tax original manifest no longer matches") from exc
        cur.execute(
            "SELECT 1 FROM document_revision_requests WHERE tenant_id=%s AND old_track_id=%s "
            "AND state='processed' AND old_digest<>new_digest LIMIT 1",
            (actor.tenant_id, track),
        )
        if cur.fetchone() is not None:
            raise IllegalTransition("tax evidence must select the revised document")
        suffix = PurePosixPath(row["storage_key"]).suffix.lstrip(".")
        expected = storage_key_for(
            tenant_id=actor.tenant_id,
            store_id=row["store_id"],
            content_hash=row["content_hash"],
            extension=suffix,
        )
        if expected != row["storage_key"]:
            raise IllegalTransition("tax original key is outside its verified source")
        row["source_kind"] = "legacy"
        return row

    def _originals(
        self, cur: Any, actor: TaxHandoffActor, store: str, start: date, end: date
    ) -> tuple[tuple[OriginalDocument, ...], list[Any]]:
        links = self._links(cur, actor, store, start, end)
        kinds: dict[str, list[str]] = {}
        for link in links:
            if link.active:
                kinds.setdefault(link.track_id, []).append(link.kind_key)
        documents, recipes = [], []
        for track, labels in kinds.items():
            row = self._document(cur, actor, store, track)
            evidence = DocumentEvidence(
                row["doc_id"], track, row["content_hash"], row["digest"], tuple(sorted(set(labels)))
            )
            content = self._original_bytes(row["storage_key"], row["content_hash"])
            suffix = PurePosixPath(row["storage_key"]).suffix.lstrip(".")
            documents.append(OriginalDocument(evidence, content, suffix))
            recipes.append(
                {
                    "evidence": asdict(evidence),
                    "storage_key": row["storage_key"],
                    "extension": suffix,
                }
            )
        return tuple(documents), recipes

    def _original_bytes(self, key: str, digest: str) -> bytes:
        try:
            content = self._storage_required().get(key)
        except Exception as exc:
            raise TaxPacketUnavailable() from exc
        if not isinstance(content, bytes) or hashlib.sha256(content).hexdigest() != digest:
            raise TaxPacketUnavailable()
        return content

    @staticmethod
    def _row(
        cur: Any, actor: TaxHandoffActor, store: str, reference: str, *, update: bool = False
    ) -> Any:
        cur.execute(
            "SELECT * FROM tax_handoff_packets WHERE tenant_id=%s AND "
            "store_id=%s AND packet_ref=%s " + ("FOR UPDATE" if update else "FOR SHARE"),
            (actor.tenant_id, store, reference),
        )
        return cur.fetchone()

    def _live(self, cur: Any, actor: TaxHandoffActor, row: Any) -> TaxHandoffEvidencePolicy:
        store = str(row["store_id"])
        recipient = self._recipient(cur, actor, store, str(row["recipient_ref"]))
        if recipient.revoked_at is not None:
            raise IllegalTransition("tax recipient was revoked")
        policy = self._policy(cur, actor, store, row["period_start"], row["period_end"])
        if policy.policy_ref != str(row["policy_ref"]):
            raise IllegalTransition("tax evidence policy changed; prepare a new revision")
        self._current_evidence(
            row, self._links(cur, actor, store, row["period_start"], row["period_end"])
        )
        for evidence in row["documents"]:
            current = self._document(cur, actor, store, evidence["revision_ref"])
            if (current["content_hash"], current["digest"]) != (
                evidence["original_sha256"],
                evidence["manifest_sha256"],
            ):
                raise IllegalTransition("tax original or parsed manifest changed")
        return policy

    @staticmethod
    def _current_evidence(row: Any, links: tuple[TaxHandoffEvidenceLink, ...]) -> None:
        assert_evidence_selection_current(
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            period_start=row["period_start"],
            period_end=row["period_end"],
            documents=tuple(
                DocumentEvidence(**(dict(d) | {"kind_keys": tuple(d["kind_keys"])}))
                for d in row["documents"]
            ),
            evidence_revision=row["evidence_revision"],
            links=links,
        )

    @staticmethod
    def _value(row: Any, content: bytes) -> TaxHandoffPacket:
        packet = TaxHandoffPacket(
            str(row["packet_ref"]),
            str(row["tenant_id"]),
            str(row["store_id"]),
            str(row["recipient_ref"]),
            str(row["policy_ref"]),
            row["period_start"],
            row["period_end"],
            content,
            tuple(row["required_kinds"]),
            tuple(
                DocumentEvidence(**(dict(d) | {"kind_keys": tuple(d["kind_keys"])}))
                for d in row["documents"]
            ),
            row["created_at"],
            tuple(row["source_gaps"]),
            row["evidence_revision"],
        )
        if (packet.content_sha256, len(content), packet.fingerprint) != (
            row["content_sha256"],
            row["byte_size"],
            row["fingerprint"],
        ):
            raise TaxPacketUnavailable()
        return packet

    def _read_blob(self, row: Any) -> bytes:
        expected = _blob_key(
            str(row["tenant_id"]),
            str(row["store_id"]),
            str(row["packet_ref"]),
            row["content_sha256"],
        )
        if expected != row["blob_key"]:
            raise TaxPacketUnavailable()
        try:
            content = self._storage_required().get(expected)
        except Exception as exc:
            raise TaxPacketUnavailable() from exc
        if not isinstance(content, bytes):
            raise TaxPacketUnavailable()
        self._value(row, content)
        return content

    def _ensure_blob(self, row: Any, content: bytes) -> None:
        storage = self._storage_required()
        self._value(row, content)
        try:
            if not storage.exists(row["blob_key"]):
                try:
                    storage.put(row["blob_key"], content, content_type="application/zip")
                except Exception:
                    # 응답만 잃었을 수 있으므로 같은 키의 실제 바이트부터 확인한다.
                    self._read_blob(row)
            self._read_blob(row)
        except Exception as exc:
            raise TaxPacketUnavailable("tax_packet_preparation_pending") from exc

    def prepare_packet(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        recipient_ref: str,
        period_start: date,
        period_end: date,
        prepared_at: datetime,
    ) -> TaxHandoffPacket:
        self._storage_required()
        with self._cursor(actor, store_id, snapshot=True) as cur:
            row = self._row(cur, actor, store_id, packet_ref)
            if row is None:
                recipient = self._recipient(cur, actor, store_id, recipient_ref)
                if recipient.revoked_at is not None:
                    raise IllegalTransition("tax recipient was revoked")
                policy = self._policy(cur, actor, store_id, period_start, period_end)
                source = self._source.load_from_cursor(
                    cur, actor, store_id=store_id, period_start=period_start, period_end=period_end
                )
                originals, recipes = self._originals(cur, actor, store_id, period_start, period_end)
                packet = build_packet(
                    source=source,
                    packet_ref=packet_ref,
                    tenant_id=actor.tenant_id,
                    recipient_ref=recipient_ref,
                    policy_ref=policy.policy_ref,
                    required_kinds=policy.required_kinds,
                    documents=originals,
                    now=prepared_at,
                    evidence_revision=tax_evidence_revision(
                        tenant_id=actor.tenant_id,
                        store_id=store_id,
                        period_start=period_start,
                        period_end=period_end,
                        links=self._links(cur, actor, store_id, period_start, period_end),
                    ),
                )
                snapshot = {"handoff": json.loads(_SOURCE.dump_json(source)), "originals": recipes}
                footprint = len(packet.content) + len(
                    json.dumps(snapshot, ensure_ascii=False).encode()
                )
                usage = self._tax_usage(cur, actor.tenant_id)
                cur.execute(
                    "SELECT (SELECT count(*) FROM tax_handoff_packets WHERE tenant_id=%s "
                    "AND created_at>=%s)+(SELECT count(*) "
                    "FROM tax_handoff_original_storage_attempts "
                    "WHERE tenant_id=%s AND created_at>=%s) AS recent",
                    (
                        actor.tenant_id,
                        prepared_at - timedelta(hours=1),
                        actor.tenant_id,
                        prepared_at - timedelta(hours=1),
                    ),
                )
                check_within_rate_limit(cur.fetchone()["recent"], max_per_window=self._max_per_hour)
                check_within_quota(
                    TenantCorpusUsage(usage["count"], usage["bytes"]),
                    incoming_bytes=footprint,
                    max_documents=self._max_packets,
                    max_total_bytes=self._max_bytes,
                )
                cur.execute(
                    "INSERT INTO tax_handoff_packets(tenant_id,store_id,packet_ref,"
                    "recipient_ref,policy_ref,"
                    "period_start,period_end,required_kinds,source_gaps,documents,"
                    "source_snapshot,pending_content,"
                    "state,content_sha256,fingerprint,byte_size,footprint_bytes,"
                    "blob_key,created_by,created_at,evidence_revision) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        actor.tenant_id,
                        store_id,
                        packet_ref,
                        recipient_ref,
                        policy.policy_ref,
                        period_start,
                        period_end,
                        list(packet.required_kinds),
                        list(packet.source_gaps),
                        Jsonb([asdict(d) for d in packet.documents]),
                        Jsonb(snapshot),
                        packet.content,
                        packet.content_sha256,
                        packet.fingerprint,
                        len(packet.content),
                        footprint,
                        _blob_key(actor.tenant_id, store_id, packet_ref, packet.content_sha256),
                        actor.actor_id,
                        prepared_at,
                        packet.evidence_revision,
                    ),
                )
                row = self._row(cur, actor, store_id, packet_ref)
            elif (str(row["recipient_ref"]), row["period_start"], row["period_end"]) != (
                recipient_ref,
                period_start,
                period_end,
            ):
                raise IllegalTransition("tax packet request reference already has another value")
            self._live(cur, actor, row)
        if row["pending_content"] is not None:
            content = bytes(row["pending_content"])
        else:
            try:
                content = self._read_blob(row)
            except TaxPacketUnavailable:
                snapshot = row["source_snapshot"]
                originals = tuple(
                    OriginalDocument(
                        DocumentEvidence(
                            **(r["evidence"] | {"kind_keys": tuple(r["evidence"]["kind_keys"])})
                        ),
                        self._original_bytes(r["storage_key"], r["evidence"]["original_sha256"]),
                        r["extension"],
                    )
                    for r in snapshot["originals"]
                )
                source = _SOURCE.validate_json(json.dumps(snapshot["handoff"]), strict=True)
                content = build_packet(
                    source=source,
                    packet_ref=packet_ref,
                    tenant_id=actor.tenant_id,
                    recipient_ref=recipient_ref,
                    policy_ref=str(row["policy_ref"]),
                    required_kinds=tuple(row["required_kinds"]),
                    documents=originals,
                    now=row["created_at"],
                    evidence_revision=row["evidence_revision"],
                ).content
        self._ensure_blob(row, content)
        with self._cursor(actor, store_id) as cur:
            current = self._row(cur, actor, store_id, packet_ref, update=True)
            self._live(cur, actor, current)
            if current["fingerprint"] != row["fingerprint"]:
                raise IllegalTransition("tax packet changed during storage confirmation")
            if current["state"] == "pending":
                cur.execute(
                    "UPDATE tax_handoff_packets SET state='ready',"
                    "pending_content=NULL,stored_at=%s "
                    "WHERE tenant_id=%s AND store_id=%s AND packet_ref=%s",
                    (self._clock(), actor.tenant_id, store_id, packet_ref),
                )
        return self.get_packet(actor, store_id=store_id, packet_ref=packet_ref)

    def get_packet(
        self, actor: TaxHandoffActor, *, store_id: str, packet_ref: str
    ) -> TaxHandoffPacket:
        with self._cursor(actor, store_id) as cur:
            row = self._row(cur, actor, store_id, packet_ref)
            if row is None:
                raise KeyError("tax packet")
            self._live(cur, actor, row)
            if row["state"] != "ready":
                raise TaxPacketUnavailable("tax_packet_preparation_pending")
            return self._value(row, self._read_blob(row))

    def approve_packet(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        expected_fingerprint: str,
        approved_at: datetime,
    ) -> PacketApproval:
        with self._cursor(actor, store_id) as cur:
            row = self._row(cur, actor, store_id, packet_ref)
            if row is None:
                raise KeyError("tax packet")
            policy = self._live(cur, actor, row)
            if row["state"] != "ready":
                raise TaxPacketUnavailable("tax_packet_preparation_pending")
            packet = self._value(row, self._read_blob(row))
            cur.execute(
                "SELECT * FROM tax_handoff_packet_approvals WHERE tenant_id=%s "
                "AND store_id=%s AND approval_ref=%s",
                (actor.tenant_id, store_id, approval_ref),
            )
            previous = cur.fetchone()
            if previous is not None:
                result = PacketApproval(
                    str(previous["approval_ref"]),
                    previous["packet_fingerprint"],
                    previous["approver_ref"],
                    previous["approved_at"],
                    previous["expires_at"],
                )
                if (
                    str(previous["packet_ref"]),
                    result.packet_fingerprint,
                    result.approver_ref,
                ) != (packet_ref, expected_fingerprint, actor.actor_id):
                    raise IllegalTransition("approval request reference already has another value")
                return result
            result = approve_packet(
                packet,
                approval_ref=approval_ref,
                approver_ref=actor.actor_id,
                expected_fingerprint=expected_fingerprint,
                now=approved_at,
                expires_at=approved_at + timedelta(seconds=policy.approval_valid_for_seconds),
            )
            cur.execute(
                "INSERT INTO tax_handoff_packet_approvals "
                "(tenant_id,store_id,approval_ref,packet_ref,packet_fingerprint,"
                "approver_ref,approved_at,expires_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    actor.tenant_id,
                    store_id,
                    result.approval_ref,
                    packet_ref,
                    result.packet_fingerprint,
                    result.approver_ref,
                    result.approved_at,
                    result.expires_at,
                ),
            )
            return result

    def record_owner_handover(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        report_ref: str,
        expected_fingerprint: str,
        handed_over_at: datetime,
        reported_at: datetime,
    ) -> OwnerHandoverReceipt:
        with self._cursor(actor, store_id) as cur:
            row = self._row(cur, actor, store_id, packet_ref)
            if row is None:
                raise KeyError("tax packet")
            self._live(cur, actor, row)
            packet = self._value(row, self._read_blob(row))
            cur.execute(
                "SELECT * FROM tax_handoff_owner_reports WHERE tenant_id=%s AND "
                "store_id=%s AND report_ref=%s",
                (actor.tenant_id, store_id, report_ref),
            )
            previous = cur.fetchone()
            if previous is not None:
                result = OwnerHandoverReceipt(
                    str(previous["report_ref"]),
                    str(previous["packet_ref"]),
                    previous["packet_fingerprint"],
                    str(previous["approval_ref"]),
                    previous["owner_ref"],
                    previous["handed_over_at"],
                    previous["reported_at"],
                )
                if (
                    result.packet_ref,
                    result.approval_ref,
                    result.packet_fingerprint,
                    result.owner_ref,
                    result.handed_over_at,
                ) != (
                    packet_ref,
                    approval_ref,
                    expected_fingerprint,
                    actor.actor_id,
                    handed_over_at,
                ):
                    raise IllegalTransition("handover request reference already has another value")
                return result
            cur.execute(
                "SELECT * FROM tax_handoff_packet_approvals WHERE tenant_id=%s AND store_id=%s "
                "AND packet_ref=%s AND approval_ref=%s",
                (actor.tenant_id, store_id, packet_ref, approval_ref),
            )
            a = cur.fetchone()
            if a is None:
                raise KeyError("tax packet approval")
            approval = PacketApproval(
                str(a["approval_ref"]),
                a["packet_fingerprint"],
                a["approver_ref"],
                a["approved_at"],
                a["expires_at"],
            )
            result = record_owner_handover(
                packet,
                approval,
                report_ref=report_ref,
                owner_ref=actor.actor_id,
                expected_fingerprint=expected_fingerprint,
                handed_over_at=handed_over_at,
                now=reported_at,
            )
            cur.execute(
                "INSERT INTO tax_handoff_owner_reports "
                "(tenant_id,store_id,report_ref,packet_ref,approval_ref,"
                "packet_fingerprint,owner_ref,handed_over_at,reported_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    actor.tenant_id,
                    store_id,
                    report_ref,
                    packet_ref,
                    approval_ref,
                    expected_fingerprint,
                    actor.actor_id,
                    handed_over_at,
                    reported_at,
                ),
            )
            return result
