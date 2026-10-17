"""외부 게시 use case (P71-F037 Google 리뷰 답글, F039 Meta 게시): 승인된 본문만 나간다.

공급자 어댑터는 고정 응답 대역이다. 실제 Google, Meta 호출은 없다. 시험은 규칙마다 두 가지를
함께 확인한다. 결과 상태, 그리고 공급자 대역이 불렸는지(불리지 않아야 하는 경우의 호출 수 0).

규칙
1. 점주가 승인한 본문 버전만 나간다. 승인 뒤 본문이 바뀌면 다시 승인해야 한다.
2. 같은 승인으로 두 번 게시하지 않는다(멱등).
3. 결과가 불명확하면 '확인 필요'로 남고 자동으로 다시 게시하지 않는다.
4. 연결이 해제되었거나 토큰이 회수되었거나 권한이 모자라면 게시하지 않는다.
5. 내부 예약, 공급자 예약, 실제 게시는 서로 다른 상태다. 내부 예약은 나가는 시각에 다시 확인한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

import pytest
from src.application.use_cases.channel_publishing import ChannelPublishing
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.channel_publication import (
    ApprovalNotFound,
    ApprovalStale,
    ContentChanged,
    ContentNotFound,
    ContentVersion,
    PreviousOutcomeUnresolved,
    ProviderNotReached,
    PublicationContent,
    PublicationNotFound,
    PublishingBlocked,
    UnsupportedOperation,
    WithdrawRejected,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.drivers.channel_publishing_stub import (
    InMemoryChannelTokenVault,
    InMemoryPublicationLedger,
    StubContentSource,
    StubGoogleReviewReplyAdapter,
    StubMetaPublishingAdapter,
    StubPublishingConnections,
    StubResponse,
)

TENANT, OTHER_TENANT, STORE = "tenant-1", "tenant-2", "store-1"
START = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)

OWNER = ProductIdentity(tenant_id=TENANT, actor_id="owner-1", role="owner")
HQ = ProductIdentity(tenant_id=TENANT, actor_id="hq-1", role="hq_admin")
OTHER_OWNER = ProductIdentity(tenant_id=OTHER_TENANT, actor_id="owner-9", role="owner")
NOT_ALLOWED = [
    ProductIdentity(tenant_id=TENANT, actor_id="sm-1", role="store_manager", store_id=STORE),
    ProductIdentity(tenant_id=TENANT, actor_id="st-1", role="staff", store_id=STORE),
    ProductIdentity(tenant_id=TENANT, actor_id="au-1", role="auditor"),
]

GOOGLE = "google_review_reply"
INSTAGRAM = "instagram_post"
FACEBOOK = "facebook_post"
SCOPE = {GOOGLE: "review_reply_write", INSTAGRAM: "post_publish", FACEBOOK: "post_publish"}


@dataclass
class World:
    now: datetime = START
    ledger: InMemoryPublicationLedger = field(default_factory=InMemoryPublicationLedger)
    content: StubContentSource = field(default_factory=StubContentSource)
    connections: StubPublishingConnections = field(default_factory=StubPublishingConnections)
    tokens: InMemoryChannelTokenVault = field(default_factory=InMemoryChannelTokenVault)
    google: StubGoogleReviewReplyAdapter = field(default_factory=StubGoogleReviewReplyAdapter)
    meta: StubMetaPublishingAdapter = field(default_factory=StubMetaPublishingAdapter)
    ids: Any = field(default_factory=lambda: count(1))

    def service(self) -> ChannelPublishing:
        return ChannelPublishing(
            ledger=self.ledger,
            content=self.content,
            connections=self.connections,
            tokens=self.tokens,
            google=self.google,
            meta=self.meta,
            clock=lambda: self.now,
            new_id=lambda: f"id-{next(self.ids)}",
        )

    def put(
        self,
        body: str = "방문해 주셔서 감사합니다.",
        *,
        version: int = 1,
        channel: str = GOOGLE,
        content_ref: str = "item:1",
        tenant: str = TENANT,
    ) -> ContentVersion:
        item = ContentVersion(
            tenant_id=tenant,
            store_id=STORE,
            channel=channel,  # type: ignore[arg-type]
            content_ref=content_ref,
            version=version,
            content=PublicationContent(body=body),
        )
        self.content.put(item)
        return item

    def connect(
        self,
        channel: str = GOOGLE,
        *,
        status: str = "active",
        scopes: frozenset[str] | None = None,
        expires_in: timedelta | None = timedelta(days=30),
        tenant: str = TENANT,
        connection_id: str = "conn-1",
    ) -> None:
        self.connections.set(
            tenant,
            store_id=STORE,
            channel=channel,
            connection_id=connection_id,
            status=status,
        )
        self.tokens.record_grant(
            tenant,
            connection_id=connection_id,
            credential_ref=f"cred://{tenant}/{connection_id}",
            scopes=scopes if scopes is not None else frozenset({SCOPE[channel]}),
            granted_at=self.now,
            expires_at=None if expires_in is None else self.now + expires_in,
        )

    def provider(self, channel: str) -> Any:
        return self.google if channel == GOOGLE else self.meta

    def provider_calls(self, channel: str = GOOGLE) -> int:
        return len(self.provider(channel).calls)


def _ready(
    channel: str = GOOGLE, body: str = "방문해 주셔서 감사합니다."
) -> tuple[World, Any, Any]:
    world = World()
    version = world.put(body, channel=channel)
    world.connect(channel)
    service = world.service()
    approval = service.approve(
        OWNER,
        content_ref=version.content_ref,
        channel=channel,
        version=version.version,
        content_hash=version.content_hash,
    )
    return world, service, approval


# ── 승인 ─────────────────────────────────────────────────────────────────────


def test_owner_and_head_office_can_approve_the_version_they_saw() -> None:
    world = World()
    version = world.put()
    for identity in (OWNER, HQ):
        approval = world.service().approve(
            identity,
            content_ref=version.content_ref,
            channel=GOOGLE,
            version=1,
            content_hash=version.content_hash,
        )
        assert approval.approved_by == identity.actor_id
        assert approval.content_hash == version.content_hash
        assert approval.version == 1
        assert approval.approved_at == START
        assert world.ledger.find_approval(TENANT, approval.approval_ref) == approval


@pytest.mark.parametrize("identity", NOT_ALLOWED, ids=lambda item: item.role)
def test_other_roles_cannot_approve_and_nothing_is_recorded(identity: ProductIdentity) -> None:
    world = World()
    version = world.put()
    with pytest.raises(PermissionDenied):
        world.service().approve(
            identity,
            content_ref="item:1",
            channel=GOOGLE,
            version=1,
            content_hash=version.content_hash,
        )
    assert world.ledger.approvals == {}


def test_approving_a_stale_screen_is_refused() -> None:
    # 점주가 화면에서 본 본문(v1)이 그사이 v2로 바뀌었다. 본 적 없는 본문을 승인하게 하지 않는다.
    world = World()
    seen = world.put("처음 본문입니다.")
    world.put("고친 본문입니다.", version=2)
    with pytest.raises(ContentChanged):
        world.service().approve(
            OWNER,
            content_ref="item:1",
            channel=GOOGLE,
            version=1,
            content_hash=seen.content_hash,
        )
    assert world.ledger.approvals == {}


def test_approving_the_right_number_with_a_wrong_hash_is_refused() -> None:
    world = World()
    world.put()
    with pytest.raises(ContentChanged):
        world.service().approve(
            OWNER, content_ref="item:1", channel=GOOGLE, version=1, content_hash="0" * 64
        )


def test_approving_missing_content_is_refused() -> None:
    with pytest.raises(ContentNotFound):
        World().service().approve(
            OWNER, content_ref="item:404", channel=GOOGLE, version=1, content_hash="0" * 64
        )


def test_content_of_another_tenant_is_not_visible_to_approve() -> None:
    world = World()
    other = world.put(tenant=OTHER_TENANT)
    with pytest.raises(ContentNotFound):
        world.service().approve(
            OWNER,
            content_ref="item:1",
            channel=GOOGLE,
            version=1,
            content_hash=other.content_hash,
        )


# ── 승인된 본문만 나간다 ─────────────────────────────────────────────────────


@pytest.mark.parametrize("channel", [GOOGLE, INSTAGRAM, FACEBOOK])
def test_an_approved_version_is_published_exactly_as_approved(channel: str) -> None:
    world, service, approval = _ready(channel)

    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="target-1")

    assert result.replayed is False
    assert result.record.state == "published"
    assert result.record.external_ref
    assert world.provider_calls(channel) == 1
    _, request = world.provider(channel).calls[0]
    assert request.body == "방문해 주셔서 감사합니다."
    assert request.content_hash == approval.content_hash
    assert request.client_token == result.record.publication_id
    assert request.credential_ref == f"cred://{TENANT}/conn-1"
    assert request.publish_at is None


def test_the_request_carries_a_credential_reference_never_a_token_value() -> None:
    world, service, approval = _ready()
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    _, request = world.google.calls[0]
    assert request.credential_ref.startswith("cred://")
    assert not hasattr(request, "access_token")
    assert not hasattr(request, "token")


@pytest.mark.parametrize("identity", NOT_ALLOWED, ids=lambda item: item.role)
def test_other_roles_cannot_publish(identity: ProductIdentity) -> None:
    world, service, approval = _ready()
    with pytest.raises(PermissionDenied):
        service.publish(identity, approval_ref=approval.approval_ref, target_ref="t")
    assert world.provider_calls() == 0
    assert world.ledger.publications == {}


def test_publishing_an_unknown_approval_calls_nothing() -> None:
    world, service, _ = _ready()
    with pytest.raises(ApprovalNotFound):
        service.publish(OWNER, approval_ref="approval-404", target_ref="t")
    assert world.provider_calls() == 0


def test_an_approval_of_another_tenant_is_not_found() -> None:
    world, service, approval = _ready()
    with pytest.raises(ApprovalNotFound):
        service.publish(OTHER_OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert world.provider_calls() == 0


def test_a_body_edited_after_approval_is_not_published() -> None:
    world, service, approval = _ready()
    world.put("승인 뒤에 몰래 고친 본문입니다.", version=2)

    with pytest.raises(ApprovalStale):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")

    assert world.provider_calls() == 0
    assert world.ledger.publications == {}


def test_the_same_text_under_a_new_version_number_needs_a_new_approval() -> None:
    world, service, approval = _ready()
    world.put("방문해 주셔서 감사합니다.", version=2)
    with pytest.raises(ApprovalStale):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert world.provider_calls() == 0


def test_editing_back_to_the_approved_text_is_still_a_new_version() -> None:
    world, service, approval = _ready()
    world.put("중간에 고친 본문입니다.", version=2)
    world.put("방문해 주셔서 감사합니다.", version=3)
    with pytest.raises(ApprovalStale):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert world.provider_calls() == 0


def test_a_new_approval_publishes_the_edited_text() -> None:
    world, service, old = _ready()
    edited = world.put("고친 본문입니다.", version=2)
    with pytest.raises(ApprovalStale):
        service.publish(OWNER, approval_ref=old.approval_ref, target_ref="t")

    fresh = service.approve(
        OWNER,
        content_ref="item:1",
        channel=GOOGLE,
        version=2,
        content_hash=edited.content_hash,
    )
    result = service.publish(OWNER, approval_ref=fresh.approval_ref, target_ref="t")

    assert result.record.state == "published"
    assert world.google.calls[0][1].body == "고친 본문입니다."


def test_missing_content_at_publish_time_is_not_published() -> None:
    world, service, approval = _ready()
    world.content.remove(TENANT, "item:1", GOOGLE)
    with pytest.raises(ContentNotFound):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert world.provider_calls() == 0


def test_a_blank_target_is_refused_before_anything_is_recorded() -> None:
    world, service, approval = _ready()
    with pytest.raises(InvalidValue):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="  ")
    assert world.provider_calls() == 0
    assert world.ledger.publications == {}


# ── 같은 승인으로 두 번 게시하지 않는다 ──────────────────────────────────────


def test_the_same_approval_never_publishes_twice() -> None:
    world, service, approval = _ready()
    first = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    second = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    third = service.publish(HQ, approval_ref=approval.approval_ref, target_ref="t")

    assert first.replayed is False
    assert second.replayed is True
    assert third.replayed is True
    assert second.record == first.record
    assert world.provider_calls() == 1
    assert len(world.ledger.publications) == 1


def test_a_replay_returns_the_stored_record_even_after_the_content_changed() -> None:
    world, service, approval = _ready()
    first = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    world.put("나중에 고친 본문입니다.", version=2)
    again = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert again.replayed is True
    assert again.record == first.record
    assert world.provider_calls() == 1


def test_a_lost_race_on_the_same_approval_does_not_call_the_provider() -> None:
    # 두 요청이 동시에 들어와 둘 다 '기록 없음'을 봤다고 가정한다. 먼저 기록한 쪽만 보낸다.
    world, service, approval = _ready()
    world.ledger.simulate_concurrent_insert_before_next_insert()
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert result.replayed is True
    assert world.provider_calls() == 0


def test_a_rejected_approval_is_not_retried_with_the_same_approval() -> None:
    world, service, approval = _ready()
    world.google.script = [StubResponse("rejected", reason_code="policy_violation")]
    first = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    again = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")

    assert first.record.state == "rejected"
    assert first.record.status_reason == "policy_violation"
    assert again.replayed is True
    assert world.provider_calls() == 1


# ── 결과가 불명확하면 확인 필요로 남는다 ─────────────────────────────────────


@pytest.mark.parametrize(
    "response",
    [
        StubResponse("unknown"),
        StubResponse("published", echo_hash="0" * 64),
        StubResponse("published", external_ref=""),
        StubResponse("scheduled"),
        TimeoutError("read timed out"),
        ConnectionResetError("connection reset"),
        RuntimeError("provider returned garbage"),
    ],
    ids=["unknown", "other_hash", "no_ref", "unexpected_schedule", "timeout", "reset", "garbage"],
)
def test_an_unclear_result_waits_for_a_check_and_is_never_resent(
    response: StubResponse | Exception,
) -> None:
    world, service, approval = _ready()
    world.google.script = [response]

    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert result.record.state == "needs_check"
    assert world.provider_calls() == 1

    again = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert again.replayed is True
    assert again.record.state == "needs_check"
    assert world.provider_calls() == 1  # 자동으로 다시 보내지 않았다


def test_a_failure_before_the_request_left_is_rejected_not_unclear() -> None:
    world, service, approval = _ready()
    world.google.script = [ProviderNotReached("credential could not be resolved")]
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert result.record.state == "rejected"
    assert result.record.status_reason == "not_sent"


def test_a_new_publication_of_content_with_an_unclear_result_is_blocked() -> None:
    world, service, approval = _ready()
    world.google.script = [StubResponse("unknown")]
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")

    edited = world.put("고친 본문입니다.", version=2)
    fresh = service.approve(
        OWNER, content_ref="item:1", channel=GOOGLE, version=2, content_hash=edited.content_hash
    )
    with pytest.raises(PreviousOutcomeUnresolved):
        service.publish(OWNER, approval_ref=fresh.approval_ref, target_ref="t")
    assert world.provider_calls() == 1


def test_a_stale_sending_record_becomes_needs_check_and_is_not_resent() -> None:
    # 보낸 뒤 결과를 기록하기 전에 프로세스가 죽었다. 보냈는지 알 수 없으므로 확인 필요다.
    world, service, approval = _ready()
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    stuck = replace(result.record, state="sending", external_ref=None, updated_at=START)
    world.ledger.force(stuck)
    world.now = START + timedelta(hours=2)

    recovered = service.recover_stale_sending(TENANT, older_than=timedelta(minutes=30))

    assert [item.state for item in recovered] == ["needs_check"]
    assert recovered[0].status_reason == "stale_sending"
    again = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert again.record.state == "needs_check"
    assert world.provider_calls() == 1


def test_a_recent_sending_record_is_left_alone() -> None:
    world, service, approval = _ready()
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    world.ledger.force(replace(result.record, state="sending", updated_at=START))
    world.now = START + timedelta(minutes=5)
    assert service.recover_stale_sending(TENANT, older_than=timedelta(minutes=30)) == ()


# ── 점주가 플랫폼에서 직접 확인한 결과 ───────────────────────────────────────


def _unclear() -> tuple[World, ChannelPublishing, Any]:
    world, service, approval = _ready()
    world.google.script = [StubResponse("unknown")]
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    return world, service, result.record


def test_the_owner_can_record_that_it_is_on_the_platform() -> None:
    world, service, record = _unclear()
    done = service.resolve_unknown(
        OWNER, publication_id=record.publication_id, outcome="published", external_ref="ext-77"
    )
    assert done.state == "published"
    assert done.external_ref == "ext-77"
    assert world.provider_calls() == 1  # 확인 기록은 공급자를 부르지 않는다


def test_a_manual_published_record_needs_the_platform_reference() -> None:
    _, service, record = _unclear()
    with pytest.raises(InvalidValue):
        service.resolve_unknown(
            OWNER, publication_id=record.publication_id, outcome="published", external_ref=None
        )


def test_not_published_stays_terminal_and_the_same_approval_does_not_resend() -> None:
    world, service, record = _unclear()
    done = service.resolve_unknown(
        OWNER, publication_id=record.publication_id, outcome="not_published", external_ref=None
    )
    assert done.state == "not_published"

    again = service.publish(OWNER, approval_ref=record.approval_ref, target_ref="t")
    assert again.replayed is True
    assert again.record.state == "not_published"
    assert world.provider_calls() == 1


def test_after_not_published_a_new_approval_may_publish() -> None:
    world, service, record = _unclear()
    service.resolve_unknown(
        OWNER, publication_id=record.publication_id, outcome="not_published", external_ref=None
    )
    version = world.content.current(TENANT, "item:1", GOOGLE)
    fresh = service.approve(
        OWNER,
        content_ref="item:1",
        channel=GOOGLE,
        version=version.version,
        content_hash=version.content_hash,
    )
    assert fresh.approval_ref != record.approval_ref

    result = service.publish(OWNER, approval_ref=fresh.approval_ref, target_ref="t")
    assert result.record.state == "published"
    assert world.provider_calls() == 2


def test_manual_resolution_only_applies_to_needs_check() -> None:
    world, service, approval = _ready()
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t").record
    with pytest.raises(IllegalTransition):
        service.resolve_unknown(
            OWNER,
            publication_id=published.publication_id,
            outcome="not_published",
            external_ref=None,
        )


@pytest.mark.parametrize("identity", NOT_ALLOWED, ids=lambda item: item.role)
def test_other_roles_cannot_record_a_manual_resolution(identity: ProductIdentity) -> None:
    _, service, record = _unclear()
    with pytest.raises(PermissionDenied):
        service.resolve_unknown(
            identity,
            publication_id=record.publication_id,
            outcome="not_published",
            external_ref=None,
        )


def test_an_unknown_manual_outcome_is_refused() -> None:
    _, service, record = _unclear()
    with pytest.raises(InvalidValue):
        service.resolve_unknown(
            OWNER, publication_id=record.publication_id, outcome="maybe", external_ref=None
        )


# ── 연결과 토큰 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["pending", "error", "revoked"])
def test_a_connection_that_is_not_active_blocks_publishing(status: str) -> None:
    world, service, approval = _ready()
    world.connect(GOOGLE, status=status)
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == f"connection_{status}"
    assert world.provider_calls() == 0
    assert world.ledger.publications == {}


def test_a_missing_connection_blocks_publishing() -> None:
    world = World()
    version = world.put()
    service = world.service()
    approval = service.approve(
        OWNER, content_ref="item:1", channel=GOOGLE, version=1, content_hash=version.content_hash
    )
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "not_connected"
    assert world.provider_calls() == 0


def test_a_connection_of_another_tenant_does_not_count() -> None:
    world = World()
    version = world.put()
    world.connect(GOOGLE, tenant=OTHER_TENANT)
    service = world.service()
    approval = service.approve(
        OWNER, content_ref="item:1", channel=GOOGLE, version=1, content_hash=version.content_hash
    )
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "not_connected"


def test_a_revoked_token_blocks_publishing_even_when_the_connection_is_active() -> None:
    world, service, approval = _ready()
    world.tokens.revoke(TENANT, connection_id="conn-1", reason_code="owner_revoked", at=START)
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "token_revoked"
    assert world.provider_calls() == 0


def test_an_expired_token_blocks_publishing() -> None:
    world, service, approval = _ready()
    world.now = START + timedelta(days=31)
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "token_expired"
    assert world.provider_calls() == 0


def test_a_missing_token_blocks_publishing() -> None:
    world, service, approval = _ready()
    world.tokens.forget(TENANT, "conn-1")
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "token_missing"


def test_a_token_without_the_channel_scope_blocks_publishing() -> None:
    world, service, approval = _ready()
    world.connect(GOOGLE, scopes=frozenset({"post_publish"}))  # Meta용 권한만 있다
    with pytest.raises(PublishingBlocked) as caught:
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert caught.value.reason == "scope_missing"
    assert world.provider_calls() == 0


def test_a_blocked_publish_can_be_retried_with_the_same_approval_after_reconnecting() -> None:
    # 막힌 요청은 기록을 남기지 않았으므로(보낸 적이 없다) 같은 승인으로 다시 시도할 수 있다.
    world, service, approval = _ready()
    world.connect(GOOGLE, status="revoked")
    with pytest.raises(PublishingBlocked):
        service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")

    world.connect(GOOGLE)
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="t")
    assert result.record.state == "published"
    assert world.provider_calls() == 1


def test_the_connection_is_looked_up_for_the_approved_store_and_channel() -> None:
    world, service, approval = _ready(INSTAGRAM)
    world.connect(GOOGLE, status="active", connection_id="conn-google")
    result = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="acct-1")
    assert result.record.connection_id == "conn-1"
    assert world.provider_calls(INSTAGRAM) == 1
    assert world.provider_calls(GOOGLE) == 0


# ── 내부 예약, 공급자 예약, 실제 게시 ────────────────────────────────────────


def test_an_internal_schedule_is_not_a_publication_and_calls_nothing() -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(hours=3)
    result = service.publish(
        OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when
    )
    assert result.record.state == "internal_scheduled"
    assert result.record.scheduled_for == when
    assert result.record.schedule_mode == "internal"
    assert result.record.external_ref is None
    assert world.provider_calls(INSTAGRAM) == 0


def test_a_schedule_in_the_past_is_refused() -> None:
    world, service, approval = _ready(INSTAGRAM)
    with pytest.raises(InvalidValue):
        service.publish(
            OWNER,
            approval_ref=approval.approval_ref,
            target_ref="acct-1",
            publish_at=START - timedelta(minutes=1),
        )
    assert world.ledger.publications == {}


def test_a_naive_schedule_time_is_refused() -> None:
    _, service, approval = _ready(INSTAGRAM)
    with pytest.raises(InvalidValue):
        service.publish(
            OWNER,
            approval_ref=approval.approval_ref,
            target_ref="acct-1",
            publish_at=datetime(2030, 1, 1, 9, 0),
        )


def test_the_same_approval_does_not_create_two_schedules() -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(hours=3)
    first = service.publish(
        OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when
    )
    second = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="acct-1",
        publish_at=when + timedelta(hours=1),
    )
    assert second.replayed is True
    assert second.record == first.record
    assert len(world.ledger.publications) == 1


def test_release_due_sends_only_what_is_due() -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(hours=3)
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when)

    world.now = START + timedelta(hours=2)
    assert service.release_due(TENANT) == ()
    assert world.provider_calls(INSTAGRAM) == 0

    world.now = when
    released = service.release_due(TENANT)
    assert [item.state for item in released] == ["published"]
    assert world.provider_calls(INSTAGRAM) == 1
    assert world.meta.calls[0][1].publish_at is None  # 내부 예약은 공급자에게 즉시 게시로 보낸다

    assert service.release_due(TENANT) == ()
    assert world.provider_calls(INSTAGRAM) == 1  # 두 번째 실행은 다시 보내지 않는다


def test_release_due_rechecks_the_content_at_send_time() -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(hours=3)
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when)
    world.put("예약 뒤에 고친 본문입니다.", version=2, channel=INSTAGRAM)

    world.now = when
    released = service.release_due(TENANT)

    assert [item.state for item in released] == ["cancelled"]
    assert released[0].status_reason == "approval_stale"
    assert world.provider_calls(INSTAGRAM) == 0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("connection_revoked", "connection_revoked"),
        ("connection_error", "connection_error"),
        ("token_revoked", "token_revoked"),
        ("token_expired", "token_expired"),
    ],
)
def test_release_due_rechecks_connection_and_token_at_send_time(change: str, reason: str) -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(days=2)
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when)

    if change.startswith("connection_"):
        world.connections.set(
            TENANT,
            store_id=STORE,
            channel=INSTAGRAM,
            connection_id="conn-1",
            status=change.removeprefix("connection_"),
        )
    elif change == "token_revoked":
        world.tokens.revoke(TENANT, connection_id="conn-1", reason_code="owner_revoked", at=START)
    else:
        world.tokens.record_grant(
            TENANT,
            connection_id="conn-1",
            credential_ref="cred://tenant-1/conn-1",
            scopes=frozenset({"post_publish"}),
            granted_at=START,
            expires_at=START + timedelta(hours=1),
        )

    world.now = when
    released = service.release_due(TENANT)

    assert [item.state for item in released] == ["cancelled"]
    assert released[0].status_reason == reason
    assert world.provider_calls(INSTAGRAM) == 0


def test_release_due_with_an_unclear_result_waits_for_a_check() -> None:
    world, service, approval = _ready(INSTAGRAM)
    when = START + timedelta(hours=1)
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="acct-1", publish_at=when)
    world.meta.script = [StubResponse("unknown")]
    world.now = when
    assert [item.state for item in service.release_due(TENANT)] == ["needs_check"]
    world.now = when + timedelta(hours=5)
    assert service.release_due(TENANT) == ()
    assert world.provider_calls(INSTAGRAM) == 1


def test_a_provider_schedule_is_not_a_publication_either() -> None:
    world, service, approval = _ready(FACEBOOK)
    when = START + timedelta(hours=3)
    result = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="page-1",
        publish_at=when,
        provider_side=True,
    )
    assert result.record.state == "provider_scheduled"
    assert result.record.schedule_mode == "provider"
    assert result.record.external_ref
    assert world.meta.calls[0][1].publish_at == when
    # 공급자 예약은 release_due 의 대상이 아니다. 우리가 다시 보내지 않는다.
    world.now = when + timedelta(hours=1)
    assert service.release_due(TENANT) == ()
    assert world.provider_calls(FACEBOOK) == 1


def test_provider_side_scheduling_is_only_for_meta() -> None:
    world, service, approval = _ready(GOOGLE)
    with pytest.raises(UnsupportedOperation):
        service.publish(
            OWNER,
            approval_ref=approval.approval_ref,
            target_ref="t",
            publish_at=START + timedelta(hours=1),
            provider_side=True,
        )
    assert world.provider_calls(GOOGLE) == 0


def test_provider_side_scheduling_needs_a_time() -> None:
    _, service, approval = _ready(FACEBOOK)
    with pytest.raises(InvalidValue):
        service.publish(
            OWNER, approval_ref=approval.approval_ref, target_ref="page-1", provider_side=True
        )


# ── 취소 ─────────────────────────────────────────────────────────────────────


def test_cancelling_an_internal_schedule_does_not_call_the_provider() -> None:
    world, service, approval = _ready(INSTAGRAM)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="acct-1",
        publish_at=START + timedelta(hours=3),
    ).record

    cancelled = service.cancel(OWNER, publication_id=scheduled.publication_id)

    assert cancelled.state == "cancelled"
    assert cancelled.status_reason == "owner_cancelled"
    assert world.provider_calls(INSTAGRAM) == 0
    world.now = START + timedelta(hours=4)
    assert service.release_due(TENANT) == ()


def test_cancelling_a_provider_schedule_asks_the_provider() -> None:
    world, service, approval = _ready(FACEBOOK)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="page-1",
        publish_at=START + timedelta(hours=3),
        provider_side=True,
    ).record

    cancelled = service.cancel(OWNER, publication_id=scheduled.publication_id)

    assert cancelled.state == "cancelled"
    assert [name for name, _ in world.meta.calls] == ["publish", "cancel"]
    assert world.meta.calls[1][1].external_ref == scheduled.external_ref


@pytest.mark.parametrize(
    "response",
    [
        StubResponse("unknown"),
        StubResponse("rejected", reason_code="already_published"),
        ConnectionResetError("reset"),
    ],
    ids=["unknown", "rejected", "reset"],
)
def test_a_cancel_that_is_not_confirmed_leaves_the_state_unclear(
    response: StubResponse | Exception,
) -> None:
    world, service, approval = _ready(FACEBOOK)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="page-1",
        publish_at=START + timedelta(hours=3),
        provider_side=True,
    ).record
    world.meta.script = [response]
    result = service.cancel(OWNER, publication_id=scheduled.publication_id)
    assert result.state == "needs_check"


def test_a_published_item_cannot_be_cancelled() -> None:
    world, service, approval = _ready(INSTAGRAM)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="a").record
    with pytest.raises(IllegalTransition):
        service.cancel(OWNER, publication_id=published.publication_id)
    assert world.provider_calls(INSTAGRAM) == 1


def test_cancelling_twice_is_not_an_error_and_does_nothing_more() -> None:
    world, service, approval = _ready(INSTAGRAM)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="a",
        publish_at=START + timedelta(hours=3),
    ).record
    first = service.cancel(OWNER, publication_id=scheduled.publication_id)
    second = service.cancel(OWNER, publication_id=scheduled.publication_id)
    assert second == first


@pytest.mark.parametrize("identity", NOT_ALLOWED, ids=lambda item: item.role)
def test_other_roles_cannot_cancel(identity: ProductIdentity) -> None:
    world, service, approval = _ready(INSTAGRAM)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="a",
        publish_at=START + timedelta(hours=3),
    ).record
    with pytest.raises(PermissionDenied):
        service.cancel(identity, publication_id=scheduled.publication_id)
    assert world.ledger.publications[scheduled.publication_id].state == "internal_scheduled"


def test_a_publication_of_another_tenant_cannot_be_cancelled() -> None:
    world, service, approval = _ready(INSTAGRAM)
    scheduled = service.publish(
        OWNER,
        approval_ref=approval.approval_ref,
        target_ref="a",
        publish_at=START + timedelta(hours=3),
    ).record
    with pytest.raises(PublicationNotFound):
        service.cancel(OTHER_OWNER, publication_id=scheduled.publication_id)


# ── 한 콘텐츠에 한 번만 게시, 구글 답글 수정과 삭제 ──────────────────────────


def test_a_meta_post_that_is_already_published_is_not_published_again() -> None:
    world, service, approval = _ready(INSTAGRAM)
    service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="a")
    edited = world.put("고친 본문입니다.", version=2, channel=INSTAGRAM)
    fresh = service.approve(
        OWNER, content_ref="item:1", channel=INSTAGRAM, version=2, content_hash=edited.content_hash
    )
    with pytest.raises(PreviousOutcomeUnresolved) as caught:
        service.publish(OWNER, approval_ref=fresh.approval_ref, target_ref="a")
    assert caught.value.reason == "already_published"
    assert world.provider_calls(INSTAGRAM) == 1


def test_a_second_google_version_updates_the_published_reply() -> None:
    world, service, first_approval = _ready(GOOGLE)
    first = service.publish(OWNER, approval_ref=first_approval.approval_ref, target_ref="r1").record
    edited = world.put("고친 답글입니다.", version=2)
    fresh = service.approve(
        OWNER, content_ref="item:1", channel=GOOGLE, version=2, content_hash=edited.content_hash
    )

    second = service.publish(OWNER, approval_ref=fresh.approval_ref, target_ref="r1")

    assert second.record.state == "published"
    assert second.record.operation == "update"
    assert second.record.previous_external_ref == first.external_ref
    assert [name for name, _ in world.google.calls] == ["publish_reply", "update_reply"]
    assert world.google.calls[1][1].existing_external_ref == first.external_ref
    assert world.google.calls[1][1].body == "고친 답글입니다."


def test_a_published_google_reply_can_be_deleted_by_the_owner() -> None:
    world, service, approval = _ready(GOOGLE)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="r1").record

    deleted = service.withdraw(OWNER, publication_id=published.publication_id)

    assert deleted.state == "deleted"
    assert [name for name, _ in world.google.calls] == ["publish_reply", "delete_reply"]
    assert world.google.calls[1][1].external_ref == published.external_ref


def test_a_rejected_delete_keeps_the_reply_published() -> None:
    world, service, approval = _ready(GOOGLE)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="r1").record
    world.google.script = [StubResponse("rejected", reason_code="not_allowed")]
    with pytest.raises(WithdrawRejected):
        service.withdraw(OWNER, publication_id=published.publication_id)
    assert world.ledger.publications[published.publication_id].state == "published"


def test_an_unclear_delete_waits_for_a_check() -> None:
    world, service, approval = _ready(GOOGLE)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="r1").record
    world.google.script = [TimeoutError("timed out")]
    result = service.withdraw(OWNER, publication_id=published.publication_id)
    assert result.state == "needs_check"
    with pytest.raises(IllegalTransition):
        service.withdraw(OWNER, publication_id=published.publication_id)
    assert world.provider_calls(GOOGLE) == 2  # 게시 1회, 삭제 1회. 삭제를 다시 보내지 않았다


def test_withdrawing_something_that_is_not_published_is_illegal() -> None:
    world, service, approval = _ready(GOOGLE)
    world.google.script = [StubResponse("unknown")]
    unclear = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="r1").record
    with pytest.raises(IllegalTransition):
        service.withdraw(OWNER, publication_id=unclear.publication_id)


def test_meta_posts_cannot_be_withdrawn_through_this_contract() -> None:
    world, service, approval = _ready(INSTAGRAM)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="a").record
    with pytest.raises(UnsupportedOperation):
        service.withdraw(OWNER, publication_id=published.publication_id)
    assert world.provider_calls(INSTAGRAM) == 1


@pytest.mark.parametrize("identity", NOT_ALLOWED, ids=lambda item: item.role)
def test_other_roles_cannot_withdraw(identity: ProductIdentity) -> None:
    world, service, approval = _ready(GOOGLE)
    published = service.publish(OWNER, approval_ref=approval.approval_ref, target_ref="r1").record
    with pytest.raises(PermissionDenied):
        service.withdraw(identity, publication_id=published.publication_id)
    assert world.provider_calls(GOOGLE) == 1
