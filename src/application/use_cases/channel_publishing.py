"""외부 게시 use case: 점주가 승인한 본문 버전만 공급자에게 보낸다 (P71-F037, F039).

역할 확인, 승인 범위 확인, 연결과 토큰 확인, 멱등 기록은 모두 공급자 포트를 부르기 전에 끝난다.
공급자 포트는 받은 요청을 그대로 보낼 뿐이고 승인 여부를 판단하지 않는다.

## 결과가 불명확할 때

공급자 호출이 예외로 끝났거나 `unknown` 영수증을 받았거나 영수증이 보낸 본문 해시를 되돌리지
않으면 상태는 `needs_check` 다. 이 상태에서는 어떤 경로도 같은 승인으로 다시 보내지 않는다.
다시 보내려면 점주가 플랫폼에서 직접 확인한 결과를 기록하고(`resolve_unknown`),
새 승인을 받아야 한다.

## 내부 예약

`publish_at` 만 주면 우리 서비스 안의 예약(`internal_scheduled`)이다. 공급자에게는 아무것도 가지
않으며 게시가 아니다. 나가는 시각(`release_due`)에 승인, 본문, 연결, 토큰을 다시 확인하고, 하나라도
어긋나면 보내지 않고 취소한다. 공급자 예약(`provider_side=True`)은 Meta 채널만 가능하고, 공급자가
예약을 접수했다는 영수증을 받아도 게시가 아니라 `provider_scheduled` 다.

이 모듈은 HTTP 경로, 영속 저장소, 작업 실행기에 연결되어 있지 않다. 연결은 공급자 승인 뒤 단계다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, get_args

from src.domain.entities.channel_publication import (
    PUBLICATION_ROLES,
    ApprovalNotFound,
    ApprovalStale,
    ContentApproval,
    ContentChanged,
    ContentNotFound,
    PreviousOutcomeUnresolved,
    ProviderNotReached,
    PublicationEvent,
    PublicationNotFound,
    PublicationOperation,
    PublicationRecord,
    PublishingBlocked,
    ScheduleMode,
    UnsupportedOperation,
    WithdrawKind,
    WithdrawRejected,
    apply_event,
    connection_blocker,
    interpret_publish_receipt,
    interpret_withdraw_receipt,
    new_publication,
    next_state,
    publication_idempotency_key,
    token_blocker,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.channel_publishing import (
    ProviderPublishRequest,
    ProviderReceipt,
    ProviderWithdrawRequest,
    PublicationChannel,
)

if TYPE_CHECKING:
    from src.domain.entities.channel_publication import ContentVersion
    from src.domain.interfaces.ports.channel_publishing import (
        ChannelConnection,
        ChannelTokenVaultPort,
        ContentSourcePort,
        GoogleReviewReplyPort,
        MetaPublishingPort,
        PublicationLedgerPort,
        PublishingConnectionPort,
        TokenGrant,
    )

_MANUAL_OUTCOMES = ("published", "not_published")
_EXTERNAL_REF_MAX = 200


@dataclass(frozen=True)
class PublishResult:
    record: PublicationRecord
    #: 같은 승인으로 이미 만든 기록을 그대로 돌려준 경우 True. 공급자는 부르지 않았다.
    replayed: bool


def _require_role(identity: Any) -> None:
    if identity.role not in PUBLICATION_ROLES:
        raise PermissionDenied("only an owner or head office can approve and publish")


def _require_channel(channel: str) -> PublicationChannel:
    if channel not in get_args(PublicationChannel):
        raise InvalidValue("unknown publication channel")
    return channel  # type: ignore[return-value]


class ChannelPublishing:
    def __init__(
        self,
        *,
        ledger: PublicationLedgerPort,
        content: ContentSourcePort,
        connections: PublishingConnectionPort,
        tokens: ChannelTokenVaultPort,
        google: GoogleReviewReplyPort,
        meta: MetaPublishingPort,
        clock: Callable[[], datetime],
        new_id: Callable[[], str],
    ) -> None:
        self._ledger = ledger
        self._content = content
        self._connections = connections
        self._tokens = tokens
        self._google = google
        self._meta = meta
        self._clock = clock
        self._new_id = new_id

    # ── 승인 ────────────────────────────────────────────────────────────────

    def approve(
        self,
        identity: Any,
        *,
        content_ref: str,
        channel: str,
        version: int,
        content_hash: str,
    ) -> ContentApproval:
        """점주가 화면에서 본 본문 버전(번호와 해시)이 지금 본문과 같을 때만 승인을 기록한다."""
        _require_role(identity)
        kind = _require_channel(channel)
        current = self._content.current(identity.tenant_id, content_ref, kind)
        if current is None:
            raise ContentNotFound("no current content for this reference")
        if current.version != version or current.content_hash != content_hash:
            raise ContentChanged("the content changed after it was shown")
        approval = ContentApproval(
            approval_ref=self._new_id(),
            tenant_id=current.tenant_id,
            store_id=current.store_id,
            channel=kind,
            content_ref=current.content_ref,
            version=current.version,
            content_hash=current.content_hash,
            approved_by=identity.actor_id,
            approved_at=self._clock(),
        )
        self._ledger.save_approval(approval)
        return approval

    # ── 게시와 예약 ─────────────────────────────────────────────────────────

    def publish(
        self,
        identity: Any,
        *,
        approval_ref: str,
        target_ref: str,
        publish_at: datetime | None = None,
        provider_side: bool = False,
    ) -> PublishResult:
        _require_role(identity)
        tenant = identity.tenant_id
        approval = self._ledger.find_approval(tenant, approval_ref)
        if approval is None:
            raise ApprovalNotFound("no such approval")
        target = target_ref.strip() if isinstance(target_ref, str) else ""
        if not target:
            raise InvalidValue("target_ref is required")

        # 같은 승인으로 이미 만든 기록이 있으면 그대로 돌려준다. 상태가 무엇이든 다시 보내지 않는다.
        existing = self._ledger.find_by_idempotency_key(
            tenant, publication_idempotency_key(approval_ref)
        )
        if existing is not None:
            return PublishResult(existing, True)

        now = self._clock()
        mode = self._schedule_mode(approval.channel, publish_at, provider_side, now)
        content = self._current_covered_by(approval)
        connection, grant = self._gate(tenant, approval.store_id, approval.channel, now)
        operation, previous = self._plan_operation(tenant, approval)

        record = new_publication(
            publication_id=self._new_id(),
            approval=approval,
            connection_id=connection.connection_id,
            target_ref=target,
            operation=operation,
            state="internal_scheduled" if mode == "internal" else "sending",
            scheduled_for=publish_at,
            schedule_mode=mode,
            previous_external_ref=previous,
            at=now,
        )
        stored, created = self._ledger.insert_publication(record)
        if not created:
            return PublishResult(stored, True)
        if mode == "internal":
            return PublishResult(stored, False)
        return PublishResult(self._send(stored, content, grant), False)

    def release_due(self, tenant_id: str) -> tuple[PublicationRecord, ...]:
        """나갈 시각이 된 내부 예약을 보낸다. 보내기 직전에 모든 조건을 다시 확인한다."""
        released: list[PublicationRecord] = []
        for record in self._ledger.list_due(tenant_id, self._clock()):
            outcome = self._release(record)
            if outcome is not None:
                released.append(outcome)
        return tuple(released)

    def recover_stale_sending(
        self, tenant_id: str, *, older_than: timedelta
    ) -> tuple[PublicationRecord, ...]:
        """보낸 뒤 결과를 기록하지 못하고 멈춘 기록을 '확인 필요'로 옮긴다. 다시 보내지 않는다."""
        recovered = [
            self._settle(record, "outcome_unknown", None, "stale_sending")
            for record in self._ledger.list_stale_sending(
                tenant_id, now=self._clock(), older_than=older_than
            )
        ]
        return tuple(recovered)

    # ── 취소, 삭제, 확인 기록 ───────────────────────────────────────────────

    def cancel(self, identity: Any, *, publication_id: str) -> PublicationRecord:
        _require_role(identity)
        record = self._load(identity.tenant_id, publication_id)
        if record.state == "cancelled":
            return record
        if record.state == "internal_scheduled":
            return self._settle(record, "cancelled", None, "owner_cancelled")
        next_state(
            record.state, "provider_cancelled"
        )  # provider_scheduled 가 아니면 IllegalTransition
        _, grant = self._gate(record.tenant_id, record.store_id, record.channel, self._clock())
        return self._withdraw(record, self._withdraw_request(record, grant), kind="cancel")

    def withdraw(self, identity: Any, *, publication_id: str) -> PublicationRecord:
        """게시된 Google 답글을 삭제한다. Meta 게시물 삭제는 이 계약에 없다."""
        _require_role(identity)
        record = self._load(identity.tenant_id, publication_id)
        if record.channel != "google_review_reply":
            raise UnsupportedOperation("deleting a published post is not part of this contract")
        next_state(record.state, "provider_deleted")
        _, grant = self._gate(record.tenant_id, record.store_id, record.channel, self._clock())
        return self._withdraw(record, self._withdraw_request(record, grant), kind="delete")

    def resolve_unknown(
        self,
        identity: Any,
        *,
        publication_id: str,
        outcome: str,
        external_ref: str | None,
    ) -> PublicationRecord:
        """점주가 플랫폼에서 직접 확인한 결과를 기록한다. 공급자는 부르지 않는다."""
        _require_role(identity)
        if outcome not in _MANUAL_OUTCOMES:
            raise InvalidValue("outcome must be published or not_published")
        record = self._load(identity.tenant_id, publication_id)
        event: PublicationEvent = f"manual_{outcome}"  # type: ignore[assignment]
        next_state(record.state, event)
        ref: str | None = None
        if outcome == "published":
            ref = _clean_external_ref(external_ref) or record.external_ref
            if not ref:
                raise InvalidValue("the platform reference is required for a published item")
        return self._settle(record, event, ref, "owner_checked")

    # ── 내부 ────────────────────────────────────────────────────────────────

    def _load(self, tenant_id: str, publication_id: str) -> PublicationRecord:
        record = self._ledger.find_publication(tenant_id, publication_id)
        if record is None:
            raise PublicationNotFound("no such publication")
        return record

    def _schedule_mode(
        self,
        channel: PublicationChannel,
        publish_at: datetime | None,
        provider_side: bool,
        now: datetime,
    ) -> ScheduleMode | None:
        if provider_side and channel == "google_review_reply":
            raise UnsupportedOperation("provider-side scheduling exists for Meta channels only")
        if publish_at is None:
            if provider_side:
                raise InvalidValue("provider-side scheduling needs publish_at")
            return None
        if publish_at.tzinfo is None or publish_at.utcoffset() is None:
            raise InvalidValue("publish_at must be timezone-aware")
        if publish_at <= now:
            raise InvalidValue("publish_at must be in the future")
        return "provider" if provider_side else "internal"

    def _current_covered_by(self, approval: ContentApproval) -> ContentVersion:
        current = self._content.current(approval.tenant_id, approval.content_ref, approval.channel)
        if current is None:
            raise ContentNotFound("no current content for this reference")
        if not approval.covers(current):
            raise ApprovalStale("the content changed after it was approved")
        return current

    def _gate(
        self, tenant_id: str, store_id: str, channel: PublicationChannel, now: datetime
    ) -> tuple[ChannelConnection, TokenGrant]:
        connection = self._connections.find(tenant_id, store_id=store_id, channel=channel)
        reason = connection_blocker(connection, store_id=store_id, channel=channel)
        if reason is not None or connection is None:
            raise PublishingBlocked(reason or "not_connected")
        grant = self._tokens.find(tenant_id, connection.connection_id)
        reason = token_blocker(grant, channel, now)
        if reason is not None or grant is None:
            raise PublishingBlocked(reason or "token_missing")
        return connection, grant

    def _plan_operation(
        self, tenant_id: str, approval: ContentApproval
    ) -> tuple[PublicationOperation, str | None]:
        """같은 콘텐츠의 이전 게시를 보고 새 게시인지 수정인지 정한다. 중복 게시는 막는다."""
        earlier = self._ledger.list_for_content(tenant_id, approval.content_ref, approval.channel)
        if any(item.state in ("needs_check", "sending") for item in earlier):
            raise PreviousOutcomeUnresolved("unresolved")
        if any(item.state in ("internal_scheduled", "provider_scheduled") for item in earlier):
            raise PreviousOutcomeUnresolved("already_scheduled")
        published = sorted(
            (item for item in earlier if item.state == "published"),
            key=lambda item: (item.created_at, item.publication_id),
        )
        if not published:
            return "publish", None
        if approval.channel != "google_review_reply":
            raise PreviousOutcomeUnresolved("already_published")
        return "update", published[-1].external_ref

    def _release(self, record: PublicationRecord) -> PublicationRecord | None:
        approval = self._ledger.find_approval(record.tenant_id, record.approval_ref)
        if approval is None:
            return self._settle(record, "cancelled", None, "approval_missing")
        now = self._clock()
        try:
            content = self._current_covered_by(approval)
            _, grant = self._gate(record.tenant_id, record.store_id, record.channel, now)
        except (ApprovalStale, ContentNotFound):
            return self._settle(record, "cancelled", None, "approval_stale")
        except PublishingBlocked as blocked:
            return self._settle(record, "cancelled", None, blocked.reason)
        sending = apply_event(record, "send_started", at=now)
        if not self._ledger.save_publication(sending, expected_state="internal_scheduled"):
            return None  # 다른 실행기가 먼저 가져갔다
        return self._send(sending, content, grant)

    def _send(
        self, record: PublicationRecord, content: ContentVersion, grant: TokenGrant
    ) -> PublicationRecord:
        provider_side = record.schedule_mode == "provider"
        request = ProviderPublishRequest(
            channel=record.channel,
            connection_id=record.connection_id,
            credential_ref=grant.credential_ref,
            target_ref=record.target_ref,
            body=content.content.body,
            hashtags=content.content.hashtags,
            media_refs=content.content.media_refs,
            content_hash=record.content_hash,
            client_token=record.publication_id,
            publish_at=record.scheduled_for if provider_side else None,
            existing_external_ref=(
                record.previous_external_ref if record.operation == "update" else None
            ),
        )
        try:
            receipt = self._call_publish(record, request)
        except ProviderNotReached:
            return self._settle(record, "provider_rejected", None, "not_sent")
        except Exception:
            # 요청이 나간 뒤 실패했을 수 있다. 보냈는지 모르므로 다시 보내지 않고 확인을 기다린다.
            return self._settle(record, "outcome_unknown", None, "provider_error")
        event, ref, reason = interpret_publish_receipt(
            receipt,
            content_hash=record.content_hash,
            client_token=record.publication_id,
            expect_schedule=provider_side,
        )
        return self._settle(record, event, ref, reason)

    def _call_publish(
        self, record: PublicationRecord, request: ProviderPublishRequest
    ) -> ProviderReceipt:
        if record.channel == "google_review_reply":
            if record.operation == "update":
                return self._google.update_reply(request)
            return self._google.publish_reply(request)
        return self._meta.publish(request)

    def _withdraw_request(
        self, record: PublicationRecord, grant: TokenGrant
    ) -> ProviderWithdrawRequest:
        if not record.external_ref:
            raise InvalidValue("the publication has no platform reference to withdraw")
        return ProviderWithdrawRequest(
            channel=record.channel,
            connection_id=record.connection_id,
            credential_ref=grant.credential_ref,
            target_ref=record.target_ref,
            external_ref=record.external_ref,
            client_token=record.publication_id,
        )

    def _withdraw(
        self, record: PublicationRecord, request: ProviderWithdrawRequest, *, kind: WithdrawKind
    ) -> PublicationRecord:
        try:
            if kind == "delete":
                receipt = self._google.delete_reply(request)
            else:
                receipt = self._meta.cancel(request)
        except ProviderNotReached:
            raise PublishingBlocked("not_sent") from None
        except Exception:
            return self._settle(record, "outcome_unknown", None, "provider_error")
        result, reason = interpret_withdraw_receipt(
            receipt, client_token=record.publication_id, kind=kind
        )
        if result == "done":
            if kind == "delete":
                return self._settle(record, "provider_deleted", None, "owner_deleted")
            return self._settle(record, "provider_cancelled", None, "owner_cancelled")
        if result == "rejected" and kind == "delete":
            raise WithdrawRejected(reason or "provider_rejected")
        return self._settle(record, "outcome_unknown", None, reason or "unclear_receipt")

    def _settle(
        self,
        record: PublicationRecord,
        event: PublicationEvent,
        external_ref: str | None,
        reason: str | None,
    ) -> PublicationRecord:
        updated = apply_event(
            record, event, at=self._clock(), external_ref=external_ref, reason=reason
        )
        if self._ledger.save_publication(updated, expected_state=record.state):
            return updated
        # 그사이 다른 경로가 상태를 바꿨다. 저장된 기록이 정본이다.
        latest = self._ledger.find_publication(record.tenant_id, record.publication_id)
        return latest if latest is not None else updated


def _clean_external_ref(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > _EXTERNAL_REF_MAX or any(ch.isspace() for ch in text):
        raise InvalidValue("platform reference must be a short value without whitespace")
    return text
