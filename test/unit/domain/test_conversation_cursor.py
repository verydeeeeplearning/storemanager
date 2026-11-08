"""PLAN_68 K03: scoped, bounded pagination survives a new codec process."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.conversation_cursor import (
    ConversationActivityCursor,
    ConversationCursorCodec,
)

from test.unit.domain.test_manager_conversation_contracts import NOW, access, conversation

KEY = b"plan68-synthetic-cursor-signing-key"


def test_activity_cursor_has_its_own_purpose_and_current_private_scope():
    codec = ConversationCursorCodec(KEY)
    before = ConversationActivityCursor(NOW, NOW, f"note:{UUID(int=77)}")
    token = codec.encode_activity(conversation(), access(), before=before, limit=20, now=NOW)
    assert codec.decode_activity(token, conversation(), access(), limit=20, now=NOW) == before
    for granted, item, limit, time in (
        (replace(access(), role="hq_admin"), conversation(), 20, NOW),
        (access(), replace(conversation(), conversation_id=str(UUID(int=88))), 20, NOW),
        (access(), conversation(), 10, NOW),
        (access(), conversation(), 20, NOW + timedelta(minutes=10)),
    ):
        with pytest.raises(InvalidValue):
            codec.decode_activity(token, item, granted, limit=limit, now=time)
    with pytest.raises(InvalidValue):
        codec.decode_activity(issue(), conversation(), access(), limit=20, now=NOW)


def issue(**kwargs):
    return ConversationCursorCodec(KEY).encode(
        replace(conversation(), last_sequence=10),
        access(),
        after_sequence=5,
        high_watermark=10,
        now=NOW,
        limit=20,
        **kwargs,
    )


def test_signed_page_keeps_snapshot_when_new_messages_arrive():
    token = issue()
    page = ConversationCursorCodec(KEY).decode(
        token, replace(conversation(), last_sequence=12), access(), now=NOW, limit=20
    )
    assert (page.after_sequence, page.high_watermark) == (5, 10)


def test_changed_role_cannot_reuse_the_same_actor_and_store_cursor():
    with pytest.raises(InvalidValue):
        ConversationCursorCodec(KEY).decode(
            issue(),
            replace(conversation(), last_sequence=10),
            replace(access(), role="hq_admin"),
            now=NOW,
            limit=20,
        )


def test_cursor_tampering_and_wrong_key_are_rejected():
    token = issue()
    altered = ("A" if token[0] != "A" else "B") + token[1:]
    for candidate, codec in (
        (altered, ConversationCursorCodec(KEY)),
        (token, ConversationCursorCodec(b"another-synthetic-key-of-32-bytes")),
    ):
        with pytest.raises(InvalidValue):
            codec.decode(candidate, conversation(), access(), now=NOW, limit=20)


def test_revoked_membership_or_another_actor_cannot_reuse_a_cursor():
    from uuid import UUID

    for denied in (
        access(authorized_store_ids=frozenset()),
        access(actor_id=str(UUID(int=99))),
    ):
        with pytest.raises(PermissionDenied):
            ConversationCursorCodec(KEY).decode(issue(), conversation(), denied, now=NOW, limit=20)


def test_cursor_cannot_be_replayed_for_another_conversation_or_page_shape():
    from uuid import UUID

    for target, limit in (
        (replace(conversation(), conversation_id=str(UUID(int=99)), last_sequence=10), 20),
        (replace(conversation(), last_sequence=10), 21),
    ):
        with pytest.raises(InvalidValue):
            ConversationCursorCodec(KEY).decode(issue(), target, access(), now=NOW, limit=limit)


def test_expired_cursor_and_regressed_snapshot_require_a_fresh_page():
    for target, now in (
        (replace(conversation(), last_sequence=10), NOW + timedelta(minutes=15)),
        (replace(conversation(), last_sequence=9), NOW),
    ):
        with pytest.raises(InvalidValue):
            ConversationCursorCodec(KEY).decode(issue(), target, access(), now=now, limit=20)


def test_fractional_expiry_is_preserved_without_issuing_an_already_expired_cursor():
    target = replace(conversation(), last_sequence=10)
    token = issue(ttl=timedelta(milliseconds=500))
    codec = ConversationCursorCodec(KEY)
    assert codec.decode(token, target, access(), now=NOW, limit=20).high_watermark == 10
    assert (
        codec.decode(
            token, target, access(), now=NOW + timedelta(milliseconds=499), limit=20
        ).high_watermark
        == 10
    )
    with pytest.raises(InvalidValue):
        codec.decode(token, target, access(), now=NOW + timedelta(milliseconds=500), limit=20)


@pytest.mark.parametrize("token", ["", "a.b.c", "a." + "0" * 64, "x" * 2049])
def test_malformed_cursor_has_a_bounded_generic_failure(token):
    with pytest.raises(InvalidValue, match="invalid conversation cursor"):
        ConversationCursorCodec(KEY).decode(token, conversation(), access(), now=NOW, limit=20)


@pytest.mark.parametrize(
    "after,watermark,limit", [(11, 10, 20), (5, 11, 20), (-1, 10, 20), (5, 10, 0), (True, 10, 20)]
)
def test_invalid_sequence_boundaries_cannot_be_signed(after, watermark, limit):
    with pytest.raises(InvalidValue):
        ConversationCursorCodec(KEY).encode(
            replace(conversation(), last_sequence=10),
            access(),
            after_sequence=after,
            high_watermark=watermark,
            now=NOW,
            limit=limit,
        )


# PLAN_68 M1 재방문: 대화 목록 커서는 메시지 커서와 다른 용도이므로 서로 바꿔 쓸 수 없다.
def list_cursor(**kwargs):
    from src.domain.services.conversation_cursor import ConversationListCursor

    return ConversationCursorCodec(KEY).encode_list(
        access(),
        before=ConversationListCursor(NOW - timedelta(hours=1), conversation().conversation_id),
        now=NOW,
        limit=20,
        **kwargs,
    )


def test_list_cursor_round_trips_the_last_seen_conversation():
    page = ConversationCursorCodec(KEY).decode_list(list_cursor(), access(), now=NOW, limit=20)
    assert page.before_updated_at == NOW - timedelta(hours=1)
    assert page.before_conversation_id == conversation().conversation_id


def test_list_and_message_cursors_cannot_be_exchanged():
    codec = ConversationCursorCodec(KEY)
    with pytest.raises(InvalidValue):
        codec.decode(list_cursor(), conversation(), access(), now=NOW, limit=20)
    with pytest.raises(InvalidValue):
        codec.decode_list(issue(), access(), now=NOW, limit=20)


def test_list_cursor_is_bound_to_actor_scope_page_shape_and_lifetime():
    from uuid import UUID

    codec = ConversationCursorCodec(KEY)
    for denied, limit, now in (
        (access(actor_id=str(UUID(int=99))), 20, NOW),
        (access(authorized_store_ids=frozenset()), 20, NOW),
        (access(), 21, NOW),
        (access(), 20, NOW + timedelta(minutes=15)),
    ):
        with pytest.raises(InvalidValue):
            codec.decode_list(list_cursor(), denied, now=now, limit=limit)


@pytest.mark.parametrize("token", ["", "a.b", "x" * 2049])
def test_malformed_list_cursor_has_a_bounded_generic_failure(token):
    with pytest.raises(InvalidValue, match="invalid conversation cursor"):
        ConversationCursorCodec(KEY).decode_list(token, access(), now=NOW, limit=20)
