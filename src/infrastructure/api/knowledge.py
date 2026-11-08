"""지식 문서 업로드 API (PLAN_32 §3 step1 · Phase 2 · 감사 §11 item 11).

업로드 → 검증 → 저장 → **인입 큐 적재**까지. 실제 파싱·색인은 워커가 소비한다.
내용 판정은 도메인(`domain/services/knowledge_upload_policy`)이, 인가·저장·큐잉은 여기가 한다.

## ⚠️ 계획서의 처방을 그대로 쓰지 않은 곳이 하나 있다

`PLAN_32` §3 step1 은 *"`authorize_tool_for_role(actor.role, "commit")` 로 server-side 강제,
staff 거부"* 라고 적는다. **이 층에서는 그렇게 하면 정확히 반대로 동작한다** — 실측:

    coerce_role("owner")          -> InvalidValue
    coerce_role("hq_admin")       -> InvalidValue
    coerce_role("store_manager")  -> InvalidValue
    coerce_role("staff")          -> Role.STAFF   ← 유일하게 통과하는 것이 막아야 할 역할

`application/rbac.py` 의 `Role` 은 `platform·tenant·store_mgr·staff·agent` 어휘이고, HTTP
신원(`ProductIdentity.role`)은 `owner·hq_admin·store_manager·staff·auditor` 어휘다. 겹치는
토큰이 `staff` 하나뿐이라, 그대로 쓰면 **올려야 할 사람 전원이 500** 이 되고 막아야 할
사람만 곱게 거부된다. 그래서 계획서의 *의도*(store_mgr+ · staff 불가)를 이 층의 어휘로 옮긴다.

🔴 **악성코드 스캔은 아직 없다**(계획서 §3 step1 요구). 스캐너가 이 레포에 없어 없는 것을
있는 척하지 않았다 — 공백은 `test/security/test_knowledge_upload_authz.py` 가 등재한다.
"""

from __future__ import annotations

import base64
import binascii
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import fields
from typing import Any, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import (
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
    RateLimited,
)
from src.domain.interfaces.ports import StoragePort
from src.domain.services.knowledge_quota import (
    DEFAULT_MAX_DOCUMENTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DEFAULT_MAX_UPLOADS_PER_HOUR,
    TenantCorpusUsage,
    check_within_quota,
    check_within_rate_limit,
)
from src.domain.services.knowledge_upload_policy import (
    DEFAULT_MAX_UPLOAD_BYTES,
    AcceptedDocument,
    accept_document,
    document_identity_for,
    storage_key_for,
)
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import active_membership_store_ids, require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.knowledge")

# 🔒 업로드 = **store_mgr+**, staff 거부 (PLAN_32 §4 · v2.1, 사용자 결정 2026-06-24).
#    직원이 매뉴얼을 올릴 수 있으면 그 내용이 곧 에이전트의 근거가 된다 — 권한 계층에서
#    가장 넓은 역할에게 지식 주입 경로를 여는 것과 같다. `auditor` 는 읽기 전용이라 제외.
_UPLOAD_ROLES = frozenset({"owner", "hq_admin", "store_manager"})

# 🔒 상태 조회도 같은 경계로 둔다(fail-closed). 넓히려면 *누가 왜 봐야 하는가* 를 먼저
#    적어라 — 잡 상태는 어떤 문서가 이 테넌트에 올라왔는지를 드러낸다.
_STATUS_ROLES = _UPLOAD_ROLES

# 🔴 **테넌트 전역 문서는 `owner`·`hq_admin` 만** (PLAN_32 §3 step1 · 2026-08-18 정정).
#
#    계획서는 *"다매장 테넌트면 store_mgr 는 **자기 매장(store_scope) 한정** 업로드"* 라고
#    못박는다. 그런데 `storeId` 를 생략하면 `_require_store` 가 **아예 돌지 않아서**, 매장
#    매니저가 테넌트 전역 문서를 올릴 수 있었다 — 그 문서는 그 테넌트 **모든 매장**의
#    에이전트 근거가 된다. 검사를 통과한 것이 아니라 **검사에 도달하지 않은 것**이라,
#    인가 테스트가 전부 통과하는 채로 권한이 새어 나갔다.
#
#    🔒 같은 논리를 파기(`_PURGE_ROLES`)에는 이미 적용해 두고 여기서 놓쳤다 — 범위를 넓히는
#    쪽(전역 쓰기)이 좁히는 쪽(전역 삭제)보다 덜 위험해 보였기 때문이다. 지식 주입은
#    삭제만큼 넓다.
_TENANT_WIDE_UPLOAD_ROLES = frozenset({"owner", "hq_admin"})

# 🔒 **파기는 업로드보다 좁다** — 테넌트 전역 역할만.
#    `KnowledgeIngestionPort.delete(doc_id, scope)` 는 **테넌트로만** 범위를 좁힌다(RLS).
#    매장 필터가 없으므로 A매장 매니저가 B매장 문서를 파기할 수 있게 된다. 넓히려면 포트에
#    매장 범위를 먼저 만들어라 — 그전까지는 좁은 쪽이 옳다(잘못 지운 지식은 되돌릴 수 없다).
_PURGE_ROLES = frozenset({"owner", "hq_admin"})

# 업로드 문서의 provenance 어휘 — 기존 인입 잡과 같은 값을 쓴다(`test_okf_ingest_queue`).
# ⚠️ 문서가 `tenant_admin` 이라는 것이 **추출 엔티티의 신뢰도가 아니다**. 추출물은 D12 에
#    따라 `agent_generated` 로 색인되며 자동 승급은 금지다 — 그 판정은 워커가 소유한다.
_SOURCE_TYPE = "manual"
_TRUST_LEVEL = "tenant_admin"
_REVIEW_STATUS = "approved"
_SENSITIVITY = "internal"

ConnFactory = Callable[[], Connection]


class KnowledgeUploadBody(BaseModel):
    """업로드 요청.

    ⚠️ **multipart 가 아니라 base64 JSON 이다.** `python-multipart` 는 이 레포에 *전이*
    의존으로만 들어와 있고(`pyproject.toml` 미선언), `uv.lock` 은 frozen 이라 CI 가 잠금
    변화를 잡는다. 이 API 의 다른 176개 경로도 전부 JSON 이고 BFF 프록시가 그 모양을
    전제한다 — 여기 하나만 multipart 로 열면 프록시 계층이 갈린다.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    # 매장에 매이지 않은 테넌트 문서도 있다(취업규칙 등) — 그래서 optional 이다.
    store_id: UUID | None = Field(default=None, alias="storeId")
    filename: str = Field(min_length=1, max_length=300)
    content_type: str = Field(alias="contentType", min_length=1, max_length=200)
    content_base64: str = Field(alias="contentBase64", min_length=1)
    # D12 신뢰 grounding — 업로더가 제공하는 문서 맥락. **doc 본문은 여전히 untrusted.**
    uploader_context: str = Field(default="", alias="uploaderContext", max_length=2_000)


class PostgresKnowledgeUploadService:
    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        storage: StoragePort,
        ingestion: Any,
        max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
        max_documents: int = DEFAULT_MAX_DOCUMENTS,
        max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
        max_uploads_per_hour: int = DEFAULT_MAX_UPLOADS_PER_HOUR,
    ) -> None:
        self._connect = conn_factory
        self._storage = storage
        self._ingestion = ingestion
        self._max_bytes = max_bytes
        self._max_documents = max_documents
        self._max_total_bytes = max_total_bytes
        self._max_uploads_per_hour = max_uploads_per_hour

    @staticmethod
    def _require_uploader(identity: ProductIdentity) -> None:
        if identity.role not in _UPLOAD_ROLES:
            raise PermissionDenied("this role may not upload knowledge documents")

    def _scope(self, identity: ProductIdentity) -> GucTenantScope:
        return GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        )

    def _require_store(self, identity: ProductIdentity, store_id: str | None) -> None:
        """전역 업로드도 현재 멤버십을 확인하고 매장 지정 시 범위를 검사합니다.

        🔒 JWT 의 `store_id` 를 믿는 것이 아니라 **멤버십**을 다시 본다.
        """
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if store_id is None:
                    active_membership_store_ids(cur, identity)
                else:
                    require_store_in_scope(cur, identity, store_id, store_lock=None)

    @contextmanager
    def _upload_admission(self, identity: ProductIdentity) -> Iterator[None]:
        """동일 테넌트의 사용량 검사·원본 선택·저장·큐 입력을 직렬화합니다."""
        key = f"knowledge-upload:{UUID(identity.tenant_id)}"
        with self._connect() as conn:
            conn.autocommit = True
            conn.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (key,))
            try:
                yield
            finally:
                conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (key,))

    def _existing_upload(
        self, identity: ProductIdentity, store_id: str | None, content_hash: str
    ) -> tuple[DocumentRef, str, IngestStatus] | None:
        scoped_id = document_identity_for(
            tenant_id=identity.tenant_id, store_id=store_id, content_hash=content_hash
        )
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT tenant_id,scope,doc_id,storage_key,content_type,content_hash,"
                    "source_type,trust_level,review_status,sensitivity,uploader_actor_id,"
                    "uploader_role,store_id,uploader_context,size_bytes,idempotency_key,status "
                    "FROM okf_ingest_jobs WHERE tenant_id=%s AND scope='tenant' "
                    "AND store_id IS NOT DISTINCT FROM %s AND content_hash=%s "
                    "AND doc_id IN (%s,%s) "
                    "ORDER BY (doc_id=%s) DESC,created_at,track_id LIMIT 1",
                    (
                        identity.tenant_id,
                        store_id,
                        content_hash,
                        content_hash,
                        scoped_id,
                        content_hash,
                    ),
                )
                row = cur.fetchone()
        if row is None:
            return None
        values = {field.name: row[field.name] for field in fields(DocumentRef)}
        values["tenant_id"] = str(values["tenant_id"])
        return DocumentRef(**values), str(row["idempotency_key"]), IngestStatus(row["status"])

    def _recent_upload_count(self, identity: ProductIdentity) -> int:
        """최근 1시간 업로드 수 — **append-only 카운터**를 센다.

        🔒 `okf_ingest_jobs` 를 세지 않는 이유: 파기가 그 행을 **지운다**. 지웠다 올리기를
        반복하는 남용이 세는 대상에서 사라지면 그 상한은 무력하다.
        """
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT count(*) AS recent FROM okf_upload_events "
                    "WHERE tenant_id = %s AND created_at > now() - interval '1 hour'",
                    (identity.tenant_id,),
                )
                row = cur.fetchone()
        return int((row or {}).get("recent") or 0)

    def _record_upload_event(self, identity: ProductIdentity) -> None:
        """흐름 카운터 한 줄. **문서 신원은 넣지 않는다**(마이그레이션 0084 주석)."""
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            conn.execute(
                "INSERT INTO okf_upload_events(tenant_id, uploader_actor_id) VALUES (%s, %s)",
                (identity.tenant_id, identity.actor_id),
            )

    def _usage_excluding(
        self, identity: ProductIdentity, idempotency_key: str
    ) -> TenantCorpusUsage:
        """이 테넌트가 지금 들고 있는 양 — **올리려는 문서 자신은 뺀다.**

        🔒 빼지 않으면 상한에 딱 걸친 매장이 **이미 가진 문서를 다시 올릴 때** 거부된다.
        재업로드는 보유량을 늘리지 않으므로 막을 이유가 없다.

        ⚠️ 파기 대기·진행 중인 행도 뺀다 — 곧 사라질 것이 새 업로드를 막으면, 지우고
        올리려는 정상 흐름이 잠긴다.
        """
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT count(*) AS documents, COALESCE(sum(size_bytes), 0) AS total_bytes "
                    "FROM okf_ingest_jobs WHERE tenant_id = %s AND idempotency_key <> %s "
                    "AND status NOT IN ('purge_pending', 'purging')",
                    (identity.tenant_id, idempotency_key),
                )
                row = cur.fetchone() or {"documents": 0, "total_bytes": 0}
        return TenantCorpusUsage(
            documents=int(row["documents"]), total_bytes=int(row["total_bytes"])
        )

    def upload(self, identity: ProductIdentity, body: KnowledgeUploadBody) -> dict[str, Any]:
        """업로드 한 건. 순서가 곧 보증이다 — **인가 → 검증 → 저장 → 큐**.

        🔒 저장을 인가 뒤에 두는 이유: 앞뒤가 바뀌면 거부된 요청도 객체를 남긴다(스토리지
        오염 + 과금). 통합테스트가 거부 시 `storage.objects == {}` 를 단언해 이 순서를 고정한다.
        """
        self._require_uploader(identity)
        try:
            data = base64.b64decode(body.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise InvalidValue("contentBase64 를 디코드할 수 없다") from exc

        accepted = accept_document(
            filename=body.filename,
            data=data,
            content_type=body.content_type,
            max_bytes=self._max_bytes,
        )
        store_id = str(body.store_id) if body.store_id is not None else None
        if store_id is None:
            # 전역 문서 = 모든 매장의 근거. 매장 매니저의 범위를 넘는다(위 주석).
            if identity.role not in _TENANT_WIDE_UPLOAD_ROLES:
                raise PermissionDenied(
                    "매장 매니저는 테넌트 전역 지식 문서를 올릴 수 없다 — storeId 를 지정하라"
                )

        # 대기 중 권한이 바뀌었을 수 있으므로 잠금을 얻은 뒤 현재 멤버십을 확인합니다.
        with self._upload_admission(identity):
            self._require_store(identity, store_id)
            return self._upload_locked(identity, body, store_id, accepted, data)

    def _upload_locked(
        self,
        identity: ProductIdentity,
        body: KnowledgeUploadBody,
        store_id: str | None,
        accepted: AcceptedDocument,
        data: bytes,
    ) -> dict[str, Any]:
        existing = self._existing_upload(identity, store_id, accepted.content_hash)
        doc_id = document_identity_for(
            tenant_id=identity.tenant_id, store_id=store_id, content_hash=accepted.content_hash
        )
        idempotency_key = doc_id if existing is None else existing[1]
        if existing is not None and existing[2] == IngestStatus.PURGING:
            raise IllegalTransition("이 문서는 파기 처리 중이다 — 완료 후 다시 업로드하라")

        # 🔒 상한은 **저장 전에** 본다. 뒤에 두면 거부된 요청도 객체를 남긴다.
        #
        #    흐름(rate)을 재고(보유량)보다 **먼저** 본다 — 몰아붓는 요청은 보유량 집계
        #    질의에 닿기 전에 끊는 편이 싸다.
        check_within_rate_limit(
            self._recent_upload_count(identity), max_per_window=self._max_uploads_per_hour
        )
        check_within_quota(
            self._usage_excluding(identity, idempotency_key),
            incoming_bytes=accepted.size,
            max_documents=self._max_documents,
            max_total_bytes=self._max_total_bytes,
        )
        # 🔒 **검사를 통과한 시점에** 흐름을 기록한다 — 저장·큐 앞이다. 뒤에 두면 저장이
        #    실패한 시도가 카운터에 안 남아, 실패를 반복하는 스크립트가 상한을 우회한다.
        #    반대 오차(안 올라간 건이 세지는 것)는 상한을 **조이는** 쪽이라 안전하다.
        self._record_upload_event(identity)
        key = (
            storage_key_for(
                tenant_id=identity.tenant_id,
                store_id=store_id,
                content_hash=accepted.content_hash,
                extension=accepted.extension,
            )
            if existing is None
            else existing[0].storage_key
        )
        # append-only — 같은 내용이면 덮어쓰지 않는다(내용 주소라 키가 같다).
        if not self._storage.exists(key):
            content_type = accepted.content_type if existing is None else existing[0].content_type
            self._storage.put(key, data, content_type=content_type)

        ref = DocumentRef(
            tenant_id=identity.tenant_id,
            scope="tenant",
            # 새 원본은 매장·전역 범위별로 분리하고 기존 신원은 재사용합니다.
            doc_id=doc_id,
            storage_key=key,
            content_type=accepted.content_type,
            content_hash=accepted.content_hash,
            source_type=_SOURCE_TYPE,
            trust_level=_TRUST_LEVEL,
            review_status=_REVIEW_STATUS,
            sensitivity=_SENSITIVITY,
            uploader_actor_id=identity.actor_id,
            uploader_role=identity.role,
            store_id=store_id,
            uploader_context=body.uploader_context,
            size_bytes=accepted.size,
        )
        if existing is not None:
            ref = existing[0]
        track_id = self._ingestion.enqueue(ref, idempotency_key=idempotency_key)
        return {
            "trackId": track_id,
            "storeId": ref.store_id,
            "docId": ref.doc_id,
            "storageKey": key,
            "contentHash": accepted.content_hash,
            "size": accepted.size,
            "ingestStatus": str(self._ingestion.status(track_id, self._scope(identity))),
        }

    def request_purge(self, identity: ProductIdentity, doc_id: str) -> dict[str, Any]:
        """문서 파기 요청(GDPR·#7) — 행을 `purge_pending` 으로 표시하고 워커가 잇는다.

        🔒 **멱등이고 존재 여부를 알려 주지 않는다.** 없는 `doc_id` 도 202 다 — 여기서
        404 를 주면 이 API 가 *"어떤 문서가 이 테넌트에 있는가"* 를 묻는 도구가 된다.
        파기 요청은 몇 번을 보내도 같은 결과여야 한다.

        ⚠️ 202 는 *"표시했다"* 이지 *"지웠다"* 가 아니다. 실제 KP 인덱스 파기는
        `scripts/workers/run_okf_purge_worker.py` 가 소비하며, 그것이 끝나야 행이 사라진다.
        """
        if identity.role not in _PURGE_ROLES:
            raise PermissionDenied("this role may not purge knowledge documents")
        self._ingestion.delete(doc_id, self._scope(identity))
        return {"docId": doc_id, "purge": "requested"}

    def status(self, identity: ProductIdentity, track_id: str) -> dict[str, Any]:
        if identity.role not in _STATUS_ROLES:
            raise PermissionDenied("this role may not read knowledge ingest status")
        try:
            normalized = str(UUID(track_id))
        except ValueError as exc:
            # 형식이 아닌 값은 조회하지 않는다 — 존재 여부를 되묻게 하지 않는다.
            raise LookupError("unknown track id") from exc
        with self._connect() as conn, conn.transaction():
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT track_id::text,store_id,status FROM okf_ingest_jobs "
                    "WHERE tenant_id=%s AND track_id=%s FOR SHARE",
                    (identity.tenant_id, normalized),
                )
                row = cur.fetchone()
                if row is None:
                    raise LookupError("unknown track id")
                store_id = row["store_id"]
                try:
                    if store_id is None:
                        if identity.role not in _TENANT_WIDE_UPLOAD_ROLES:
                            raise PermissionDenied("tenant-wide job requires a tenant owner")
                        active_membership_store_ids(cur, identity)
                    else:
                        require_store_in_scope(cur, identity, store_id, store_lock=None)
                except PermissionDenied as exc:
                    raise LookupError("unknown track id") from exc
        return {
            "trackId": normalized,
            "storeId": store_id,
            "ingestStatus": str(IngestStatus(row["status"])),
        }


def create_knowledge_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresKnowledgeUploadService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "knowledge identity verification unavailable"
        )

    def configured() -> PostgresKnowledgeUploadService:
        if service is None:
            raise HTTPException(status_code=503, detail="knowledge_upload_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, LookupError):
            # 🔒 남의 테넌트 잡도 여기로 떨어진다(RLS). 존재 여부를 구분해 주지 않는다.
            raise HTTPException(status_code=404, detail="not_found") from exc
        if isinstance(exc, IllegalTransition):
            # 파기 진행 중 재업로드 — 재시도하면 되는 상태이므로 사실을 그대로 말한다.
            raise HTTPException(status_code=409, detail="document_purge_in_progress") from exc
        if isinstance(exc, RateLimited):
            # 🔒 422 로 접지 않는다 — 시간이 지나면 풀리는 유일한 거부다.
            raise HTTPException(status_code=429, detail="knowledge_upload_rate_limited") from exc
        if isinstance(exc, InvalidValue | ValueError):
            raise HTTPException(status_code=422, detail="invalid_knowledge_document") from exc
        raise exc

    @router.post("/v1/knowledge/documents", status_code=201)
    def upload(body: KnowledgeUploadBody, request: Request) -> dict[str, object]:
        try:
            created = configured().upload(identity(request), body)
        except Exception as exc:
            translate(exc)
        return {"status": "created", **created}

    # 🔒 **문서와 잡을 다른 경로에 둔다.** 둘은 다른 식별자다 — 잡은 `trackId`(업로드 1회),
    #    문서는 `docId`(원본 신원). URL이 같으면 동사에 따라 뜻이 바뀌고 클라이언트가
    #    한쪽 id 를 다른 쪽에 넣어도 **경로는 맞고 결과만 틀린다**(가장 찾기 어려운 종류다).
    @router.get("/v1/knowledge/ingest-jobs/{track_id}")
    def read_status(track_id: str, request: Request) -> dict[str, object]:
        try:
            state = configured().status(identity(request), track_id)
        except Exception as exc:
            translate(exc)
        return {"status": "ok", **state}

    @router.delete("/v1/knowledge/documents/{doc_id}", status_code=202)
    def request_purge(doc_id: str, request: Request) -> dict[str, object]:
        """🔒 202 이지 200 이 아니다 — 표시만 했고 파기는 워커가 한다."""
        try:
            accepted = configured().request_purge(identity(request), doc_id)
        except Exception as exc:
            translate(exc)
        return {"status": "accepted", **accepted}

    return router
