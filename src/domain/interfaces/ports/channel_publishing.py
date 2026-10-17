"""외부 게시 포트: Google 리뷰 답글, Meta(Instagram, Facebook) 게시, 토큰 보관 (P71-F037, F039).

이 모듈은 계약만 정합니다. 실제 공급자 어댑터는 Google 사업 프로필 API 접근 승인과 Meta 앱 심사가
끝난 뒤에 만들며, 지금은 고정 응답 대역만 있습니다
(`infrastructure/drivers/channel_publishing_stub.py`).

## 지키는 규칙

1. 포트는 승인 여부를 판단하지 않습니다. 승인된 본문 버전인지, 연결과 토큰이 쓸 수 있는지는
   use case 가 포트를 부르기 전에 확인합니다. 어댑터는 받은 요청을 그대로 보냅니다.
2. 요청은 토큰 값이 아니라 `cred://` 참조를 담습니다. 토큰 값은 도메인과 use case 가 보지 못하고,
   어댑터가 자기 쪽 비밀 저장소에서 참조를 풀어 씁니다.
3. 어댑터는 결과가 불명확하면 `unknown` 영수증을 돌려주거나 예외를 냅니다. 둘 다 use case 에서
   '확인 필요'가 됩니다. 요청이 공급자에게 가지 않았다고 어댑터가 확신할 때만
   `ProviderNotReached` 를 냅니다.
4. 영수증은 보낸 본문 해시와 `client_token` 을 되돌려야 합니다. 되돌리지 못하면 승인한 본문이
   게시되었다는 증거가 아니므로 '확인 필요'로 처리합니다.
5. 내부 예약(`internal_scheduled`), 공급자 예약(`provider_scheduled`), 실제 게시(`published`)는
   서로 다른 상태입니다. 앞의 둘은 게시가 아닙니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from src.domain.entities.channel_publication import (
        ContentApproval,
        ContentVersion,
        PublicationRecord,
    )

PublicationChannel = Literal["google_review_reply", "instagram_post", "facebook_post"]

#: 게시 한 건의 상태.
#: - internal_scheduled: 우리 서비스 안의 예약이다. 공급자에게 간 것이 없다. 게시가 아니다.
#: - sending: 공급자에게 보내는 중이다. 결과를 기록하기 전에 멈추면 보냈는지 알 수 없다.
#: - provider_scheduled: 공급자가 예약을 접수했다는 영수증을 줬다. 아직 게시가 아니다.
#: - published: 공급자가 게시했다는 영수증을 줬다. 실제 게시로 치는 유일한 상태다.
#: - rejected: 공급자가 거절했거나 요청이 나가지 못했다. 같은 승인으로 다시 보내지 않는다.
#: - needs_check: 결과가 불명확하다. 점주가 플랫폼에서 직접 확인한 결과를 기록해야 풀린다.
#: - cancelled: 게시되기 전에 취소되었다(점주 취소, 또는 나가는 시각의 재확인 실패).
#: - deleted: 게시된 뒤 삭제되었다.
#: - not_published: 점주가 확인해 보니 플랫폼에 올라가 있지 않았다.
PublicationState = Literal[
    "internal_scheduled",
    "sending",
    "provider_scheduled",
    "published",
    "rejected",
    "needs_check",
    "cancelled",
    "deleted",
    "not_published",
]

ProviderOutcome = Literal["published", "scheduled", "cancelled", "deleted", "rejected", "unknown"]

#: 연결 상태 어휘는 `provider_connection.ConnectionStatus` 와 같습니다.
ConnectionState = Literal["pending", "active", "error", "revoked"]
TokenState = Literal["valid", "expired", "revoked"]


@dataclass(frozen=True, slots=True)
class ChannelConnection:
    """매장과 채널의 연결 한 건. 자격 정보는 담지 않습니다."""

    connection_id: str
    store_id: str
    channel: PublicationChannel
    status: ConnectionState


@dataclass(frozen=True, slots=True)
class TokenGrant:
    """연결에 대해 점주가 위임한 권한의 기록. 토큰 값 대신 불투명 참조만 담습니다."""

    connection_id: str
    credential_ref: str
    scopes: frozenset[str]
    state: TokenState
    granted_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class ProviderPublishRequest:
    """공급자에게 보낼 게시 요청. 승인된 본문 버전의 내용 그대로입니다."""

    channel: PublicationChannel
    connection_id: str
    credential_ref: str
    target_ref: str
    body: str
    hashtags: tuple[str, ...]
    media_refs: tuple[str, ...]
    content_hash: str
    #: 공급자 쪽 중복 방지 키. 게시 한 건의 id 와 같습니다.
    client_token: str
    #: 공급자 예약일 때만 값이 있습니다. None 이면 즉시 게시입니다.
    publish_at: datetime | None
    #: 이미 게시된 답글을 고칠 때 그 게시물의 공급자 쪽 번호입니다.
    existing_external_ref: str | None


@dataclass(frozen=True, slots=True)
class ProviderWithdrawRequest:
    """게시물 삭제나 공급자 예약 취소 요청."""

    channel: PublicationChannel
    connection_id: str
    credential_ref: str
    target_ref: str
    external_ref: str
    client_token: str


@dataclass(frozen=True, slots=True)
class ProviderReceipt:
    """공급자가 돌려준 결과 영수증. 우리가 보낸 값을 되돌려야 증거가 됩니다."""

    outcome: ProviderOutcome
    external_ref: str | None
    reason_code: str | None
    content_hash: str | None
    client_token: str | None
    received_at: datetime


class GoogleReviewReplyPort(Protocol):
    """Google 사업 프로필 리뷰 답글. 리뷰 하나에 답글은 하나입니다."""

    def publish_reply(self, request: ProviderPublishRequest) -> ProviderReceipt: ...

    def update_reply(self, request: ProviderPublishRequest) -> ProviderReceipt:
        """이미 게시된 답글을 새 본문으로 고칩니다. `existing_external_ref` 가 있어야 합니다."""
        ...

    def delete_reply(self, request: ProviderWithdrawRequest) -> ProviderReceipt: ...


class MetaPublishingPort(Protocol):
    """Meta(Instagram, Facebook) 공통 게시 포트."""

    def publish(self, request: ProviderPublishRequest) -> ProviderReceipt:
        """즉시 게시하거나(`publish_at` 없음) 공급자 예약을 접수시킵니다."""
        ...

    def cancel(self, request: ProviderWithdrawRequest) -> ProviderReceipt:
        """공급자 예약을 취소합니다. 이미 게시된 글은 취소하지 못합니다."""
        ...


class ChannelTokenVaultPort(Protocol):
    """OAuth 위임 권한의 기록과 회수. 토큰 값은 이 포트를 지나지 않습니다.

    OAuth 콜백을 처리하는 인프라가 토큰을 비밀 저장소에 직접 쓰고, 이 포트에는 그 참조와 권한
    범위만 기록합니다. 회수하면 기록은 남고 상태가 `revoked` 가 되어 사용할 수 없게 읽힙니다.
    """

    def record_grant(
        self,
        tenant_id: str,
        *,
        connection_id: str,
        credential_ref: str,
        scopes: frozenset[str],
        granted_at: datetime,
        expires_at: datetime | None,
    ) -> TokenGrant: ...

    def find(self, tenant_id: str, connection_id: str) -> TokenGrant | None: ...

    def revoke(
        self, tenant_id: str, *, connection_id: str, reason_code: str, at: datetime
    ) -> TokenGrant: ...


class PublishingConnectionPort(Protocol):
    """매장과 채널의 연결을 찾습니다. 연결 설정(F049)이 만든 행을 읽는 어댑터가 구현합니다."""

    def find(
        self, tenant_id: str, *, store_id: str, channel: PublicationChannel
    ) -> ChannelConnection | None: ...


class ContentSourcePort(Protocol):
    """게시할 본문의 현재 버전. 초안 저장소가 구현합니다."""

    def current(
        self, tenant_id: str, content_ref: str, channel: PublicationChannel
    ) -> ContentVersion | None: ...


class PublicationLedgerPort(Protocol):
    """승인과 게시 기록. 모든 호출은 테넌트 범위 안에서만 보입니다."""

    def save_approval(self, approval: ContentApproval) -> None: ...

    def find_approval(self, tenant_id: str, approval_ref: str) -> ContentApproval | None: ...

    def insert_publication(self, record: PublicationRecord) -> tuple[PublicationRecord, bool]:
        """같은 `idempotency_key` 가 이미 있으면 기존 기록과 False 를 돌려주고 쓰지 않습니다."""
        ...

    def find_publication(self, tenant_id: str, publication_id: str) -> PublicationRecord | None: ...

    def find_by_idempotency_key(self, tenant_id: str, key: str) -> PublicationRecord | None: ...

    def save_publication(
        self, record: PublicationRecord, *, expected_state: PublicationState
    ) -> bool:
        """저장된 상태가 `expected_state` 일 때만 씁니다. 다르면 False 입니다(동시 변경)."""
        ...

    def list_for_content(
        self, tenant_id: str, content_ref: str, channel: PublicationChannel
    ) -> tuple[PublicationRecord, ...]: ...

    def list_due(self, tenant_id: str, now: datetime) -> tuple[PublicationRecord, ...]:
        """나갈 시각이 된 `internal_scheduled` 기록."""
        ...

    def list_stale_sending(
        self, tenant_id: str, *, now: datetime, older_than: timedelta
    ) -> tuple[PublicationRecord, ...]: ...
