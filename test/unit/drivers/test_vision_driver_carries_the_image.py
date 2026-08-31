"""`VisionDriver` 가 **사진을 실어 보낸다** (PLAN_61 Phase 9.4a).

## 🔴 이 파일은 `test_vision_driver_carries_no_image.py` 를 대체한다

그 센서는 *"드라이버가 프롬프트 버전 문자열 한 줄만 보낸다"* 를 등재했다. 실측 모양:

    payload  {"prompt": "vision:checklist:v1", "photo_ref": "...", "checklist": [...]}
    provider `_to_vision_messages` 는 `image_data` 를 읽는다  ⇒ 이미지도 질문도 없다

⇒ *"이 사진이 증빙으로 쓸 만한가"* 를 **사진을 본 적 없는 모델**이 답하고 있었다.

## 🔒 바이트를 해소하는 그 지점이 정화 지점이다

드라이버 주석이 스스로 적어 둔 잔여 과제다 — `photo_ref` → bytes 로 푸는 순간
EXIF/GPS 가 provider 로 나갈 수 있다. 직원 사진은 `restricted`(PII)이므로 그 경계에서
`ImageSanitizerPort` 를 지나야 한다. 정화 실패는 **전송하지 않는다**(fail-closed).

## 🥇 기존 테스트가 왜 전부 초록이었나

fake provider 가 payload 를 보지 않고 캔 JSON 을 돌려준다([[fakes-cannot-say-it-runs]]).
그래서 여기서는 **payload 를 직접 열어** 본다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ModelDecision, SanitizedImage, TokenBudget
from src.infrastructure.model.openai_provider import _to_vision_messages

from test.builders import make_identity, make_model_usage, make_policy

_KEY = "tenant/1/photo.jpg"
_RAW = b"\xff\xd8\xff-original-with-exif"
_CLEAN = b"\xff\xd8\xff-sanitized"


class _Storage:
    """`StoragePort` 대역 — 🔒 없는 키는 `LookupError` 다(포트 계약)."""

    def __init__(self, blobs: dict[str, bytes] | None = None) -> None:
        self.blobs = blobs if blobs is not None else {_KEY: _RAW}
        self.reads: list[str] = []

    def get(self, key: str) -> bytes:
        self.reads.append(key)
        if key not in self.blobs:
            raise LookupError(key)
        return self.blobs[key]


class _Sanitizer:
    def __init__(self, *, reject: bool = False) -> None:
        self.reject = reject
        self.seen: list[bytes] = []

    def sanitize(self, data: bytes) -> SanitizedImage:
        self.seen.append(data)
        if self.reject:
            raise ValueError("위장 이미지")
        return SanitizedImage(data=_CLEAN, format="JPEG", width=8, height=8)


class _Gateway:
    """게이트웨이 대역 — payload 를 **붙잡아 둔다**. 그것이 이 파일의 과녁이다."""

    def __init__(self) -> None:
        self.requests: list[Any] = []

    def classify(self, request: Any, _policy: Any, _budget: Any) -> Any:
        self.requests.append(request)
        return type(
            "R",
            (),
            {
                "decision": ModelDecision.EXECUTE,
                "output_ref": '{"status": "pass", "confidence": 0.9}',
                "usage": make_model_usage(),
                "reason": None,
            },
        )()


def _driver(storage: Any, sanitizer: Any) -> Any:
    from src.infrastructure.drivers.vision import VisionDriver

    return VisionDriver(
        gateway=_Gateway(),
        policy=make_policy(provider_allowlist=("openai",)),
        budget=TokenBudget(max_input_tokens=8_000, max_output_tokens=512, max_cost_krw=500),
        storage=storage,
        sanitizer=sanitizer,
    )


def _evaluate(driver: Any, photo_ref: str = _KEY) -> Any:
    return driver.evaluate(
        identity=make_identity(),
        checklist=["냉장고 문이 닫혔는가"],
        photo_ref=photo_ref,
    )


def test_the_model_actually_receives_the_image() -> None:
    """🔴 이 단언이 없으면 판정은 프롬프트 버전 문자열 한 줄에 대한 대답이다."""
    storage, sanitizer = _Storage(), _Sanitizer()
    driver = _driver(storage, sanitizer)

    _evaluate(driver)

    payload = driver.gateway.requests[0].raw_payload
    messages = _to_vision_messages(payload)
    blocks = messages[-1]["content"]
    assert any(block["type"] == "image_url" for block in blocks), (
        f"provider 가 만든 메시지에 이미지가 없다: {blocks}"
    )
    assert storage.reads == [_KEY]


def test_the_checklist_and_a_real_question_travel_with_it() -> None:
    """⚠️ 이미지만 실으면 모델은 **무엇을 보라는지** 모른다 — 체크리스트도 함께 간다."""
    driver = _driver(_Storage(), _Sanitizer())

    _evaluate(driver)

    text = "\n".join(
        block["text"]
        for block in _to_vision_messages(driver.gateway.requests[0].raw_payload)[-1]["content"]
        if block["type"] == "text"
    )
    assert "냉장고 문이 닫혔는가" in text, f"체크리스트가 안 실렸다: {text!r}"
    assert "vision:checklist:v1" != text.strip(), "여전히 프롬프트 버전 문자열만 보낸다"


@pytest.mark.security
def test_the_bytes_are_sanitized_before_they_leave() -> None:
    """🔒 EXIF/GPS 는 여기서 떨어진다 — 직원 사진은 `restricted`(PII)다."""
    storage, sanitizer = _Storage(), _Sanitizer()
    driver = _driver(storage, sanitizer)

    _evaluate(driver)

    assert sanitizer.seen == [_RAW], "원본이 정화기를 안 지났다"
    encoded = driver.gateway.requests[0].raw_payload["image_data"]
    import base64

    assert base64.b64decode(encoded) == _CLEAN, "정화 전 바이트가 나갔다"


@pytest.mark.security
def test_a_rejected_image_is_not_transmitted() -> None:
    """🔴 정화 실패는 **전송하지 않는다.** 판정은 `invalid` 로 떨어져 사람 검토로 간다."""
    driver = _driver(_Storage(), _Sanitizer(reject=True))

    judgment = _evaluate(driver)

    assert judgment.status == "invalid"
    assert driver.gateway.requests == [], "정화에 실패한 이미지가 provider 로 나갔다"


def test_a_missing_photo_is_invalid_not_a_pass() -> None:
    """⚠️ 없는 사진이 조용히 통과하면 증빙 없는 이행이 기록된다."""
    driver = _driver(_Storage(blobs={}), _Sanitizer())

    judgment = _evaluate(driver)

    assert judgment.status == "invalid"
    assert driver.gateway.requests == []


@pytest.mark.security
def test_assembling_without_a_storage_or_sanitizer_is_refused() -> None:
    """🔒 기본값을 두면 *"미설정"* 이 아니라 **동작**이 된다 — 사진 없는 판정으로 되돌아간다
    ([[hard-fail-default-needs-a-supplier]])."""
    from src.infrastructure.drivers.vision import VisionDriver

    with pytest.raises(InvalidValue, match="사진|storage|정화|sanitiz"):
        VisionDriver(
            gateway=_Gateway(),
            policy=make_policy(provider_allowlist=("openai",)),
            budget=TokenBudget(max_input_tokens=8_000, max_output_tokens=512, max_cost_krw=500),
            storage=None,
            sanitizer=_Sanitizer(),
        )
