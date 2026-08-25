"""대화 표면 HTTP (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2 §15).

🔒 **읽기 전용이다.** `POST` 인 것은 질문을 본문으로 받기 위해서지 무언가를 바꾸기
   때문이 아니다 — 이 라우터가 닿는 포트에는 쓰기 메서드가 하나도 없다.

🔒 **범위는 서버가 정한다.** 요청 본문에 `store_ids` 를 받지 않는다. 받으면 그것이
   그대로 조회 범위가 되는 통로가 되고, 인가 판정이 두 곳(멤버십 · 요청 본문)이 된다.
   매장 지정은 **질문 문장 안의 이름**으로만 들어오고 분류기가 id 로 푼다.

🔴 **영업일은 서울 날짜다.** UTC 로 재면 KST 00~09 시에 하루가 밀리고, 그 9시간만
   틀리므로 낮에 확인하면 영원히 정상으로 보인다(`timezone-boundary-defects`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal, NoReturn

from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.assistant import Evidence, QueryAnswer
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.assistant.keyword_classifier import KeywordIntentClassifier
from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader

_log = logging.getLogger("storeos.api.assistant")
ConnFactory = Callable[[], Connection]

#: 질문 길이 상한. 🔒 출처는 API 가 아니라 **우리**다 — 점주의 한 문장은 이보다 길지
#:    않고, 상한이 없으면 프롬프트를 통째로 실어 보내는 통로가 된다(`whose-limit-is-this`).
MAX_QUESTION_CHARS = 300


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ConversationBody(_Model):
    """🔒 `storeIds` 가 **없다**. 범위는 멤버십에서만 나온다."""

    message: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    screenContext: str | None = Field(default=None, max_length=120)


class EvidenceColumnDTO(BaseModel):
    label: str
    numeric: bool


class EvidenceTableDTO(BaseModel):
    columns: list[EvidenceColumnDTO]
    rows: list[list[str]]
    highlightRow: int | None


class EvidenceLinkDTO(BaseModel):
    label: str
    href: str


class EvidenceDTO(BaseModel):
    kind: Literal["rows", "computation"]
    summary: str
    method: str | None
    table: EvidenceTableDTO | None
    links: list[EvidenceLinkDTO]


class ConversationDTO(BaseModel):
    """🔒 `kind` 가 본체다 — 화면이 네 유형을 **다르게** 그린다(SPEC v2 §5)."""

    kind: Literal["answer", "proposal", "refusal", "unknown"]
    text: str
    evidence: EvidenceDTO | None
    approvalRequestId: str | None
    refusalReason: str | None


def _evidence_dto(evidence: Evidence | None) -> EvidenceDTO | None:
    if evidence is None:
        return None
    table = evidence.table
    return EvidenceDTO(
        kind=evidence.kind.value,
        summary=evidence.summary,
        method=evidence.method,
        table=(
            None
            if table is None
            else EvidenceTableDTO(
                columns=[
                    EvidenceColumnDTO(label=c.label, numeric=c.numeric) for c in table.columns
                ],
                rows=[list(row) for row in table.rows],
                highlightRow=table.highlight_row,
            )
        ),
        links=[EvidenceLinkDTO(label=link.label, href=link.href) for link in evidence.links],
    )


def _dto(answer: QueryAnswer) -> ConversationDTO:
    return ConversationDTO(
        kind=answer.kind.value,
        text=answer.text,
        evidence=_evidence_dto(answer.evidence),
        approvalRequestId=answer.approval_request_id,
        refusalReason=None if answer.refusal_reason is None else answer.refusal_reason.value,
    )


class AssistantService:
    """조립 지점 — 요청마다 신원에 묶인 리더를 만든다."""

    def __init__(
        self, conn_factory: ConnFactory, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(KST))
        self._classifier = KeywordIntentClassifier()

    def answer(self, identity: ProductIdentity, body: ConversationBody) -> ConversationDTO:
        reader = PostgresStoreQueryReader(self._connect, identity)
        use_case = AnswerStoreQueryUseCase(reader=reader, classifier=self._classifier)
        return _dto(
            use_case.execute(
                question=body.message,
                scope=reader.resolve_scope(),
                # 🔴 서울 날짜. `astimezone` 을 빼면 UTC 자정~09시가 전날이 된다.
                business_date=self._clock().astimezone(KST).date(),
            )
        )


def create_assistant_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: AssistantService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/assistant")

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "assistant identity verification unavailable"
        )

    def configured() -> AssistantService:
        if service is None:
            raise HTTPException(status_code=503, detail="assistant_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_question") from exc
        raise exc

    @router.post("/conversations", response_model=ConversationDTO)
    def ask(body: ConversationBody, request: Request) -> Any:
        try:
            return configured().answer(identity(request), body)
        except Exception as exc:
            translate(exc)

    return router
