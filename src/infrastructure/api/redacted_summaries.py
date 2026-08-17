"""정제 요약 저장소 API (PLAN_50 Phase 1).

사고·고객문의 인입이 요구하는 `redacted:<id>` 참조를 **실제 텍스트와 함께** 만든다.
도메인 규칙은 `src/domain/entities/redacted_summary.py` 가 소유하고, 여기는 인가·저장만 한다.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.redacted_summary import (
    RejectionCode,
    SummaryPurpose,
    normalize_summary_body,
    redacted_summary_ref,
    summary_rejection,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.redacted_summaries")

# 🔒 사고를 **접수**할 수 있는 역할과 같다(`incidents._REPORT_ROLES`). 요약은 인입의
#    한 조각이므로 경계가 갈리면 "요약은 썼는데 사고는 못 낸다"는 상태가 생긴다.
#    `auditor` 는 설계상 읽기 전용이라 제외한다.
_AUTHOR_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})

# 🔒 읽기는 쓰기보다 **넓다** — `auditor` 가 들어온다. 감사자는 사고 경위를 확인해야 하고
#    그것이 이 저장소가 존재하는 이유(*"사고가 무엇인지 아무도 모른다"* 를 없애는 것)와
#    같은 방향이다. 쓰기에서 감사자를 뺀 것은 읽기 전용 역할이라서다.
_READER_ROLES = _AUTHOR_ROLES | {"auditor"}

# ⚠️ 잠정값이다. 보존기한은 개발 결정사항이 아니다(`PLAN_25` W0.4 개인정보 입력).
#    무한 보존만은 피해야 하므로 유한한 기본값을 두고, 확정되면 여기 하나만 바꾼다.
_RETENTION = timedelta(days=365)

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]


class RedactedSummaryBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    purpose: SummaryPurpose
    # 🔒 여기서는 길이만 거칠게 막는다. 실제 판정(PII·시크릿·바이트 한도)은 도메인이
    #    한다 — pydantic 에 규칙을 복제하면 두 곳이 서로 다르게 낡는다.
    body: str = Field(min_length=1, max_length=2_000)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=8, max_length=200)


class RedactedSummaryRejected(InvalidValue):
    """도메인 규칙이 본문을 거부했다 — 사유 코드를 표면까지 전달한다."""

    def __init__(self, code: RejectionCode) -> None:
        super().__init__(f"redacted summary rejected: {code.value}")
        self.code = code


class PostgresRedactedSummaryService:
    def __init__(self, conn_factory: ConnFactory, *, clock: Clock | None = None) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _require_author(identity: ProductIdentity) -> None:
        if identity.role not in _AUTHOR_ROLES:
            raise PermissionDenied("this role may not author a redacted summary")

    @staticmethod
    def _require_store(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        # 🔒 직원은 자기 매장 밖으로 못 나간다. JWT 의 `store_id` 를 신뢰하는 것이 아니라
        #    **멤버십**을 다시 본다 — `require_store_in_scope` 가 그 일을 한다.
        if identity.role == "staff" and identity.store_id != store_id:
            raise PermissionDenied("staff requests must remain in the verified store scope")
        require_store_in_scope(cur, identity, store_id)

    def record(self, identity: ProductIdentity, body: RedactedSummaryBody) -> dict[str, Any]:
        self._require_author(identity)
        reason = summary_rejection(body.body)
        if reason is not None:
            # 🔒 **저장 전에 거부한다.** DB 왕복 뒤에 거부하면 그 사이 로그·트레이스에
            #    원문이 남을 수 있다.
            raise RedactedSummaryRejected(reason)
        text = normalize_summary_body(body.body)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        store_id = str(body.store_id)
        now = self._clock()
        scope = GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO redacted_summaries("
                    "id,tenant_id,store_id,purpose,body,body_sha256,author_id,author_role,"
                    "idempotency_key,created_at,retention_until) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING "
                    "RETURNING id,body_sha256",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        body.purpose.value,
                        text,
                        digest,
                        identity.actor_id,
                        identity.role,
                        body.idempotency_key,
                        now,
                        now + _RETENTION,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    # 재시도다. 같은 키로 **다른 요청**을 보내는 것은 사고이므로 막는다 —
                    # 통과시키면 먼저 저장된 요약을 가리키는 참조가 조용히 다른 뜻이 된다.
                    #
                    # 🔒 **본문 해시만 비교하면 부족하다.** 멱등키는 테넌트 안에서만
                    #    유일하므로, 같은 사람이 두 매장에 같은 문장("물이 샙니다")을
                    #    같은 키로 올리면 두 번째 사고가 **첫 매장의 요약**을 가리키게 된다.
                    #    RLS 는 테넌트만 보므로 이것을 잡지 못한다 — 매장과 용도까지 건다.
                    cur.execute(
                        "SELECT id,body_sha256,store_id::text AS store_id,purpose "
                        "FROM redacted_summaries WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, body.idempotency_key),
                    )
                    row = cur.fetchone()
                    if (
                        row is None
                        or str(row["body_sha256"]) != digest
                        or str(row["store_id"]) != store_id
                        or str(row["purpose"]) != body.purpose.value
                    ):
                        raise InvalidValue("idempotency key was reused for a different request")
                summary_id = str(row["id"])
        return {"id": summary_id, "ref": redacted_summary_ref(summary_id)}

    def read(self, identity: ProductIdentity, summary_id: str) -> dict[str, Any]:
        """요약 한 건 — **없으면 `resolved: False`, 404 가 아니다** (PLAN_50 D-4).

        🔴 **404 를 주지 않는 것이 이 엔드포인트의 핵심 계약이다.** 에이전트 경로가 만드는
        참조는 전부 dangling 이다 — `incidents.py:607` 이 `redacted:{dedupe_key}` 를
        만드는데 그 값은 UUID 가 아니라 애초에 이 저장소를 가리키지 못한다. 없는 참조를
        404 로 주면 화면이 그것을 실패로 그리고, **정상 사고가 통째로 고장으로 보인다.**
        "요약이 아직 없다" 는 사고의 **정상 상태**다.

        🔒 그래서 역할 검사를 **먼저** 한다. 없는 id 에도 200 을 주는 계약이라, 인가를 뒤에
        두면 존재 여부가 `resolved` 값으로 새어 나간다.
        """
        if identity.role not in _READER_ROLES:
            raise PermissionDenied("this role may not read redacted summaries")
        scope = GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # 🔒 UUID 가 아니면 **조회하지 않고** 미해결로 답한다. 에이전트가 만든
                #    `redacted:{dedupe_key}` 가 정확히 이 모양이라, 여기서 422 를 내면
                #    그 사고들이 전부 오류로 보인다.
                try:
                    normalized = str(UUID(summary_id))
                except ValueError:
                    return {"resolved": False, "id": summary_id}
                cur.execute(
                    "SELECT id::text AS id, store_id::text AS store_id, purpose, body, "
                    "author_role, created_at FROM redacted_summaries "
                    "WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, normalized),
                )
                row = cur.fetchone()
                if row is None:
                    # 남의 테넌트 요약도 여기로 떨어진다(RLS + `tenant_id` 조건). 존재
                    # 여부를 구분해 주지 않는 것이 옳다.
                    return {"resolved": False, "id": summary_id}
                # 🔒 **매장 범위를 다시 본다.** 테넌트가 같아도 남의 매장 사고의 요약을
                #    읽으면 안 된다. id 를 어떻게 알아냈든 여기서 막힌다.
                self._require_store(cur, identity, str(row["store_id"]))
                return {
                    "resolved": True,
                    "id": str(row["id"]),
                    "storeId": str(row["store_id"]),
                    "purpose": str(row["purpose"]),
                    "body": str(row["body"]),
                    "authorRole": str(row["author_role"]),
                    "createdAt": row["created_at"],
                }


def create_redacted_summary_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresRedactedSummaryService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "redacted summary identity verification unavailable",
        )

    def configured() -> PostgresRedactedSummaryService:
        if service is None:
            raise HTTPException(status_code=503, detail="redacted_summary_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, RedactedSummaryRejected):
            # 🔒 사유 **코드**만 내보낸다. 원문을 되돌려 주면 거부한 내용이 오류 응답과
            #    로그를 타고 다시 밖으로 나간다 — 거부한 의미가 없어진다.
            raise HTTPException(
                status_code=422, detail={"code": "summary_rejected", "reason": exc.code.value}
            ) from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_redacted_summary") from exc
        raise exc

    @router.post("/v1/redacted-summaries", status_code=201)
    def record(body: RedactedSummaryBody, request: Request) -> dict[str, object]:
        try:
            created = configured().record(identity(request), body)
        except Exception as exc:
            translate(exc)
        return {"status": "created", **created}

    @router.get("/v1/redacted-summaries/{summary_id}")
    def read(summary_id: str, request: Request) -> dict[str, object]:
        """🔒 **없는 요약도 200 이다** (`resolved: false`). 위 `read` 의 docstring 참조 —
        404 로 주면 에이전트가 만든 정상 사고가 전부 고장으로 보인다.
        """
        try:
            summary = configured().read(identity(request), summary_id)
        except Exception as exc:
            translate(exc)
        return {"status": "ok", **summary}

    return router
