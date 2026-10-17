"""외부 게시의 본문 버전, 승인 범위, 게시 상태 규칙 (P71-F037 Google 리뷰 답글, F039 Meta 게시).

점주가 승인한 본문만 외부로 나가게 하는 순수 규칙입니다. 외부 의존과 입출력이 없습니다.
공급자 호출은 `GoogleReviewReplyPort`, `MetaPublishingPort` 가 하고, 이 모듈은 호출 전에 무엇을
확인해야 하고 호출 뒤에 어떤 상태가 되는지만 정합니다.

## 승인 범위

승인은 (테넌트, 매장, 채널, 콘텐츠, 본문 번호, 본문 해시)를 모두 묶습니다. 한 가지라도 다르면 그
승인은 그 본문을 덮지 못합니다. 본문 번호까지 묶는 이유는, 중간에 다른 문장으로 고쳤다가 처음
문장으로 되돌린 경우도 점주가 새 버전으로 다시 보고 승인하게 하려는 것입니다.

## 상태

| 상태 | 뜻 | 게시인가 |
|---|---|---|
| `internal_scheduled` | 우리 서비스 안의 예약. 공급자에게 간 것이 없음 | 아니오 |
| `sending` | 공급자에게 보내는 중 | 아니오 |
| `provider_scheduled` | 공급자가 예약을 접수했다는 영수증을 줌 | 아니오 |
| `published` | 공급자가 게시했다는 영수증을 줌 | 예 |
| `rejected` | 공급자가 거절했거나 요청이 나가지 못함 | 아니오 |
| `needs_check` | 결과가 불명확함. 점주가 플랫폼에서 직접 확인해 기록해야 풀림 | 알 수 없음 |
| `cancelled` | 게시되기 전에 취소됨 | 아니오 |
| `deleted` | 게시된 뒤 삭제됨 | 아니오 |
| `not_published` | 점주가 확인해 보니 올라가 있지 않음 | 아니오 |

## 불변식

1. 실제 게시로 치는 상태는 `published` 하나입니다.
2. 외부로 보내기 시작하는 길은 `internal_scheduled` 에서 `sending` 으로 가는 하나입니다(새로 만들 때
   `sending` 으로 시작하는 것을 빼면). 결과가 불명확한 `needs_check` 에서 `sending` 으로 돌아가는
   길은 없으므로, 어떤 코드 경로도 불명확한 게시를 자동으로 다시 보낼 수 없습니다.
3. `needs_check` 를 벗어나는 길은 점주가 직접 확인한 결과 기록(`manual_*`)뿐입니다.
4. 영수증이 보낸 본문 해시와 `client_token` 을 되돌리지 못하면 게시된 것으로 믿지 않고
   `needs_check` 로 둡니다.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Final, Literal, get_args

from src.domain.errors import DomainError, IllegalTransition, InvalidValue
from src.domain.interfaces.ports.channel_publishing import (
    ChannelConnection,
    ProviderReceipt,
    PublicationChannel,
    PublicationState,
    TokenGrant,
)

PublicationOperation = Literal["publish", "update"]
ScheduleMode = Literal["internal", "provider"]
PublicationEvent = Literal[
    "send_started",
    "cancelled",
    "provider_published",
    "provider_scheduled",
    "provider_rejected",
    "outcome_unknown",
    "provider_cancelled",
    "provider_deleted",
    "manual_published",
    "manual_not_published",
]
WithdrawKind = Literal["delete", "cancel"]

#: 승인, 게시, 취소, 삭제, 확인 기록을 할 수 있는 역할.
PUBLICATION_ROLES: Final = frozenset({"owner", "hq_admin"})

#: 채널이 요구하는 권한 범위의 이름. 공급자 쪽 실제 범위 이름과의 대응은 어댑터가 맡습니다.
CHANNEL_REQUIRED_SCOPE: Final[dict[PublicationChannel, str]] = {
    "google_review_reply": "review_reply_write",
    "instagram_post": "post_publish",
    "facebook_post": "post_publish",
}

#: 서비스 안의 본문 길이 상한. 공급자 상한이 아니며, 공급자 심사 때 다시 확인합니다.
MAX_BODY_LENGTH: Final[dict[PublicationChannel, int]] = {
    "google_review_reply": 4000,
    "instagram_post": 2200,
    "facebook_post": 5000,
}

_REASON_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
GENERIC_REJECTION: Final = "provider_rejected"

_TRANSITIONS: Final[dict[tuple[PublicationState, PublicationEvent], PublicationState]] = {
    ("internal_scheduled", "send_started"): "sending",
    ("internal_scheduled", "cancelled"): "cancelled",
    ("sending", "provider_published"): "published",
    ("sending", "provider_scheduled"): "provider_scheduled",
    ("sending", "provider_rejected"): "rejected",
    ("sending", "outcome_unknown"): "needs_check",
    ("provider_scheduled", "provider_published"): "published",
    ("provider_scheduled", "provider_cancelled"): "cancelled",
    ("provider_scheduled", "outcome_unknown"): "needs_check",
    ("needs_check", "manual_published"): "published",
    ("needs_check", "manual_not_published"): "not_published",
    ("published", "provider_deleted"): "deleted",
    ("published", "outcome_unknown"): "needs_check",
}


class ApprovalNotFound(DomainError):
    """이 테넌트 범위에 그 승인이 없다. 다른 테넌트의 승인도 같은 오류다."""


class PublicationNotFound(DomainError):
    """이 테넌트 범위에 그 게시 기록이 없다. 다른 테넌트의 기록도 같은 오류다."""


class TokenGrantNotFound(DomainError):
    """이 테넌트 범위에 그 연결의 권한 기록이 없다."""


class ContentNotFound(DomainError):
    """게시할 본문의 현재 버전을 찾을 수 없다."""


class ContentChanged(DomainError):
    """점주가 본 본문이 그사이 바뀌었다. 본 적 없는 본문을 승인하게 하지 않는다."""


class ApprovalStale(DomainError):
    """승인한 본문과 지금 본문이 다르다. 다시 승인해야 한다."""


class PublishingBlocked(DomainError):
    """연결이나 토큰 때문에 게시하지 않는다. `reason` 은 고정 코드다."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"publishing is blocked: {reason}")
        self.reason = reason


class PreviousOutcomeUnresolved(DomainError):
    """같은 콘텐츠에 확인되지 않은 이전 게시가 있거나 이미 게시되어 있다."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"previous publication blocks this one: {reason}")
        self.reason = reason


class UnsupportedOperation(DomainError):
    """이 채널의 포트 계약에 없는 동작이다."""


class WithdrawRejected(DomainError):
    """공급자가 삭제를 거절했다. 게시된 상태는 그대로다."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"provider rejected the withdrawal: {reason}")
        self.reason = reason


class ProviderNotReached(DomainError):
    """어댑터가 요청이 공급자에게 가지 않았다고 확신할 때만 낸다. 그 밖의 실패는 '확인 필요'다."""


@dataclass(frozen=True)
class PublicationContent:
    """게시할 내용. 해시는 이 세 값에서 계산한다."""

    body: str
    hashtags: tuple[str, ...] = ()
    media_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.body, str) or not self.body.strip():
            raise InvalidValue("body must not be blank")
        for name, values in (("hashtags", self.hashtags), ("media_refs", self.media_refs)):
            if not isinstance(values, tuple) or not all(isinstance(v, str) for v in values):
                raise InvalidValue(f"{name} must be a tuple of text")


@dataclass(frozen=True)
class ContentVersion:
    """한 콘텐츠(답글 초안이나 게시물 초안)의 한 버전."""

    tenant_id: str
    store_id: str
    channel: PublicationChannel
    content_ref: str
    version: int
    content: PublicationContent

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "content_ref"):
            if not getattr(self, name):
                raise InvalidValue(f"{name} is required")
        if self.channel not in get_args(PublicationChannel):
            raise InvalidValue("unknown publication channel")
        if type(self.version) is not int or self.version < 1:
            raise InvalidValue("version starts at 1")
        if len(self.content.body) > MAX_BODY_LENGTH[self.channel]:
            raise InvalidValue("body is too long for this channel")

    @property
    def content_hash(self) -> str:
        payload = {
            "body": self.content.body,
            "hashtags": list(self.content.hashtags),
            "media_refs": list(self.content.media_refs),
        }
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        return hashlib.sha256(data.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ContentApproval:
    """점주가 한 본문 버전을 승인한 기록. 이 승인은 그 버전 하나만 덮는다."""

    approval_ref: str
    tenant_id: str
    store_id: str
    channel: PublicationChannel
    content_ref: str
    version: int
    content_hash: str
    approved_by: str
    approved_at: datetime

    def covers(self, version: ContentVersion) -> bool:
        return (
            self.tenant_id == version.tenant_id
            and self.store_id == version.store_id
            and self.channel == version.channel
            and self.content_ref == version.content_ref
            and self.version == version.version
            and self.content_hash == version.content_hash
        )


@dataclass(frozen=True)
class PublicationRecord:
    """게시 한 건의 현재 상태. 상태는 `apply_event` 로만 바꾼다."""

    publication_id: str
    tenant_id: str
    store_id: str
    channel: PublicationChannel
    content_ref: str
    version: int
    content_hash: str
    approval_ref: str
    connection_id: str
    target_ref: str
    operation: PublicationOperation
    state: PublicationState
    idempotency_key: str
    scheduled_for: datetime | None
    schedule_mode: ScheduleMode | None
    external_ref: str | None
    previous_external_ref: str | None
    status_reason: str | None
    created_at: datetime
    updated_at: datetime


def publication_idempotency_key(approval_ref: str) -> str:
    """승인 하나는 게시 한 건만 만든다."""
    return f"publish:{approval_ref}"


def is_published(state: PublicationState) -> bool:
    """실제 게시로 치는 상태는 `published` 하나다."""
    return state == "published"


def next_state(state: PublicationState, event: PublicationEvent) -> PublicationState:
    try:
        return _TRANSITIONS[(state, event)]
    except KeyError:
        raise IllegalTransition(f"publication cannot move from {state} by {event}") from None


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{name} must be timezone-aware")


def new_publication(
    *,
    publication_id: str,
    approval: ContentApproval,
    connection_id: str,
    target_ref: str,
    operation: PublicationOperation,
    state: PublicationState,
    scheduled_for: datetime | None,
    schedule_mode: ScheduleMode | None,
    previous_external_ref: str | None,
    at: datetime,
) -> PublicationRecord:
    if state not in ("sending", "internal_scheduled"):
        raise InvalidValue("a publication starts as sending or internal_scheduled")
    if scheduled_for is not None:
        _aware(scheduled_for, "scheduled_for")
    if state == "internal_scheduled" and (scheduled_for is None or schedule_mode != "internal"):
        raise InvalidValue("an internal schedule needs a time and the internal mode")
    if state == "sending" and (
        schedule_mode == "internal" or (schedule_mode == "provider") != (scheduled_for is not None)
    ):
        raise InvalidValue("a provider schedule needs a time, and an immediate send has none")
    return PublicationRecord(
        publication_id=publication_id,
        tenant_id=approval.tenant_id,
        store_id=approval.store_id,
        channel=approval.channel,
        content_ref=approval.content_ref,
        version=approval.version,
        content_hash=approval.content_hash,
        approval_ref=approval.approval_ref,
        connection_id=connection_id,
        target_ref=target_ref,
        operation=operation,
        state=state,
        idempotency_key=publication_idempotency_key(approval.approval_ref),
        scheduled_for=scheduled_for,
        schedule_mode=schedule_mode,
        external_ref=None,
        previous_external_ref=previous_external_ref,
        status_reason=None,
        created_at=at,
        updated_at=at,
    )


def apply_event(
    record: PublicationRecord,
    event: PublicationEvent,
    *,
    at: datetime,
    external_ref: str | None = None,
    reason: str | None = None,
) -> PublicationRecord:
    """허용된 전이를 적용한 새 기록. 허용되지 않은 조합은 `IllegalTransition` 이다."""
    return replace(
        record,
        state=next_state(record.state, event),
        external_ref=record.external_ref if external_ref is None else external_ref,
        status_reason=reason,
        updated_at=at,
    )


def reason_code_or_generic(value: str | None) -> str:
    """공급자가 준 사유는 고정 형식 코드만 남긴다(자유 문장은 개인정보를 담을 수 있다)."""
    if isinstance(value, str) and _REASON_CODE.fullmatch(value):
        return value
    return GENERIC_REJECTION


def interpret_publish_receipt(
    receipt: ProviderReceipt,
    *,
    content_hash: str,
    client_token: str,
    expect_schedule: bool,
) -> tuple[PublicationEvent, str | None, str | None]:
    """게시 영수증을 (사건, 공급자 쪽 번호, 사유)로 읽는다.

    승인한 본문이 게시되었다는 증거는 본문 해시와 `client_token` 을 되돌린 영수증과 공급자 쪽
    번호다. 하나라도 없거나 다르면 게시된 것으로 믿지 않고 `outcome_unknown` 으로 읽는다.
    """
    if receipt.outcome == "rejected":
        return "provider_rejected", None, reason_code_or_generic(receipt.reason_code)
    if receipt.outcome in ("published", "scheduled"):
        expected = "scheduled" if expect_schedule else "published"
        ref = (receipt.external_ref or "").strip()
        proves_it = (
            receipt.content_hash == content_hash
            and receipt.client_token == client_token
            and bool(ref)
        )
        if proves_it and receipt.outcome == expected:
            return ("provider_scheduled" if expect_schedule else "provider_published"), ref, None
        return "outcome_unknown", None, "receipt_mismatch"
    return "outcome_unknown", None, "unclear_receipt"


def interpret_withdraw_receipt(
    receipt: ProviderReceipt, *, client_token: str, kind: WithdrawKind
) -> tuple[Literal["done", "rejected", "unknown"], str | None]:
    """삭제나 예약 취소 영수증을 읽는다. (결과, 사유)."""
    expected = "deleted" if kind == "delete" else "cancelled"
    if receipt.outcome == "rejected":
        return "rejected", reason_code_or_generic(receipt.reason_code)
    if receipt.outcome == expected and receipt.client_token == client_token:
        return "done", None
    return "unknown", "receipt_mismatch" if receipt.outcome == expected else "unclear_receipt"


def require_credential_ref(value: str) -> str:
    """토큰 값이 아니라 `cred://` 참조만 받는다."""
    if (
        not isinstance(value, str)
        or not value.startswith("cred://")
        or len(value) <= len("cred://")
        or any(ch.isspace() for ch in value)
    ):
        raise InvalidValue("credential_ref must be an opaque cred:// reference, never a token")
    return value


def connection_blocker(
    connection: ChannelConnection | None, *, store_id: str, channel: PublicationChannel
) -> str | None:
    """연결 때문에 게시할 수 없으면 고정 사유 코드, 쓸 수 있으면 None."""
    if connection is None or connection.store_id != store_id or connection.channel != channel:
        return "not_connected"
    if connection.status != "active":
        return f"connection_{connection.status}"
    return None


def token_blocker(
    grant: TokenGrant | None, channel: PublicationChannel, now: datetime
) -> str | None:
    """토큰 때문에 게시할 수 없으면 고정 사유 코드, 쓸 수 있으면 None."""
    if grant is None:
        return "token_missing"
    if grant.state == "revoked" or grant.revoked_at is not None:
        return "token_revoked"
    if grant.state == "expired" or (grant.expires_at is not None and grant.expires_at <= now):
        return "token_expired"
    if CHANNEL_REQUIRED_SCOPE[channel] not in grant.scopes:
        return "scope_missing"
    return None
