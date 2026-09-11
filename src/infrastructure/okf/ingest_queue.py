"""KnowledgeIngestionPort 호스트 구현 — 인입 잡 큐(okf_ingest_jobs) (PLAN_32 §2.1·§3).

enqueue는 인입 잡을 적재하고 track_id를 반환한다(실제 파싱·LightRAG ainsert는 워커 컨테이너가 소비).
테넌트 격리는 RLS(GucTenantScope의 app.tenant_id GUC) + workspace fail-closed(D3). 멱등=
UNIQUE(tenant_id, idempotency_key) — 같은 키 재호출 시 기존 track_id 반환. raganything 의존 0.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from src.domain.errors import IllegalTransition
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Any]

_INSERT_COLS = (
    "track_id",
    "tenant_id",
    "doc_id",
    "workspace",
    "scope",
    "storage_key",
    "content_type",
    "content_hash",
    "source_type",
    "trust_level",
    "review_status",
    "sensitivity",
    "uploader_actor_id",
    "uploader_role",
    "store_id",
    "uploader_context",
    "idempotency_key",
    "size_bytes",
)


def workspace_for(ref: DocumentRef) -> str:
    """LightRAG workspace 도출 — global=law_common, tenant=tenant_{id}. 빈 테넌트=거부(D3)."""
    if ref.scope == "global":
        return "law_common"
    if not ref.tenant_id:
        raise ValueError(
            "tenant_id 없는 tenant scope 인입 거부 — cross-tenant 위험(fail-closed, D3)"
        )
    return f"tenant_{ref.tenant_id.replace('-', '_')}"


class PostgresKnowledgeIngestion:
    """KnowledgeIngestionPort 구현 — okf_ingest_jobs 큐(State Plane, RLS)."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def enqueue(self, ref: DocumentRef, *, idempotency_key: str) -> str:
        """인입 잡 적재(pending). 같은 (tenant, idempotency_key)면 기존 track_id 반환(멱등)."""
        if ref.scope == "global":
            raise ValueError("global OKF ingest requires explicit platform-admin path")
        if not ref.tenant_id:
            raise ValueError("tenant_id required for tenant OKF ingest")
        workspace = workspace_for(ref)
        track_id = str(uuid4())
        values = (
            track_id,
            ref.tenant_id,
            ref.doc_id,
            workspace,
            ref.scope,
            ref.storage_key,
            ref.content_type,
            ref.content_hash,
            ref.source_type,
            ref.trust_level,
            ref.review_status,
            ref.sensitivity,
            ref.uploader_actor_id,
            ref.uploader_role,
            ref.store_id,
            ref.uploader_context,
            idempotency_key,
            ref.size_bytes,
        )
        placeholders = ", ".join(["%s"] * len(_INSERT_COLS))
        stmt = (
            f"INSERT INTO okf_ingest_jobs ({', '.join(_INSERT_COLS)}) VALUES ({placeholders}) "
            "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING track_id"
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(ref.tenant_id).apply(conn)
            row = conn.execute(stmt, values).fetchone()
            if row is not None:
                return str(row[0])
            # 멱등 충돌 — 🔴 **상태를 보고 갈린다**(2026-08-18).
            #
            # 예전에는 상태를 보지 않고 기존 track_id 를 그대로 돌려줬다. 그 잡이
            # `purge_pending` 이면 사용자는 201 을 받고 "다시 올렸다" 고 믿는데, 파기
            # 워커가 그 행을 집어 가 **방금 올린 문서를 지운다.** 업로드와 파기는 각자
            # 옳았고 사이가 비어 있었다.
            #
            # 🔒 되살리기는 **원자적 UPDATE 한 방**이다. SELECT 로 상태를 보고 나서
            # UPDATE 하면 그 사이에 워커가 claim 할 수 있다.
            revived = conn.execute(
                "UPDATE okf_ingest_jobs SET status = 'pending', attempts = 0, error = NULL, "
                "lease_owner = NULL, lease_expires_at = NULL, updated_at = now() "
                "WHERE tenant_id = %s AND idempotency_key = %s AND status = 'purge_pending' "
                "RETURNING track_id",
                (ref.tenant_id, idempotency_key),
            ).fetchone()
            if revived is not None:
                return str(revived[0])
            existing = conn.execute(
                "SELECT track_id, status FROM okf_ingest_jobs "
                "WHERE tenant_id = %s AND idempotency_key = %s",
                (ref.tenant_id, idempotency_key),
            ).fetchone()
            if existing is not None and str(existing[1]) == "purging":
                # ⚠️ 워커가 이미 KP 인덱스를 지우는 중이다. 여기서 되살리면 파기가 끝난 뒤
                #    `finish_purge` 가 행을 지워 업로드가 통째로 사라진다. 되살리지 말고
                #    사실을 말한다 — 사용자는 잠시 뒤 다시 올리면 된다.
                raise IllegalTransition("이 문서는 파기 처리 중이다 — 완료 후 다시 업로드하라")
            return str(existing[0])

    def status(self, track_id: str, scope: Any) -> IngestStatus:
        """잡 상태 조회(테넌트 격리). 타 테넌트/미존재는 LookupError."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(
                "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
            ).fetchone()
        if row is None:
            raise LookupError(f"인입 잡 없음(또는 타 테넌트): {track_id}")
        return IngestStatus(row[0])

    def delete(self, doc_id: str, scope: Any) -> None:
        """문서 파기 신호(GDPR/파기, #7) — purge_pending 마킹(테넌트 격리, 멱등).

        행을 즉시 지우면 워커가 KP측 인덱스 파기 대상을 잃는다. 워커가
        claim_pending_purge_job → purge_doc_index_job(adelete_by_doc_id) →
        finish_purge(행 제거) 순으로 full lifecycle을 완결한다.
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "UPDATE okf_ingest_jobs SET status = 'purge_pending', attempts = 0, "
                "governance_purge_request_id=NULL, purge_admission_id=NULL, "
                "error = NULL, lease_owner = NULL, lease_expires_at = NULL, "
                "updated_at = now() WHERE doc_id = %s AND status <> 'purging'",
                (doc_id,),
            )

    def reindex(self, doc_id: str, scope: Any) -> str:
        """개정/재색인(#7·#17) — 기존 잡을 pending으로 되돌려 워커가 재처리. track_id 반환."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(
                "UPDATE okf_ingest_jobs SET status = 'pending', attempts = 0, error = NULL, "
                "lease_owner = NULL, lease_expires_at = NULL, updated_at = now() "
                "WHERE doc_id = %s RETURNING track_id",
                (doc_id,),
            ).fetchone()
        if row is None:
            raise LookupError(f"재색인 대상 잡 없음(또는 타 테넌트): {doc_id}")
        return str(row[0])
