"""외부 게시 대역 어댑터와 메모리 저장소 (P71-F037 Google 리뷰 답글, F039 Meta 게시).

실제 Google 사업 프로필 API 접근 승인과 Meta 앱 심사가 끝나기 전에 계약을 시험하기 위한 대역이다.
네트워크 호출, 토큰 저장, OAuth 앱 등록은 하지 않는다. 실제 공급자 어댑터는 이 파일에 섞지 않고
승인 뒤에 새 모듈로 만든다.

## 운영에서는 만들어지지 않는다

대역이 운영에서 돌면 실제로 올라가지 않은 답글과 게시물이 '게시됨'으로 기록된다. 점주는 글이
올라갔다고 믿는데 플랫폼에는 없다. 그래서 모든 대역은 생성 시점에 `APP_ENV=prod` 를 거부한다.
호출 시점이 아니라 생성 시점인 이유는, 조립이 성공하면 그 프로세스는 이미 '게시 가능한 서버'로
기동한 뒤이기 때문이다(`onboarding_mock.py` 의 선례와 같다).

## 고정 응답과 스크립트

기본 응답은 요청을 그대로 되돌리는 성공 영수증이다. `script` 에 `StubResponse` 나 예외를 넣으면 호출
순서대로 하나씩 소비하고, 다 쓰면 기본 응답으로 돌아간다. 영수증 해시나 토큰을 일부러 틀리게 하거나
`unknown` 을 돌려주는 식으로 불명확한 결과를 재현할 수 있다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any, Final

from src.domain.entities.channel_publication import (
    ContentApproval,
    ContentVersion,
    PublicationRecord,
    TokenGrantNotFound,
    require_credential_ref,
)
from src.domain.interfaces.ports.channel_publishing import (
    ChannelConnection,
    ConnectionState,
    ProviderOutcome,
    ProviderPublishRequest,
    ProviderReceipt,
    ProviderWithdrawRequest,
    PublicationChannel,
    PublicationState,
    TokenGrant,
)
from src.infrastructure.app_env import is_prod

AUTO: Final[Any] = object()


class MockPublishingAdapterInProduction(RuntimeError):
    """대역이 운영에서 조립되려 했다. 기동을 막는다."""


def _refuse_in_prod(what: str, env: Mapping[str, str] | None) -> None:
    if is_prod(env):
        raise MockPublishingAdapterInProduction(
            f"{what} is a stub and must not run with APP_ENV=prod"
        )


@dataclass(frozen=True)
class StubResponse:
    """스크립트 한 칸. `AUTO` 인 칸은 요청에서 채운다."""

    outcome: ProviderOutcome
    reason_code: str | None = None
    external_ref: Any = AUTO
    echo_hash: Any = AUTO
    echo_token: Any = AUTO


class _ScriptedAdapter:
    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        script: Sequence[StubResponse | Exception] = (),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        _refuse_in_prod(type(self).__name__, env)
        self.script: list[StubResponse | Exception] = list(script)
        self.calls: list[tuple[str, Any]] = []
        self._clock = clock or (lambda: datetime.now(UTC))
        self._serial = count(1)

    def _respond(
        self,
        method: str,
        request: ProviderPublishRequest | ProviderWithdrawRequest,
        *,
        default_outcome: ProviderOutcome,
        default_ref: str | None,
    ) -> ProviderReceipt:
        self.calls.append((method, request))
        item = self.script.pop(0) if self.script else StubResponse(default_outcome)
        if isinstance(item, Exception):
            raise item
        auto_ref = default_ref if item.outcome in _HAS_REFERENCE else None
        content_hash = getattr(request, "content_hash", None)
        return ProviderReceipt(
            outcome=item.outcome,
            external_ref=auto_ref if item.external_ref is AUTO else item.external_ref,
            reason_code=item.reason_code,
            content_hash=content_hash if item.echo_hash is AUTO else item.echo_hash,
            client_token=request.client_token if item.echo_token is AUTO else item.echo_token,
            received_at=self._clock(),
        )

    def _new_ref(self, prefix: str) -> str:
        return f"{prefix}-{next(self._serial)}"


_HAS_REFERENCE: Final = frozenset({"published", "scheduled", "cancelled", "deleted"})


class StubGoogleReviewReplyAdapter(_ScriptedAdapter):
    """`GoogleReviewReplyPort` 대역."""

    def publish_reply(self, request: ProviderPublishRequest) -> ProviderReceipt:
        return self._respond(
            "publish_reply",
            request,
            default_outcome="published",
            default_ref=self._new_ref("stub-google-reply"),
        )

    def update_reply(self, request: ProviderPublishRequest) -> ProviderReceipt:
        return self._respond(
            "update_reply",
            request,
            default_outcome="published",
            default_ref=request.existing_external_ref or self._new_ref("stub-google-reply"),
        )

    def delete_reply(self, request: ProviderWithdrawRequest) -> ProviderReceipt:
        return self._respond(
            "delete_reply", request, default_outcome="deleted", default_ref=request.external_ref
        )


class StubMetaPublishingAdapter(_ScriptedAdapter):
    """`MetaPublishingPort` 대역. 예약 시각이 있으면 기본 응답이 `scheduled` 영수증이다."""

    def publish(self, request: ProviderPublishRequest) -> ProviderReceipt:
        return self._respond(
            "publish",
            request,
            default_outcome="scheduled" if request.publish_at is not None else "published",
            default_ref=self._new_ref("stub-meta-post"),
        )

    def cancel(self, request: ProviderWithdrawRequest) -> ProviderReceipt:
        return self._respond(
            "cancel", request, default_outcome="cancelled", default_ref=request.external_ref
        )


class InMemoryChannelTokenVault:
    """`ChannelTokenVaultPort` 메모리 구현. 참조와 권한 범위만 담고 토큰 값은 받지 못한다."""

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("InMemoryChannelTokenVault", env)
        self._grants: dict[tuple[str, str], TokenGrant] = {}
        self.revocation_reasons: dict[tuple[str, str], str] = {}

    def record_grant(
        self,
        tenant_id: str,
        *,
        connection_id: str,
        credential_ref: str,
        scopes: frozenset[str],
        granted_at: datetime,
        expires_at: datetime | None,
    ) -> TokenGrant:
        grant = TokenGrant(
            connection_id=connection_id,
            credential_ref=require_credential_ref(credential_ref),
            scopes=frozenset(scopes),
            state="valid",
            granted_at=granted_at,
            expires_at=expires_at,
            revoked_at=None,
        )
        self._grants[(tenant_id, connection_id)] = grant
        self.revocation_reasons.pop((tenant_id, connection_id), None)
        return grant

    def find(self, tenant_id: str, connection_id: str) -> TokenGrant | None:
        return self._grants.get((tenant_id, connection_id))

    def revoke(
        self, tenant_id: str, *, connection_id: str, reason_code: str, at: datetime
    ) -> TokenGrant:
        grant = self._grants.get((tenant_id, connection_id))
        if grant is None:
            raise TokenGrantNotFound("no grant for this connection")
        if grant.state == "revoked":
            return grant
        revoked = replace(grant, state="revoked", revoked_at=at)
        self._grants[(tenant_id, connection_id)] = revoked
        self.revocation_reasons[(tenant_id, connection_id)] = reason_code
        return revoked

    def forget(self, tenant_id: str, connection_id: str) -> None:
        """시험용: 기록 자체가 없는 상태를 만든다."""
        self._grants.pop((tenant_id, connection_id), None)


class StubPublishingConnections:
    """`PublishingConnectionPort` 대역. 시험이 정한 연결 상태를 그대로 돌려준다."""

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("StubPublishingConnections", env)
        self._rows: dict[tuple[str, str, str], ChannelConnection] = {}

    def set(
        self,
        tenant_id: str,
        *,
        store_id: str,
        channel: PublicationChannel,
        connection_id: str,
        status: ConnectionState,
    ) -> None:
        self._rows[(tenant_id, store_id, channel)] = ChannelConnection(
            connection_id=connection_id, store_id=store_id, channel=channel, status=status
        )

    def find(
        self, tenant_id: str, *, store_id: str, channel: PublicationChannel
    ) -> ChannelConnection | None:
        return self._rows.get((tenant_id, store_id, channel))


class StubContentSource:
    """`ContentSourcePort` 대역. 마지막에 넣은 버전이 현재 본문이다."""

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("StubContentSource", env)
        self._current: dict[tuple[str, str, str], ContentVersion] = {}

    def put(self, version: ContentVersion) -> None:
        self._current[(version.tenant_id, version.content_ref, version.channel)] = version

    def remove(self, tenant_id: str, content_ref: str, channel: PublicationChannel) -> None:
        self._current.pop((tenant_id, content_ref, channel), None)

    def current(
        self, tenant_id: str, content_ref: str, channel: PublicationChannel
    ) -> ContentVersion | None:
        return self._current.get((tenant_id, content_ref, channel))


class InMemoryPublicationLedger:
    """`PublicationLedgerPort` 메모리 구현. 모든 조회는 테넌트로 거른다."""

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("InMemoryPublicationLedger", env)
        self.approvals: dict[str, ContentApproval] = {}
        self.publications: dict[str, PublicationRecord] = {}
        self._race_pending = False

    def save_approval(self, approval: ContentApproval) -> None:
        self.approvals[approval.approval_ref] = approval

    def find_approval(self, tenant_id: str, approval_ref: str) -> ContentApproval | None:
        approval = self.approvals.get(approval_ref)
        return approval if approval is not None and approval.tenant_id == tenant_id else None

    def simulate_concurrent_insert_before_next_insert(self) -> None:
        """시험용: 다음 `insert_publication` 직전에 다른 실행기가 같은 키로 먼저 기록한다."""
        self._race_pending = True

    def insert_publication(self, record: PublicationRecord) -> tuple[PublicationRecord, bool]:
        existing = self.find_by_idempotency_key(record.tenant_id, record.idempotency_key)
        if existing is not None:
            return existing, False
        if self._race_pending:
            self._race_pending = False
            winner = replace(record, publication_id=f"{record.publication_id}-winner")
            self.publications[winner.publication_id] = winner
            return winner, False
        self.publications[record.publication_id] = record
        return record, True

    def find_publication(self, tenant_id: str, publication_id: str) -> PublicationRecord | None:
        record = self.publications.get(publication_id)
        return record if record is not None and record.tenant_id == tenant_id else None

    def find_by_idempotency_key(self, tenant_id: str, key: str) -> PublicationRecord | None:
        for record in self.publications.values():
            if record.tenant_id == tenant_id and record.idempotency_key == key:
                return record
        return None

    def save_publication(
        self, record: PublicationRecord, *, expected_state: PublicationState
    ) -> bool:
        stored = self.publications.get(record.publication_id)
        if stored is None or stored.tenant_id != record.tenant_id or stored.state != expected_state:
            return False
        self.publications[record.publication_id] = record
        return True

    def force(self, record: PublicationRecord) -> None:
        """시험용: 상태를 검사 없이 덮어쓴다."""
        self.publications[record.publication_id] = record

    def list_for_content(
        self, tenant_id: str, content_ref: str, channel: PublicationChannel
    ) -> tuple[PublicationRecord, ...]:
        return tuple(
            record
            for record in self.publications.values()
            if record.tenant_id == tenant_id
            and record.content_ref == content_ref
            and record.channel == channel
        )

    def list_due(self, tenant_id: str, now: datetime) -> tuple[PublicationRecord, ...]:
        return tuple(
            record
            for record in self.publications.values()
            if record.tenant_id == tenant_id
            and record.state == "internal_scheduled"
            and record.scheduled_for is not None
            and record.scheduled_for <= now
        )

    def list_stale_sending(
        self, tenant_id: str, *, now: datetime, older_than: timedelta
    ) -> tuple[PublicationRecord, ...]:
        return tuple(
            record
            for record in self.publications.values()
            if record.tenant_id == tenant_id
            and record.state == "sending"
            and record.updated_at <= now - older_than
        )
