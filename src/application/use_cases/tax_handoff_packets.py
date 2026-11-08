"""F027 불변 준비본의 저장·승인·점주 전달 기록 유스케이스."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from uuid import UUID

from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import TaxHandoffActor, TaxHandoffPacketRepository
from src.domain.services.governance import validate_digest
from src.domain.services.knowledge_upload_policy import accept_document
from src.domain.services.korea_time import kst_date
from src.domain.services.tax_handoff import validate_period
from src.domain.value_objects.tax_handoff_packet import (
    OwnerHandoverReceipt,
    PacketApproval,
    TaxHandoffEvidenceLink,
    TaxHandoffEvidenceLinkChange,
    TaxHandoffEvidencePolicy,
    TaxHandoffPacket,
    TaxHandoffRecipient,
    TaxHandoffWorkspace,
)
from src.domain.value_objects.tax_original import TaxHandoffOriginal, tax_original_ref


def _id(value: str) -> str:
    try:
        if not isinstance(value, str):
            raise ValueError("identifier must be a string")
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue("tax packet references must be UUID strings") from exc


def _aware(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("tax packet time must include its timezone")
    return value


def _fingerprint(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidValue("tax packet fingerprint must be a SHA-256 string")
    return validate_digest(value)


def _check_packet(
    packet: TaxHandoffPacket, actor: TaxHandoffActor, store_id: str, packet_ref: str
) -> None:
    if (packet.tenant_id, packet.store_id) != (actor.tenant_id, store_id):
        raise PermissionDenied("packet repository returned data outside the requested scope")
    if packet.packet_ref != packet_ref:
        raise IllegalTransition("packet repository returned another preparation")


class TaxHandoffPacketService:
    def __init__(
        self, repository: TaxHandoffPacketRepository, *, clock: Callable[[], datetime]
    ) -> None:
        self._repository = repository
        self._clock = clock

    def upload_original(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        filename: str,
        content_type: str,
        data: bytes,
    ) -> TaxHandoffOriginal:
        store_id = _id(store_id)
        accepted = accept_document(filename=filename, content_type=content_type, data=data)
        original = TaxHandoffOriginal(
            tax_original_ref(actor.tenant_id, store_id, accepted.content_hash),
            actor.tenant_id,
            store_id,
            filename,
            accepted.content_type,
            accepted.extension,
            accepted.content_hash,
            accepted.size,
            actor.actor_id,
            _aware(self._clock()),
        )
        result = self._repository.store_original(actor, original, data)
        self._check_original(result, actor, store_id, original.original_ref)
        if (result.original_sha256, result.byte_size) != (accepted.content_hash, accepted.size):
            raise IllegalTransition("stored original differs from its accepted bytes")
        return result

    @staticmethod
    def _check_original(
        original: TaxHandoffOriginal, actor: TaxHandoffActor, store_id: str, reference: str
    ) -> None:
        if (original.tenant_id, original.store_id) != (actor.tenant_id, store_id):
            raise PermissionDenied("original repository returned another store")
        if original.original_ref != reference:
            raise IllegalTransition("original repository returned another reference")

    def get_original(
        self, actor: TaxHandoffActor, *, store_id: str, original_ref: str, retry: bool = False
    ) -> TaxHandoffOriginal:
        store_id, original_ref = _id(store_id), _id(original_ref)
        method = self._repository.retry_original if retry else self._repository.get_original
        result = method(actor, store_id=store_id, original_ref=original_ref)
        self._check_original(result, actor, store_id, original_ref)
        return result

    def workspace(
        self, actor: TaxHandoffActor, *, store_id: str, period_start: date, period_end: date
    ) -> TaxHandoffWorkspace:
        store_id = _id(store_id)
        if any(
            not isinstance(day, date) or isinstance(day, datetime)
            for day in (period_start, period_end)
        ):
            raise InvalidValue("tax packet periods must be dates")
        validate_period(period_start, period_end)
        now = _aware(self._clock())
        if period_end > kst_date(now):
            raise InvalidValue("tax packet period includes future days")
        state = self._repository.workspace(
            actor,
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
            observed_at=now,
        )
        if (state.tenant_id, state.store_id) != (actor.tenant_id, store_id):
            raise PermissionDenied("tax workspace is outside the requested scope")
        if (state.period_start, state.period_end) != (period_start, period_end):
            raise IllegalTransition("tax workspace has another period")
        if (
            any(value.store_id != store_id for value in state.recipients)
            or any(value.store_id != store_id for value in state.links)
            or (state.policy is not None and state.policy.store_id != store_id)
            or any(doc.store_id not in {None, store_id} for doc in state.documents)
            or any(job.store_id not in {None, store_id} for job in state.uploads)
            or any(
                item.tenant_id != actor.tenant_id or item.store_id != store_id
                for item in state.originals
            )
        ):
            raise PermissionDenied("tax workspace contains another store")
        for packet in state.packets:
            if (packet.tenant_id, packet.store_id) != (actor.tenant_id, store_id):
                raise PermissionDenied("saved tax packet is outside the requested scope")
            if (packet.period_start, packet.period_end) != (period_start, period_end):
                raise IllegalTransition("saved tax packet has another period")
        return state

    def register_recipient(
        self, actor: TaxHandoffActor, *, store_id: str, recipient_ref: str, display_name: str
    ) -> TaxHandoffRecipient:
        value = TaxHandoffRecipient(
            _id(recipient_ref), _id(store_id), display_name, actor.actor_id, _aware(self._clock())
        )
        result = self._repository.save_recipient(actor, value)
        if (result.store_id, result.recipient_ref, result.display_name) != (
            value.store_id,
            value.recipient_ref,
            value.display_name,
        ):
            raise IllegalTransition("recipient result differs from the requested identity")
        return result

    def configure_policy(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        policy_ref: str,
        period_start: date,
        period_end: date,
        required_kinds: tuple[str, ...],
        approval_valid_for_seconds: int,
    ) -> TaxHandoffEvidencePolicy:
        value = TaxHandoffEvidencePolicy(
            _id(policy_ref),
            _id(store_id),
            period_start,
            period_end,
            required_kinds,
            approval_valid_for_seconds,
            actor.actor_id,
            _aware(self._clock()),
        )
        return self._repository.save_policy(actor, value)

    def revoke_recipient(
        self, actor: TaxHandoffActor, *, store_id: str, recipient_ref: str
    ) -> TaxHandoffRecipient:
        return self._repository.revoke_recipient(
            actor,
            store_id=_id(store_id),
            recipient_ref=_id(recipient_ref),
            revoked_at=_aware(self._clock()),
        )

    def link_evidence(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        link_ref: str,
        track_id: str,
        kind_key: str,
        period_start: date,
        period_end: date,
    ) -> TaxHandoffEvidenceLink:
        value = TaxHandoffEvidenceLink(
            _id(link_ref),
            _id(store_id),
            _id(track_id),
            kind_key,
            period_start,
            period_end,
            actor.actor_id,
            _aware(self._clock()),
        )
        result = self._repository.save_evidence_link(actor, value)
        if (
            result.link_ref,
            result.store_id,
            result.track_id,
            result.kind_key,
            result.period_start,
            result.period_end,
        ) != (
            value.link_ref,
            value.store_id,
            value.track_id,
            value.kind_key,
            value.period_start,
            value.period_end,
        ):
            raise IllegalTransition("evidence link result differs from the requested source")
        return result

    def change_evidence_link(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        link_ref: str,
        change_ref: str,
        expected_version: int,
        active: bool,
        reason: str,
    ) -> TaxHandoffEvidenceLinkChange:
        if type(expected_version) is not int or not 0 <= expected_version < 2_147_483_647:
            raise InvalidValue("evidence expected version must be a bounded integer")
        now = _aware(self._clock())
        value = TaxHandoffEvidenceLinkChange(
            _id(change_ref),
            _id(store_id),
            _id(link_ref),
            expected_version + 1,
            active,
            reason,
            actor.actor_id,
            now,
        )
        result = self._repository.save_evidence_link_change(actor, value)
        if result.store_id != value.store_id:
            raise PermissionDenied("evidence change result is outside the requested store")
        fields = ("change_ref", "link_ref", "version", "active", "reason")
        if any(getattr(result, field) != getattr(value, field) for field in fields):
            raise IllegalTransition("evidence change result differs from the requested correction")
        if result.changed_at > now:
            raise IllegalTransition("evidence change result is from a future operation")
        return result

    def prepare(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        recipient_ref: str,
        period_start: date,
        period_end: date,
    ) -> TaxHandoffPacket:
        store_id, packet_ref, recipient_ref = _id(store_id), _id(packet_ref), _id(recipient_ref)
        if any(
            not isinstance(day, date) or isinstance(day, datetime)
            for day in (period_start, period_end)
        ):
            raise InvalidValue("tax packet periods must be dates")
        validate_period(period_start, period_end)
        now = _aware(self._clock())
        if period_end > kst_date(now):
            raise InvalidValue("tax packet period includes future days")
        packet = self._repository.prepare_packet(
            actor,
            store_id=store_id,
            packet_ref=packet_ref,
            recipient_ref=recipient_ref,
            period_start=period_start,
            period_end=period_end,
            prepared_at=now,
        )
        _check_packet(packet, actor, store_id, packet_ref)
        if (packet.recipient_ref, packet.period_start, packet.period_end) != (
            recipient_ref,
            period_start,
            period_end,
        ):
            raise IllegalTransition(
                "stored preparation differs from the requested recipient or period"
            )
        return packet

    def get(self, actor: TaxHandoffActor, *, store_id: str, packet_ref: str) -> TaxHandoffPacket:
        store_id, packet_ref = _id(store_id), _id(packet_ref)
        packet = self._repository.get_packet(actor, store_id=store_id, packet_ref=packet_ref)
        _check_packet(packet, actor, store_id, packet_ref)
        return packet

    def approve(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        expected_fingerprint: str,
    ) -> PacketApproval:
        store_id, packet_ref, approval_ref = _id(store_id), _id(packet_ref), _id(approval_ref)
        fingerprint = _fingerprint(expected_fingerprint)
        approval = self._repository.approve_packet(
            actor,
            store_id=store_id,
            packet_ref=packet_ref,
            approval_ref=approval_ref,
            expected_fingerprint=fingerprint,
            approved_at=_aware(self._clock()),
        )
        if (approval.approval_ref, approval.packet_fingerprint, approval.approver_ref) != (
            approval_ref,
            fingerprint,
            actor.actor_id,
        ):
            raise IllegalTransition(
                "stored approval differs from the requested preparation or author"
            )
        return approval

    def report_owner_handover(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        report_ref: str,
        expected_fingerprint: str,
        handed_over_at: datetime,
    ) -> OwnerHandoverReceipt:
        store_id, packet_ref = _id(store_id), _id(packet_ref)
        approval_ref, report_ref = _id(approval_ref), _id(report_ref)
        fingerprint = _fingerprint(expected_fingerprint)
        now, handed = _aware(self._clock()), _aware(handed_over_at)
        if handed > now:
            raise InvalidValue("tax packet cannot be reported as handed over in the future")
        report = self._repository.record_owner_handover(
            actor,
            store_id=store_id,
            packet_ref=packet_ref,
            approval_ref=approval_ref,
            report_ref=report_ref,
            expected_fingerprint=fingerprint,
            handed_over_at=handed,
            reported_at=now,
        )
        if (
            report.report_ref,
            report.packet_ref,
            report.approval_ref,
            report.packet_fingerprint,
            report.owner_ref,
            report.handed_over_at,
        ) != (report_ref, packet_ref, approval_ref, fingerprint, actor.actor_id, handed):
            raise IllegalTransition("stored handover differs from the requested report")
        return report
