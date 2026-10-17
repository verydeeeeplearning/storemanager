"""공급자 연결 상태 모델 (P71-F049 L2): 대기, 확인됨, 오류, 해제와 전이.

순수 규칙만 시험한다. 핵심 불변식은 세 가지다.
1. 수신을 받는 상태는 `active`(확인됨) 하나뿐이다.
2. 점주가 하는 일(추가, 수정, 해제)은 `active` 를 만들 수 없다. `active` 는 공급자 자격 확인
   결과(`verified`)만 만든다.
3. 해제(`revoked`)에서 되돌아가는 길은 재연결(`reconnected` → `pending`) 하나뿐이다.
"""

from __future__ import annotations

import itertools
from typing import get_args

import pytest
from src.domain.entities.provider_connection import (
    CONNECTION_CONSENT_VERSION,
    CONNECTION_MANAGER_ROLES,
    ConnectionEvent,
    ConnectionStatus,
    next_action,
    next_status,
    normalize_external_ref,
    providers_for,
    receives_data,
    require_provider,
)
from src.domain.errors import IllegalTransition, InvalidValue

STATUSES = get_args(ConnectionStatus)
EVENTS = get_args(ConnectionEvent)


def test_the_vocabulary_is_the_four_states_the_owner_sees() -> None:
    assert set(STATUSES) == {"pending", "active", "error", "revoked"}
    assert set(EVENTS) == {
        "verified",
        "verification_failed",
        "settings_changed",
        "revoked",
        "reconnected",
    }


def test_only_a_verified_connection_receives_data() -> None:
    assert [status for status in STATUSES if receives_data(status)] == ["active"]


@pytest.mark.parametrize(
    ("current", "event", "expected"),
    [
        ("pending", "verified", "active"),
        ("pending", "verification_failed", "error"),
        ("active", "verification_failed", "error"),
        ("error", "verified", "active"),
        ("pending", "settings_changed", "pending"),
        ("active", "settings_changed", "pending"),
        ("error", "settings_changed", "pending"),
        ("pending", "revoked", "revoked"),
        ("active", "revoked", "revoked"),
        ("error", "revoked", "revoked"),
        ("revoked", "reconnected", "pending"),
    ],
)
def test_the_allowed_transitions(current: str, event: str, expected: str) -> None:
    assert next_status(current, event) == expected  # type: ignore[arg-type]


def test_every_other_pair_is_rejected() -> None:
    allowed = {
        ("pending", "verified"),
        ("pending", "verification_failed"),
        ("active", "verification_failed"),
        ("error", "verified"),
        ("pending", "settings_changed"),
        ("active", "settings_changed"),
        ("error", "settings_changed"),
        ("pending", "revoked"),
        ("active", "revoked"),
        ("error", "revoked"),
        ("revoked", "reconnected"),
    }
    rejected = [pair for pair in itertools.product(STATUSES, EVENTS) if pair not in allowed]
    assert rejected, "거절 대상이 비어 있으면 이 시험은 공허하다"
    for status, event in rejected:
        with pytest.raises(IllegalTransition):
            next_status(status, event)  # type: ignore[arg-type]


def test_a_revoked_connection_cannot_be_verified_or_edited_back_to_life() -> None:
    for event in ("verified", "verification_failed", "settings_changed", "revoked"):
        with pytest.raises(IllegalTransition):
            next_status("revoked", event)  # type: ignore[arg-type]


def test_an_owner_action_never_produces_active() -> None:
    """점주 쪽 이벤트(수정, 해제, 재연결)의 결과에는 `active` 가 없다."""
    for status, event in itertools.product(
        STATUSES, ("settings_changed", "revoked", "reconnected")
    ):
        try:
            result = next_status(status, event)  # type: ignore[arg-type]
        except IllegalTransition:
            continue
        assert result != "active", f"{status} + {event} 가 수신 상태를 만든다"


def test_each_status_has_exactly_one_next_action() -> None:
    assert {status: next_action(status) for status in STATUSES} == {
        "pending": "wait_for_provider",
        "active": "none",
        "error": "fix_or_use_alternative",
        "revoked": "reconnect",
    }


def test_providers_follow_the_two_existing_tables() -> None:
    assert providers_for("pos") == ("tossplace", "codef", "pos_partner")
    assert providers_for("review") == ("google", "naver", "kakao", "baemin")
    assert require_provider("pos", "tossplace") == "tossplace"
    assert require_provider("review", "google") == "google"


@pytest.mark.parametrize(
    ("kind", "provider"),
    [("pos", "google"), ("review", "tossplace"), ("pos", ""), ("pos", "TossPlace"), ("sms", "x")],
)
def test_an_unknown_or_crossed_provider_is_rejected(kind: str, provider: str) -> None:
    with pytest.raises(InvalidValue):
        require_provider(kind, provider)  # type: ignore[arg-type]


def test_only_owner_and_head_office_manage_connections() -> None:
    assert frozenset({"owner", "hq_admin"}) == CONNECTION_MANAGER_ROLES


def test_the_consent_version_is_a_non_empty_stable_token() -> None:
    assert CONNECTION_CONSENT_VERSION.strip() == CONNECTION_CONSENT_VERSION
    assert CONNECTION_CONSENT_VERSION


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  M-12345 ", "M-12345"),
        ("accounts/123/locations/456", "accounts/123/locations/456"),
        ("가맹점-001", "가맹점-001"),
    ],
)
def test_an_external_ref_is_trimmed_and_blank_means_unset(
    raw: str | None, expected: str | None
) -> None:
    assert normalize_external_ref(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "cred://toss/secret",
        "has space inside",
        "line\nbreak",
        "tab\there",
        "x" * 121,
        "https://evil.example/hook",
    ],
)
def test_an_external_ref_cannot_carry_a_secret_reference_or_free_text(raw: str) -> None:
    with pytest.raises(InvalidValue):
        normalize_external_ref(raw)
