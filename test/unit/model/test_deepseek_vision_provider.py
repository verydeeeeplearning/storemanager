"""DeepSeek 비전 provider — 이미지가 **실제로 실린다.**

🔴 이 파일이 존재하는 이유는 그 반대를 겪었기 때문이다. 텍스트 provider 의 `_to_messages`
는 `prompt`·`text`·`input` 만 읽어 `image_data` 를 **예외 없이 버린다.** 그래서 사진 판정을
텍스트 슬롯에 보내면 오류가 아니라 **본 적 없는 것에 대한 자신 있는 답**이 온다
([[capability-mismatch-answers-confidently]]).

## 실측 (2026-08-31, 라이브)

    GET /models  ->  deepseek-v4-flash · deepseek-v4-pro · deepseek-v4-flash-vision-exp
    이미지 블록 POST:
      deepseek-v4-flash      -> 400 "This model does not support image"
      deepseek-v4-pro        -> 400 "This model does not support image"
      deepseek-v4-flash-vision-exp -> 200, 96x96 검은 사각형을 "사각형" 이라 답함

🥇 **경계는 시끄러웠다.** 조용한 것은 우리 변환기였다 — 이미지 블록을 애초에 안 만들어
API 가 항의할 기회가 없었다. 그래서 여기서 재는 것은 *"모델이 잘 보는가"* 가 아니라
**"우리가 이미지를 실어 보내는가"** 다. 실 확인은 `test/e2e/test_deepseek_vision_live.py`.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.infrastructure.model.deepseek_provider import (
    DEFAULT_VISION_MODEL,
    make_deepseek_vision_provider,
)

_B64 = "iVBORw0KGgoAAAANS"


class _FakeResponse:
    content = '{"status": "pass", "confidence": 0.9}'
    response_metadata: dict[str, Any] = {}
    usage_metadata = {"input_tokens": 200, "output_tokens": 12}
    additional_kwargs: dict[str, Any] = {}
    tool_calls: list[Any] = []


class _FakeClient:
    def __init__(self) -> None:
        self.seen: list[Any] = []

    def invoke(self, messages: Any, **_: Any) -> _FakeResponse:
        self.seen.append(messages)
        return _FakeResponse()


def _run(payload: dict[str, Any]) -> _FakeClient:
    client = _FakeClient()
    provider = make_deepseek_vision_provider(api_key="k", client=client)
    provider(payload)
    return client


def test_the_image_reaches_the_client() -> None:
    """🔴 이것이 텍스트 provider 와 갈라지는 지점이다."""
    client = _run({"prompt": "판정하라", "image_data": _B64})

    blob = json.dumps(client.seen[0], ensure_ascii=False, default=str)
    assert _B64 in blob, "이미지가 안 실렸다 — 텍스트 provider 와 같은 결함이다"
    assert "image_url" in blob


def test_the_prompt_still_reaches_the_client() -> None:
    """🥇 **양성 대조.** 이미지를 실으면서 본문을 잃으면 판정이 무엇에 대한 것인지 사라진다."""
    client = _run({"prompt": "냉장고가 닫혔나?", "image_data": _B64})

    blob = json.dumps(client.seen[0], ensure_ascii=False, default=str)
    assert "냉장고가 닫혔나?" in blob


def test_a_redacted_image_is_not_sent_as_an_image() -> None:
    """🔒 게이트웨이가 마스킹한 payload 는 `[REDACTED]` 다 — 그것을 이미지로 보내면 안 된다.

    보내면 공급자가 base64 디코딩에 실패해 **transient 로 오분류될 수 있다.**
    """
    client = _run({"prompt": "판정하라", "image_data": "[REDACTED]"})

    blob = json.dumps(client.seen[0], ensure_ascii=False, default=str)
    assert "image_url" not in blob


def test_the_default_model_is_the_one_that_accepts_images() -> None:
    """🔒 기본값이 텍스트 모델이면 이 provider 는 **400 을 부르는 장치**가 된다."""
    assert DEFAULT_VISION_MODEL == "deepseek-v4-flash-vision-exp"


def test_the_usage_is_measured_not_guessed() -> None:
    """🥇 예산 회로차단기가 이 숫자를 쓴다 — 추정이면 비전 호출의 비용이 과소 계상된다."""
    client = _FakeClient()
    provider = make_deepseek_vision_provider(api_key="k", client=client)

    _text, usage = provider({"prompt": "판정하라", "image_data": _B64})[:2]

    assert usage["input_tokens"] == 200
    assert usage["usage_provenance"] == "measured"


@pytest.mark.parametrize("model", ["deepseek-v4-flash", "deepseek-v4-pro"])
def test_the_text_models_are_not_the_default_here(model: str) -> None:
    """⚠️ 실측: 이 둘은 이미지 블록에 **HTTP 400** 을 준다. 기본값이 되면 안 된다."""
    assert DEFAULT_VISION_MODEL != model


# ── 정화 (9A sec-vision) ──────────────────────────────────────────────────────


class _Cleaned:
    def __init__(self, data: bytes) -> None:
        self.data = data


class _Sanitizer:
    """EXIF 를 떼고 다른 바이트를 돌려주는 흉내."""

    def __init__(self) -> None:
        self.seen: list[bytes] = []

    def sanitize(self, raw: bytes) -> _Cleaned:
        self.seen.append(raw)
        return _Cleaned(b"CLEAN")


def test_the_image_is_sanitized_before_it_leaves() -> None:
    """🔴 직원 사진은 PII 이고 EXIF 에 **촬영 위치와 시각**이 들어 있다.

    OKF 인입 vision 은 이미 이 정화를 한다(`okf/vision_gateway.py`). 같은 바이트가 다른
    문으로 나갈 때만 안 하는 상태를 만들지 않는다.
    """
    import base64

    raw = b"\x89PNG-with-exif"
    sanitizer = _Sanitizer()
    client = _FakeClient()
    provider = make_deepseek_vision_provider(api_key="k", client=client, image_sanitizer=sanitizer)

    provider({"prompt": "판정하라", "image_data": base64.b64encode(raw).decode("ascii")})

    assert sanitizer.seen == [raw], "정화기가 원본 바이트를 못 봤다"
    blob = json.dumps(client.seen[0], ensure_ascii=False, default=str)
    assert base64.b64encode(b"CLEAN").decode("ascii") in blob
    assert base64.b64encode(raw).decode("ascii") not in blob, "원본이 그대로 나갔다"


def test_a_redacted_image_does_not_reach_the_sanitizer() -> None:
    """🥇 `[REDACTED]` 를 base64 로 디코딩하려 들면 죽는다 — 그리고 그 죽음은
    `_is_transient` 를 통과하지 못해 **재시도 없이** 실패로 보고된다. 애초에 안 보낸다."""
    sanitizer = _Sanitizer()
    provider = make_deepseek_vision_provider(
        api_key="k", client=_FakeClient(), image_sanitizer=sanitizer
    )

    provider({"prompt": "판정하라", "image_data": "[REDACTED]"})

    assert sanitizer.seen == []
