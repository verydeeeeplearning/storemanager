"""불변 세무 자료 준비본과 점주 전달 보고 API."""

from __future__ import annotations

import base64
import binascii
import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StrictInt

from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied, RateLimited
from src.domain.interfaces.ports import TaxHandoffActor
from src.domain.value_objects.knowledge import IngestStatus
from src.domain.value_objects.tax_handoff_packet import TaxHandoffPacket, TaxPacketUnavailable
from src.domain.value_objects.tax_original import TaxHandoffOriginal
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.tax_handoff_packets")
Fingerprint = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaxPacketPreparationBody(_Model):
    store_id: UUID
    packet_ref: UUID
    recipient_ref: UUID
    period_start: date
    period_end: date


class TaxRecipientBody(_Model):
    store_id: UUID
    recipient_ref: UUID
    display_name: Annotated[str, Field(min_length=1, max_length=200)]


class TaxEvidenceLinkBody(_Model):
    store_id: UUID
    link_ref: UUID
    track_id: UUID
    kind_key: Annotated[str, Field(min_length=1, max_length=64)]
    period_start: date
    period_end: date


class TaxEvidenceLinkChangeBody(_Model):
    store_id: UUID
    change_ref: UUID
    expected_version: Annotated[StrictInt, Field(ge=0, lt=2_147_483_647)]
    active: StrictBool
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class TaxEvidenceLinkChangeDTO(_Model):
    change_ref: str
    store_id: str
    link_ref: str
    version: int
    active: bool
    reason: str
    changed_by: str
    changed_at: datetime


class TaxEvidenceLinkDTO(_Model):
    store_id: str
    link_ref: str
    track_id: str
    kind_key: str
    period_start: date
    period_end: date
    created_by: str
    created_at: datetime
    latest_change: TaxEvidenceLinkChangeDTO | None = None


class TaxPolicyBody(_Model):
    store_id: UUID
    policy_ref: UUID
    period_start: date
    period_end: date
    required_kinds: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=64)]], Field(max_length=128)
    ]
    approval_valid_for_seconds: Annotated[StrictInt, Field(ge=60, le=604800)]


class TaxRecipientDTO(_Model):
    store_id: str
    recipient_ref: str
    display_name: str
    created_by: str
    created_at: datetime
    revoked_at: datetime | None


class TaxPolicyDTO(_Model):
    policy_ref: str
    store_id: str
    period_start: date
    period_end: date
    required_kinds: list[str]
    approval_valid_for_seconds: int
    created_by: str
    created_at: datetime


class TaxPacketApprovalBody(_Model):
    store_id: UUID
    approval_ref: UUID
    expected_fingerprint: Fingerprint


class TaxPacketOwnerHandoverBody(_Model):
    store_id: UUID
    approval_ref: UUID
    report_ref: UUID
    expected_fingerprint: Fingerprint
    handed_over_at: AwareDatetime


class TaxPacketDocumentDTO(_Model):
    document_ref: str
    revision_ref: str
    original_sha256: str
    manifest_sha256: str
    kind_keys: list[str]


class TaxPacketDTO(_Model):
    packet_ref: str
    store_id: str
    recipient_ref: str
    policy_ref: str
    period_start: date
    period_end: date
    prepared_at: datetime
    fingerprint: str
    content_sha256: str
    byte_size: int
    required_kinds: list[str]
    missing_kinds: list[str]
    source_gaps: list[str]
    documents: list[TaxPacketDocumentDTO]
    evidence_revision: str | None = None
    recipient_acknowledged: Literal[False] = False
    professional_review_done: Literal[False] = False
    external_effect_count: Literal[0] = 0


class TaxPacketApprovalDTO(_Model):
    approval_ref: str
    packet_fingerprint: str
    approver_ref: str
    approved_at: datetime
    expires_at: datetime


class TaxPacketOwnerHandoverDTO(_Model):
    report_ref: str
    packet_ref: str
    packet_fingerprint: str
    approval_ref: str
    owner_ref: str
    handed_over_at: datetime
    reported_at: datetime
    provider_receipt: Literal[False] = False
    recipient_acknowledged: Literal[False] = False
    professional_review_done: Literal[False] = False
    external_effect_count: Literal[0] = 0


class TaxDocumentChoiceDTO(_Model):
    track_id: str
    store_id: str | None
    document_ref: str
    title: str
    uploaded_at: datetime
    original_sha256: str
    manifest_sha256: str


class TaxSavedPacketDTO(_Model):
    store_id: str
    packet_ref: str
    recipient_ref: str
    policy_ref: str
    period_start: date
    period_end: date
    fingerprint: str
    content_sha256: str
    byte_size: int
    prepared_at: datetime
    stored_at: datetime | None
    storage_state: Literal["pending", "ready"]
    required_kinds: list[str]
    missing_kinds: list[str]
    source_gaps: list[str]
    restriction: (
        Literal["recipient_revoked", "policy_changed", "source_unavailable", "evidence_changed"]
        | None
    )
    latest_approval: TaxPacketApprovalDTO | None
    latest_owner_report: TaxPacketOwnerHandoverDTO | None
    evidence_revision: str | None = None


class TaxUploadDTO(_Model):
    track_id: str
    store_id: str | None
    title: str
    uploaded_at: datetime
    ingest_status: IngestStatus


class TaxOriginalBody(_Model):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    store_id: UUID = Field(alias="storeId")
    filename: Annotated[str, Field(min_length=1, max_length=300)]
    content_type: Annotated[str, Field(min_length=1, max_length=200)] = Field(alias="contentType")
    content_base64: Annotated[str, Field(min_length=1, max_length=28 * 1024 * 1024)] = Field(
        alias="contentBase64"
    )
    uploader_context: Annotated[str, Field(max_length=2000)] = Field(
        default="", alias="uploaderContext"
    )


class TaxOriginalRetryBody(_Model):
    store_id: UUID


class TaxOriginalDTO(_Model):
    original_ref: str
    store_id: str
    filename: str
    content_type: str
    original_sha256: str
    byte_size: int
    manifest_sha256: str
    created_at: datetime
    stored_at: datetime | None
    storage_state: Literal["pending", "ready"]


def _original_dto(original: TaxHandoffOriginal) -> TaxOriginalDTO:
    payload = asdict(original)
    for name in ("tenant_id", "created_by", "extension"):
        del payload[name]
    return TaxOriginalDTO.model_validate(payload)


class TaxWorkspaceDTO(_Model):
    store_id: str
    period_start: date
    period_end: date
    observed_at: datetime
    recipients: list[TaxRecipientDTO]
    policy: TaxPolicyDTO | None
    documents: list[TaxDocumentChoiceDTO]
    links: list[TaxEvidenceLinkDTO]
    packets: list[TaxSavedPacketDTO]
    evidence_revision: str | None = None
    uploads: list[TaxUploadDTO] = Field(default_factory=list)
    originals: list[TaxOriginalDTO] = Field(default_factory=list)


def _packet_dto(packet: TaxHandoffPacket) -> TaxPacketDTO:
    return TaxPacketDTO(
        packet_ref=packet.packet_ref,
        store_id=packet.store_id,
        recipient_ref=packet.recipient_ref,
        policy_ref=packet.policy_ref,
        period_start=packet.period_start,
        period_end=packet.period_end,
        prepared_at=packet.prepared_at,
        fingerprint=packet.fingerprint,
        content_sha256=packet.content_sha256,
        evidence_revision=packet.evidence_revision,
        byte_size=len(packet.content),
        required_kinds=list(packet.required_kinds),
        missing_kinds=list(packet.missing_kinds),
        source_gaps=list(packet.source_gaps),
        documents=[TaxPacketDocumentDTO.model_validate(asdict(item)) for item in packet.documents],
    )


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def create_tax_handoff_packet_router(
    *, identity_resolver: IdentityResolver | None, service: TaxHandoffPacketService | None
) -> APIRouter:
    router = APIRouter(dependencies=[Depends(_no_store)])

    def actor(request: Request) -> TaxHandoffActor:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "tax packet identity verification unavailable"
        )
        return TaxHandoffActor(
            identity.tenant_id, identity.actor_id, identity.role, identity.store_id
        )

    def configured() -> TaxHandoffPacketService:
        if service is None:
            raise HTTPException(status_code=503, detail="tax_packet_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, RateLimited):
            raise HTTPException(status_code=429, detail="tax_packet_rate_limited") from exc
        if isinstance(exc, TaxPacketUnavailable):
            raise HTTPException(status_code=503, detail=exc.code) from exc
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, IllegalTransition):
            raise HTTPException(status_code=409, detail="tax_packet_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_tax_packet") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="tax_packet_not_found") from exc
        raise exc

    @router.post(
        "/v1/finance/tax-handoff/originals", response_model=TaxOriginalDTO, status_code=201
    )
    def upload_original(request: Request, body: TaxOriginalBody) -> TaxOriginalDTO:
        try:
            try:
                data = base64.b64decode(body.content_base64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise InvalidValue("tax original base64 is invalid") from exc
            original = configured().upload_original(
                actor(request),
                store_id=str(body.store_id),
                filename=body.filename,
                content_type=body.content_type,
                data=data,
            )
        except Exception as exc:
            translate(exc)
        return _original_dto(original)

    @router.get("/v1/finance/tax-handoff/originals/{original_ref}", response_model=TaxOriginalDTO)
    def original_status(
        request: Request, original_ref: UUID, store_id: Annotated[UUID, Query()]
    ) -> TaxOriginalDTO:
        try:
            original = configured().get_original(
                actor(request), store_id=str(store_id), original_ref=str(original_ref)
            )
        except Exception as exc:
            translate(exc)
        return _original_dto(original)

    @router.post(
        "/v1/finance/tax-handoff/originals/{original_ref}/retry", response_model=TaxOriginalDTO
    )
    def retry_original(
        request: Request, original_ref: UUID, body: TaxOriginalRetryBody
    ) -> TaxOriginalDTO:
        try:
            original = configured().get_original(
                actor(request),
                store_id=str(body.store_id),
                original_ref=str(original_ref),
                retry=True,
            )
        except Exception as exc:
            translate(exc)
        return _original_dto(original)

    @router.get("/v1/finance/tax-handoff/workspace", response_model=TaxWorkspaceDTO)
    def workspace(
        request: Request,
        store_id: Annotated[UUID, Query()],
        period_start: Annotated[date, Query()],
        period_end: Annotated[date, Query()],
    ) -> TaxWorkspaceDTO:
        try:
            state = configured().workspace(
                actor(request),
                store_id=str(store_id),
                period_start=period_start,
                period_end=period_end,
            )
        except Exception as exc:
            translate(exc)
        payload = asdict(state)
        del payload["tenant_id"]
        payload["originals"] = [_original_dto(item).model_dump() for item in state.originals]
        for packet in payload["packets"]:
            del packet["tenant_id"]
        return TaxWorkspaceDTO.model_validate(payload)

    @router.post("/v1/finance/tax-handoff/recipients", response_model=TaxRecipientDTO)
    def recipient(request: Request, body: TaxRecipientBody) -> TaxRecipientDTO:
        try:
            result = configured().register_recipient(
                actor(request),
                store_id=str(body.store_id),
                recipient_ref=str(body.recipient_ref),
                display_name=body.display_name,
            )
        except Exception as exc:
            translate(exc)
        return TaxRecipientDTO.model_validate(asdict(result))

    @router.post("/v1/finance/tax-handoff/evidence-policies", response_model=TaxPolicyDTO)
    def policy(request: Request, body: TaxPolicyBody) -> TaxPolicyDTO:
        try:
            result = configured().configure_policy(
                actor(request),
                store_id=str(body.store_id),
                policy_ref=str(body.policy_ref),
                period_start=body.period_start,
                period_end=body.period_end,
                required_kinds=tuple(body.required_kinds),
                approval_valid_for_seconds=body.approval_valid_for_seconds,
            )
        except Exception as exc:
            translate(exc)
        return TaxPolicyDTO.model_validate(asdict(result))

    @router.post("/v1/finance/tax-handoff/evidence-links", response_model=TaxEvidenceLinkDTO)
    def link(request: Request, body: TaxEvidenceLinkBody) -> TaxEvidenceLinkDTO:
        try:
            result = configured().link_evidence(
                actor(request),
                store_id=str(body.store_id),
                link_ref=str(body.link_ref),
                track_id=str(body.track_id),
                kind_key=body.kind_key,
                period_start=body.period_start,
                period_end=body.period_end,
            )
        except Exception as exc:
            translate(exc)
        return TaxEvidenceLinkDTO.model_validate(asdict(result))

    @router.post(
        "/v1/finance/tax-handoff/evidence-links/{link_ref}/changes",
        response_model=TaxEvidenceLinkChangeDTO,
    )
    def change_link(
        request: Request, link_ref: UUID, body: TaxEvidenceLinkChangeBody
    ) -> TaxEvidenceLinkChangeDTO:
        try:
            result = configured().change_evidence_link(
                actor(request),
                store_id=str(body.store_id),
                link_ref=str(link_ref),
                change_ref=str(body.change_ref),
                expected_version=body.expected_version,
                active=body.active,
                reason=body.reason,
            )
        except Exception as exc:
            translate(exc)
        return TaxEvidenceLinkChangeDTO.model_validate(asdict(result))

    @router.post(
        "/v1/finance/tax-handoff/recipients/{recipient_ref}/revoke", response_model=TaxRecipientDTO
    )
    def revoke(
        request: Request, recipient_ref: UUID, store_id: Annotated[UUID, Query()]
    ) -> TaxRecipientDTO:
        try:
            result = configured().revoke_recipient(
                actor(request), store_id=str(store_id), recipient_ref=str(recipient_ref)
            )
        except Exception as exc:
            translate(exc)
        return TaxRecipientDTO.model_validate(asdict(result))

    @router.post("/v1/finance/tax-handoff/packets", response_model=TaxPacketDTO)
    def prepare(request: Request, body: TaxPacketPreparationBody) -> TaxPacketDTO:
        try:
            packet = configured().prepare(
                actor(request),
                store_id=str(body.store_id),
                packet_ref=str(body.packet_ref),
                recipient_ref=str(body.recipient_ref),
                period_start=body.period_start,
                period_end=body.period_end,
            )
        except Exception as exc:
            translate(exc)
        return _packet_dto(packet)

    @router.get("/v1/finance/tax-handoff/packets/{packet_ref}", response_model=TaxPacketDTO)
    def get(request: Request, packet_ref: UUID, store_id: Annotated[UUID, Query()]) -> TaxPacketDTO:
        try:
            packet = configured().get(
                actor(request), store_id=str(store_id), packet_ref=str(packet_ref)
            )
        except Exception as exc:
            translate(exc)
        return _packet_dto(packet)

    @router.get("/v1/finance/tax-handoff/packets/{packet_ref}/file")
    def download(
        request: Request, packet_ref: UUID, store_id: Annotated[UUID, Query()]
    ) -> Response:
        try:
            packet = configured().get(
                actor(request), store_id=str(store_id), packet_ref=str(packet_ref)
            )
        except Exception as exc:
            translate(exc)
        return Response(
            packet.content,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="tax-packet-{packet.packet_ref}.zip"',
                "X-Content-SHA256": packet.content_sha256,
                "X-Packet-Fingerprint": packet.fingerprint,
                "Cache-Control": "no-store",
            },
        )

    @router.post(
        "/v1/finance/tax-handoff/packets/{packet_ref}/approvals",
        response_model=TaxPacketApprovalDTO,
    )
    def approve(
        request: Request, packet_ref: UUID, body: TaxPacketApprovalBody
    ) -> TaxPacketApprovalDTO:
        try:
            approval = configured().approve(
                actor(request),
                store_id=str(body.store_id),
                packet_ref=str(packet_ref),
                approval_ref=str(body.approval_ref),
                expected_fingerprint=body.expected_fingerprint,
            )
        except Exception as exc:
            translate(exc)
        return TaxPacketApprovalDTO.model_validate(asdict(approval))

    @router.post(
        "/v1/finance/tax-handoff/packets/{packet_ref}/owner-handover-reports",
        response_model=TaxPacketOwnerHandoverDTO,
    )
    def report(
        request: Request, packet_ref: UUID, body: TaxPacketOwnerHandoverBody
    ) -> TaxPacketOwnerHandoverDTO:
        try:
            receipt = configured().report_owner_handover(
                actor(request),
                store_id=str(body.store_id),
                packet_ref=str(packet_ref),
                approval_ref=str(body.approval_ref),
                report_ref=str(body.report_ref),
                expected_fingerprint=body.expected_fingerprint,
                handed_over_at=body.handed_over_at,
            )
        except Exception as exc:
            translate(exc)
        return TaxPacketOwnerHandoverDTO.model_validate(asdict(receipt))

    return router
