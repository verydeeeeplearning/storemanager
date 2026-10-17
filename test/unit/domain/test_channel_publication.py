"""외부 게시 규칙 (P71-F037 Google 리뷰 답글, F039 Meta 게시): 본문 버전, 승인 범위, 게시 상태.

순수 규칙만 시험한다. 핵심 불변식은 네 가지다.
1. 승인은 (채널, 본문 번호, 본문 해시)가 모두 같을 때만 그 본문을 덮는다.
2. 실제 게시로 치는 상태는 `published` 하나뿐이다. 내부 예약과 공급자 예약은 게시가 아니다.
3. 외부로 보내기 시작하는 길은 `internal_scheduled`(또는 새로 만들 때의 `sending`) 하나뿐이다.
   결과가 불명확한 `needs_check` 에서 `sending` 으로 돌아가는 길은 없다.
4. `needs_check` 를 벗어나는 길은 점주가 플랫폼에서 직접 확인한 결과 기록뿐이다.
"""

from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import get_args

import pytest
from src.domain.entities.channel_publication import (
    CHANNEL_REQUIRED_SCOPE,
    PUBLICATION_ROLES,
    ContentApproval,
    ContentVersion,
    ProviderNotReached,
    PublicationContent,
    PublicationEvent,
    PublicationRecord,
    apply_event,
    interpret_publish_receipt,
    is_published,
    new_publication,
    next_state,
    require_credential_ref,
    token_blocker,
)
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.interfaces.ports.channel_publishing import (
    ProviderReceipt,
    PublicationChannel,
    PublicationState,
    TokenGrant,
)

TENANT, STORE = "tenant-1", "store-1"
NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
STATES = get_args(PublicationState)
CHANNELS = get_args(PublicationChannel)
EVENTS = get_args(PublicationEvent)


def _content(body: str = "방문해 주셔서 감사합니다.", **kwargs: object) -> PublicationContent:
    return PublicationContent(body=body, **kwargs)  # type: ignore[arg-type]


def _version(
    version: int = 1,
    channel: str = "google_review_reply",
    content: PublicationContent | None = None,
) -> ContentVersion:
    return ContentVersion(
        tenant_id=TENANT,
        store_id=STORE,
        channel=channel,  # type: ignore[arg-type]
        content_ref="review:r1",
        version=version,
        content=content or _content(),
    )


def _approval(version: ContentVersion) -> ContentApproval:
    return ContentApproval(
        approval_ref="approval-1",
        tenant_id=version.tenant_id,
        store_id=version.store_id,
        channel=version.channel,
        content_ref=version.content_ref,
        version=version.version,
        content_hash=version.content_hash,
        approved_by="owner-1",
        approved_at=NOW,
    )


def _record(state: str = "sending", **kwargs: object) -> PublicationRecord:
    base = new_publication(
        publication_id="pub-1",
        approval=_approval(_version()),
        connection_id="conn-1",
        target_ref="reviews/r1",
        operation="publish",
        state="sending",
        scheduled_for=None,
        schedule_mode=None,
        previous_external_ref=None,
        at=NOW,
    )
    changes: dict[str, object] = {"state": state, **kwargs}
    return replace(base, **changes)  # type: ignore[arg-type]


# ── 본문과 해시 ──────────────────────────────────────────────────────────────


def test_content_hash_is_stable_and_changes_with_any_part_of_the_content() -> None:
    base = _version().content_hash
    assert base == _version().content_hash
    assert len(base) == 64

    changed = [
        _version(content=_content("방문해 주셔서 감사합니다")),  # 마침표 하나
        _version(content=_content("방문해 주셔서 감사합니다. ")),  # 뒤 공백
        _version(content=_content(hashtags=("#감사",))),
        _version(content=_content(media_refs=("media://a",))),
    ]
    assert len({base, *(item.content_hash for item in changed)}) == 5


def test_hashtag_order_is_part_of_the_content() -> None:
    first = _content(hashtags=("#a", "#b"))
    second = _content(hashtags=("#b", "#a"))
    assert _version(content=first).content_hash != _version(content=second).content_hash


def test_a_blank_body_is_not_publishable() -> None:
    with pytest.raises(InvalidValue):
        _content("   ")


def test_body_longer_than_the_service_limit_is_refused_per_channel() -> None:
    with pytest.raises(InvalidValue):
        _version(channel="instagram_post", content=_content("가" * 2201))
    # 같은 길이라도 한도가 더 큰 채널에서는 통과한다. 한도는 채널마다 다르다.
    assert _version(channel="facebook_post", content=_content("가" * 2201)).version == 1


def test_version_numbers_start_at_one() -> None:
    with pytest.raises(InvalidValue):
        _version(version=0)


# ── 승인 범위 ────────────────────────────────────────────────────────────────


def test_an_approval_covers_exactly_the_version_it_was_given_for() -> None:
    version = _version()
    assert _approval(version).covers(version)


@pytest.mark.parametrize(
    "other",
    [
        _version(content=_content("다른 문장입니다.")),  # 본문 변경
        _version(version=2),  # 같은 문장이어도 번호가 다르면 새 본문이다
        _version(channel="instagram_post"),  # 채널이 다르다
    ],
    ids=["body_changed", "version_bumped_same_text", "other_channel"],
)
def test_an_approval_does_not_cover_any_other_version(other: ContentVersion) -> None:
    assert not _approval(_version()).covers(other)


def test_an_approval_does_not_cover_another_content_or_tenant() -> None:
    version = _version()
    assert not _approval(version).covers(replace(version, content_ref="review:r2"))
    assert not _approval(version).covers(replace(version, tenant_id="tenant-2"))
    assert not _approval(version).covers(replace(version, store_id="store-2"))


def test_only_owner_and_head_office_may_approve_or_publish() -> None:
    assert PUBLICATION_ROLES == frozenset({"owner", "hq_admin"})


# ── 상태 전이 ────────────────────────────────────────────────────────────────


def test_only_the_published_state_counts_as_a_real_publication() -> None:
    assert [state for state in STATES if is_published(state)] == ["published"]


def test_internal_and_provider_schedules_are_not_publications() -> None:
    assert "internal_scheduled" in STATES
    assert "provider_scheduled" in STATES
    assert not is_published("internal_scheduled")
    assert not is_published("provider_scheduled")


def test_sending_can_only_start_from_an_internal_schedule() -> None:
    starts = [
        state for state in STATES if any(_try_next(state, event) == "sending" for event in EVENTS)
    ]
    assert starts == ["internal_scheduled"]


def test_an_unclear_result_never_goes_back_to_sending() -> None:
    reachable = {_try_next("needs_check", event) for event in EVENTS} - {None}
    assert reachable == {"published", "not_published"}


def test_needs_check_is_left_only_by_a_manual_check() -> None:
    leaving = [event for event in EVENTS if _try_next("needs_check", event) is not None]
    assert sorted(leaving) == ["manual_not_published", "manual_published"]


def test_terminal_states_have_no_way_out() -> None:
    for state in ("rejected", "cancelled", "deleted", "not_published"):
        assert all(_try_next(state, event) is None for event in EVENTS), state


def test_a_published_item_can_only_be_deleted_or_checked() -> None:
    reachable = {_try_next("published", event) for event in EVENTS} - {None}
    assert reachable == {"deleted", "needs_check"}


_EXPECTED_TRANSITIONS = {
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


def test_the_transition_table_is_exactly_the_documented_one() -> None:
    actual = {
        (state, event): _try_next(state, event)
        for state, event in itertools.product(STATES, EVENTS)
        if _try_next(state, event) is not None
    }
    assert actual == _EXPECTED_TRANSITIONS


def test_every_other_combination_is_an_illegal_transition() -> None:
    for state, event in itertools.product(STATES, EVENTS):
        if (state, event) not in _EXPECTED_TRANSITIONS:
            with pytest.raises(IllegalTransition):
                next_state(state, event)


def _try_next(state: str, event: str) -> str | None:
    try:
        return next_state(state, event)  # type: ignore[arg-type]
    except IllegalTransition:
        return None


def test_apply_event_keeps_identity_and_records_time_and_reason() -> None:
    later = NOW + timedelta(minutes=1)
    done = apply_event(
        _record("sending"), "provider_published", at=later, external_ref="ext-1", reason=None
    )
    assert done.state == "published"
    assert done.external_ref == "ext-1"
    assert done.updated_at == later
    assert done.publication_id == "pub-1"
    assert done.idempotency_key == "publish:approval-1"
    assert done.content_hash == _version().content_hash


def test_new_publication_starts_only_as_sending_or_internal_schedule() -> None:
    for state in STATES:
        if state in ("sending", "internal_scheduled"):
            continue
        with pytest.raises(InvalidValue):
            new_publication(
                publication_id="p",
                approval=_approval(_version()),
                connection_id="c",
                target_ref="t",
                operation="publish",
                state=state,  # type: ignore[arg-type]
                scheduled_for=None,
                schedule_mode=None,
                previous_external_ref=None,
                at=NOW,
            )


def test_an_internal_schedule_needs_a_future_time_and_a_mode() -> None:
    with pytest.raises(InvalidValue):
        new_publication(
            publication_id="p",
            approval=_approval(_version()),
            connection_id="c",
            target_ref="t",
            operation="publish",
            state="internal_scheduled",
            scheduled_for=None,
            schedule_mode="internal",
            previous_external_ref=None,
            at=NOW,
        )


# ── 공급자 영수증 해석 ───────────────────────────────────────────────────────


def _receipt(outcome: str = "published", **kwargs: object) -> ProviderReceipt:
    values: dict[str, object] = {
        "outcome": outcome,
        "external_ref": "ext-1",
        "reason_code": None,
        "content_hash": _version().content_hash,
        "client_token": "pub-1",
        "received_at": NOW,
    }
    values.update(kwargs)
    return ProviderReceipt(**values)  # type: ignore[arg-type]


def _interpret(
    receipt: ProviderReceipt, *, scheduled: bool = False
) -> tuple[str, str | None, str | None]:
    return interpret_publish_receipt(
        receipt,
        content_hash=_version().content_hash,
        client_token="pub-1",
        expect_schedule=scheduled,
    )


def test_a_matching_published_receipt_is_a_publication() -> None:
    assert _interpret(_receipt()) == ("provider_published", "ext-1", None)


def test_a_scheduled_receipt_is_a_provider_schedule_not_a_publication() -> None:
    event, ref, _ = _interpret(_receipt("scheduled"), scheduled=True)
    assert (event, ref) == ("provider_scheduled", "ext-1")


def test_a_scheduled_receipt_for_an_immediate_request_is_unclear() -> None:
    assert _interpret(_receipt("scheduled"), scheduled=False)[0] == "outcome_unknown"


def test_a_published_receipt_for_a_scheduled_request_is_unclear() -> None:
    # 예약을 요청했는데 이미 게시됐다고 답하면, 예약 시각 전에 올라갔을 수 있다. 확인이 필요하다.
    assert _interpret(_receipt("published"), scheduled=True)[0] == "outcome_unknown"


@pytest.mark.parametrize(
    "receipt",
    [
        _receipt(content_hash="0" * 64),
        _receipt(content_hash=None),
        _receipt(client_token="someone-else"),
        _receipt(external_ref=None),
        _receipt(external_ref="   "),
        _receipt("cancelled"),
        _receipt("unknown"),
    ],
    ids=[
        "other_hash",
        "no_hash_echo",
        "other_token",
        "no_external_ref",
        "blank_external_ref",
        "unexpected_outcome",
        "unknown",
    ],
)
def test_a_receipt_that_does_not_prove_the_approved_publication_is_unclear(
    receipt: ProviderReceipt,
) -> None:
    assert _interpret(receipt)[0] == "outcome_unknown"


def test_a_rejected_receipt_keeps_its_reason_code() -> None:
    event, ref, reason = _interpret(_receipt("rejected", external_ref=None, reason_code="policy"))
    assert (event, ref, reason) == ("provider_rejected", None, "policy")


def test_a_rejected_receipt_without_a_valid_reason_code_gets_a_generic_one() -> None:
    assert _interpret(_receipt("rejected", reason_code="Not A Code!"))[2] == "provider_rejected"
    assert _interpret(_receipt("rejected", reason_code=None))[2] == "provider_rejected"


def test_provider_not_reached_is_a_domain_error() -> None:
    from src.domain.errors import DomainError

    assert issubclass(ProviderNotReached, DomainError)


# ── 자격 증명 참조와 토큰 ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "value",
    ["", "cred://", "ya29.a0AfH6SMBx", "EAAB-raw-token-value", "cred:// spaced", "http://x"],
)
def test_only_an_opaque_credential_reference_is_accepted(value: str) -> None:
    with pytest.raises(InvalidValue):
        require_credential_ref(value)


def test_a_credential_reference_is_returned_unchanged() -> None:
    assert (
        require_credential_ref("cred://tenant-1/google/conn-1") == "cred://tenant-1/google/conn-1"
    )


def _grant(**kwargs: object) -> TokenGrant:
    values: dict[str, object] = {
        "connection_id": "conn-1",
        "credential_ref": "cred://t/conn-1",
        "scopes": frozenset({"review_reply_write"}),
        "state": "valid",
        "granted_at": NOW - timedelta(days=1),
        "expires_at": NOW + timedelta(days=1),
        "revoked_at": None,
    }
    values.update(kwargs)
    return TokenGrant(**values)  # type: ignore[arg-type]


def test_a_valid_grant_with_the_channel_scope_does_not_block() -> None:
    assert token_blocker(_grant(), "google_review_reply", NOW) is None


@pytest.mark.parametrize(
    ("grant", "reason"),
    [
        (None, "token_missing"),
        (_grant(state="revoked", revoked_at=NOW), "token_revoked"),
        (_grant(state="expired"), "token_expired"),
        (_grant(expires_at=NOW), "token_expired"),  # 기록은 valid 여도 만료 시각이 지났다
        (_grant(expires_at=NOW - timedelta(seconds=1)), "token_expired"),
        (_grant(scopes=frozenset()), "scope_missing"),
        (_grant(scopes=frozenset({"post_publish"})), "scope_missing"),  # 다른 채널의 권한
    ],
)
def test_a_missing_revoked_expired_or_underscoped_grant_blocks(
    grant: TokenGrant | None, reason: str
) -> None:
    assert token_blocker(grant, "google_review_reply", NOW) == reason


def test_each_channel_names_the_one_scope_it_needs() -> None:
    assert set(CHANNEL_REQUIRED_SCOPE) == set(CHANNELS)
    assert CHANNEL_REQUIRED_SCOPE["google_review_reply"] == "review_reply_write"
    assert CHANNEL_REQUIRED_SCOPE["instagram_post"] == "post_publish"
    assert CHANNEL_REQUIRED_SCOPE["facebook_post"] == "post_publish"
