"""외부 리뷰 플랫폼 인입의 권위 경계 (PLAN_60 P6.3 · A13).

## 왜 보안 테스트인가

이 경로는 **인증된 사용자가 없다.** 외부 플랫폼이 URL 을 치고 서명 하나로 신원을
증명한다. 그래서 여기서 스코프를 잘못 정하면 *"서명이 맞는 아무 요청"* 이 **남의 매장에
리뷰를 심을 수 있다** — 기존 `POST /v1/growth/reviews` 는 `_require_role` 로 막히지만
웹훅에는 그 문이 없다.

🔒 스코프의 정본은 **연결 행**이다. URL 이 연결을 가리키고 연결이 매장을 말한다.
   본문은 외부가 쓰는 값이므로 스코프를 정하지 못한다 — 도구 스키마에 `store_id` 를
   넣지 않는 규칙과 같다.

## 🔒 DB 없이 전부 검증된다

`ingest_review_webhook` 은 서명검증·정규화·영속을 **주입받는 순수 함수**다
(`ingest_pos_webhook` 이 세운 모양). 이 기계에는 테스트 Postgres 가 없으므로 그 설계가
곧 검증 가능성이다 — 영속 어댑터만 미검증으로 남는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from src.application.use_cases.phase2_growth import ingest_review_webhook
from src.domain.entities.phase2_growth import (
    Review,
    ReviewBatch,
    ReviewConnection,
    ReviewWebhookEvent,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)

pytestmark = [pytest.mark.security]

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"
_OTHER_STORE = "33333333-3333-3333-3333-333333333333"
_NOW = datetime(2026, 8, 29, 3, 0, tzinfo=UTC)
_BODY = b'{"reviews":[{"id":"g-1","rating":5,"text":"good"}]}'
_PAYLOAD: Mapping[str, Any] = {"reviews": [{"id": "g-1", "rating": 5, "text": "good"}]}


def _connection(**overrides: Any) -> ReviewConnection:
    values: dict[str, Any] = {
        "tenant_id": _TENANT,
        "store_id": _STORE,
        "platform": "google",
        "webhook_secret_ref": "cred://review/google/1",
        "consent_granted": True,
    }
    values.update(overrides)
    return ReviewConnection(**values)


def _event(**overrides: Any) -> ReviewWebhookEvent:
    values: dict[str, Any] = {
        "tenant_id": _TENANT,
        "store_id": _STORE,
        "platform": "google",
        "event_id": "evt-1",
        "occurred_at": _NOW,
        "signature": "sha256=" + "a" * 64,
        "raw_payload_ref": "payload://review/evt-1",
    }
    values.update(overrides)
    return ReviewWebhookEvent(**values)


def _review(**overrides: Any) -> Review:
    values: dict[str, Any] = {
        "tenant_id": _TENANT,
        "store_id": _STORE,
        "review_id": "g-1",
        "platform": "google",
        "rating": 5,
        "text": "good",
    }
    values.update(overrides)
    return Review(**values)


def _run(
    *,
    connection: ReviewConnection | None = None,
    event: ReviewWebhookEvent | None = None,
    received_at: datetime = _NOW,
    raw_body: bytes = _BODY,
    payload: Mapping[str, Any] | None = None,
    signature_ok: bool = True,
    reviews: Sequence[Review] | None = None,
    persisted: bool = True,
    calls: dict[str, int] | None = None,
) -> Any:
    counter = calls if calls is not None else {}

    def verify(secret_ref: str, body: bytes, supplied: str) -> bool:
        counter["verify"] = counter.get("verify", 0) + 1
        assert secret_ref.startswith("cred://"), "원문 시크릿이 아니라 참조가 와야 한다"
        return signature_ok

    def normalize(evt: ReviewWebhookEvent, body: Mapping[str, Any]) -> Sequence[Review]:
        counter["normalize"] = counter.get("normalize", 0) + 1
        return tuple(reviews) if reviews is not None else (_review(),)

    def persist(batch: ReviewBatch) -> bool:
        counter["persist"] = counter.get("persist", 0) + 1
        return persisted

    return ingest_review_webhook(
        tenant_id=_TENANT,
        connection=connection or _connection(),
        event=event or _event(),
        received_at=received_at,
        raw_body=raw_body,
        payload=_PAYLOAD if payload is None else payload,
        verify_signature=verify,
        normalize=normalize,
        persist_if_absent=persist,
    )


def test_a_valid_webhook_is_accepted() -> None:
    """🔒 양성 대조 — 이것이 없으면 아래 거부들은 *"전부 거부하는 구현"* 으로도 통과한다."""
    calls: dict[str, int] = {}
    result = _run(calls=calls)

    assert result.status == "accepted"
    assert result.batch is not None
    assert result.batch.store_id == _STORE
    assert len(result.batch.reviews) == 1
    assert calls == {"verify": 1, "normalize": 1, "persist": 1}


def test_the_body_cannot_choose_the_store() -> None:
    """본문을 믿는 정규화기는 **거부된다**.

    🔴 이것이 이 파일의 요점이다. 정규화는 외부 본문을 읽으므로 언젠가 거기서 `store_id`
    를 꺼내고 싶어진다. 그 순간 서명만 맞으면 **아무 매장에나** 리뷰가 들어간다.
    스코프는 URL 이 가리킨 연결에서만 나온다.
    """
    with pytest.raises(CrossTenantAccess, match="escaped store/platform"):
        _run(reviews=(_review(store_id=_OTHER_STORE),))


def test_a_connection_cannot_speak_for_another_store() -> None:
    with pytest.raises(CrossTenantAccess, match="does not own"):
        _run(event=_event(store_id=_OTHER_STORE))


def test_a_connection_cannot_speak_for_another_platform() -> None:
    with pytest.raises(CrossTenantAccess, match="does not own"):
        _run(event=_event(platform="naver"))


def test_another_tenant_cannot_ride_the_connection() -> None:
    other = "44444444-4444-4444-4444-444444444444"
    with pytest.raises(CrossTenantAccess):
        _run(connection=_connection(tenant_id=other))


def test_a_bad_signature_is_refused_before_the_body_is_parsed() -> None:
    """🔒 **순서**를 잰다 — 서명 실패 시 정규화가 **한 번도 불리지 않는다**.

    개수만 맞으면 통과하는 검사가 아니다. 정규화를 앞에 두면 서명 실패한 요청의 본문이
    파서를 먼저 통과하고, 그것이 파서의 공격 표면이 된다.
    """
    calls: dict[str, int] = {}
    with pytest.raises(PermissionDenied, match="signature"):
        _run(signature_ok=False, calls=calls)

    assert calls.get("normalize", 0) == 0, "서명 실패인데 본문을 파싱했다"
    assert calls.get("persist", 0) == 0


def test_consent_is_required() -> None:
    with pytest.raises(ConsentRequired):
        _run(connection=_connection(consent_granted=False))


def test_a_replayed_event_is_rejected_by_age() -> None:
    with pytest.raises(InvalidValue, match="stale or future"):
        _run(received_at=_NOW + timedelta(seconds=301))


def test_a_future_event_is_rejected() -> None:
    with pytest.raises(InvalidValue, match="stale or future"):
        _run(received_at=_NOW - timedelta(seconds=31))


def test_a_small_clock_skew_is_tolerated() -> None:
    """🔒 음성 대조 — 재생 방어가 **정상 요청까지** 막지 않는다."""
    assert _run(received_at=_NOW - timedelta(seconds=20)).status == "accepted"
    assert _run(received_at=_NOW + timedelta(seconds=299)).status == "accepted"


def test_an_empty_body_is_rejected() -> None:
    with pytest.raises(InvalidValue, match="body and positive replay window"):
        _run(raw_body=b"")


def test_a_duplicate_event_is_not_an_error() -> None:
    """같은 이벤트가 두 번 오는 것은 **정상**이다 — 플랫폼은 재시도한다.

    ⚠️ 여기서 예외를 던지면 상대가 계속 재시도하고, 그 재시도가 장애처럼 보인다.
    """
    result = _run(persisted=False)
    assert result.status == "duplicate"
    assert result.batch is None


def test_a_batch_cannot_carry_the_same_source_review_twice() -> None:
    with pytest.raises(InvalidValue, match="duplicate source review id"):
        _run(reviews=(_review(), _review()))


def test_an_empty_normalization_is_rejected() -> None:
    """빈 결과를 '성공'으로 접으면 파서가 망가진 것과 **리뷰가 없는 것**이 같아진다."""
    with pytest.raises(InvalidValue, match="produced no reviews"):
        _run(reviews=())


def test_a_raw_secret_in_the_payload_is_refused() -> None:
    """외부가 보낸 본문에 원문 시크릿이 섞이면 그대로 저장 경로로 흐른다."""
    with pytest.raises(InvalidValue):
        _run(payload={"authorization": "Bearer sk-live-abcdefghijklmnop"})


def test_the_secret_never_appears_in_the_connection() -> None:
    """연결은 **참조만** 든다 — 원문 시크릿을 필드에 담으면 덤프마다 새어 나간다."""
    with pytest.raises(InvalidValue, match="cred://"):
        _connection(webhook_secret_ref="super-secret-value")
