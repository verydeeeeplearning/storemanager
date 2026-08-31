"""실 DeepSeek 이 **정말 이미지를 본다** — 그리고 그 모델이 아직 있다.

🔴 이 파일이 지키는 것은 두 가지이고 **둘째가 더 중요하다.**

  ① 우리 provider 가 이미지를 실어 보내고 모델이 그것을 읽는다.
  ② `deepseek-v4-flash-vision-exp` 가 **아직 존재한다.**

⚠️ `-exp` 는 실험 딱지다. 공급자가 걷어내면 호출이 400 으로 죽는데, 그때 증상은
*"사진 판정이 안 된다"* 이지 *"모델이 사라졌다"* 가 아니다. 이 레포는 이미 그 종류의
사고를 겪었다 — `deepseek-chat` 이 라이브 목록에 **없는 별칭**이었고, 이름이 다른 두
슬롯이 같은 실체로 해소돼 근거대조가 자기검토가 돼 있었다(`deepseek_provider.py:27-33`).

🥇 그래서 `GET /models` 를 직접 찍는다. 산문으로 *"실험 모델이라 사라질 수 있다"* 라고
적어 두면 사라진 날 아무도 그 문장을 안 읽는다([[register-gaps-as-sensors]]).

## 실측 (2026-08-31)

    GET /models  ->  deepseek-v4-flash · deepseek-v4-pro · deepseek-v4-flash-vision-exp
    96x96 검은 사각형 -> "사각형" (prompt_tokens 211 = 이미지가 실제로 토큰화됐다)

⚠️ **첫 시도는 빈 문자열이었다.** `max_tokens=40` 이 전부 `reasoning_tokens` 로 소진돼
본문이 한 글자도 안 나왔다 — 오류가 아니라 **빈 답**이다([[max-tokens-is-not-answer-length]]).
그래서 아래 예산은 넉넉히 준다.
"""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.request
from typing import Any

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"), reason="DEEPSEEK_API_KEY가 없습니다"
    ),
]

_MODEL = "deepseek-v4-flash-vision-exp"


def _base() -> str:
    return (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").rstrip("/")


def _square_png_b64() -> str:
    """흰 바탕 가운데 검은 사각형. 🥇 **모델이 지어낼 수 없는 답**을 고른 것이다."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (96, 96), "white")
    ImageDraw.Draw(img).rectangle([24, 24, 72, 72], fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_the_vision_model_still_exists() -> None:
    """🔴 빨개지면 **모델이 은퇴한 것**이다 — `DEFAULT_VISION_MODEL` 을 바꿔야 한다."""
    req = urllib.request.Request(
        _base() + "/models",
        headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        ids = [m.get("id") for m in json.loads(r.read().decode("utf-8")).get("data", [])]

    assert _MODEL in ids, f"{_MODEL} 이 라이브 목록에 없다. 있는 것: {ids}"


def test_our_provider_actually_gets_the_image_read() -> None:
    """🥇 **우리 코드로** 관통시킨다 — 손으로 만든 요청이 아니라 provider 를 태운다.

    직접 `urllib` 로 찍으면 *"DeepSeek 이 비전을 한다"* 까지만 증명되고
    **우리 변환기가 이미지를 싣는지**는 증명되지 않는다. 그것이 정확히 틀렸던 자리다.
    """
    from src.infrastructure.model.deepseek_provider import make_deepseek_vision_provider

    provider = make_deepseek_vision_provider(
        api_key=os.environ["DEEPSEEK_API_KEY"],
        max_completion_tokens=2000,
    )

    result: Any = provider(
        {
            "prompt": "이 이미지에 무엇이 있나? 한 단어로.",
            "image_data": _square_png_b64(),
        }
    )
    text, usage = result[0], result[1]

    assert text, "빈 응답 — max_tokens 가 추론 토큰에 다 먹혔을 수 있다"
    assert "사각형" in text or "네모" in text, f"이미지를 못 본 답이다: {text!r}"
    # 🔒 이미지가 실제로 토큰화됐는지 — 텍스트만 갔으면 입력이 수십 토큰이다.
    assert usage["input_tokens"] > 100, usage
    assert usage["usage_provenance"] == "measured"


def test_the_text_model_refuses_an_image_out_loud() -> None:
    """🥇 **대조군.** 텍스트 모델은 이미지 블록에 400 을 준다 — 경계는 시끄럽다.

    이것이 없으면 위 테스트가 *"아무 모델이나 되는데 우리가 겁먹었다"* 로도 읽힌다.
    조용한 것은 공급자가 아니라 **우리 변환기**였다는 것이 이 파일의 요지다.
    """
    import urllib.error

    payload = {
        "model": "deepseek-v4-flash",
        "max_tokens": 40,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "무엇이 보이나?"},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{_square_png_b64()}"},
                    },
                ],
            }
        ],
    }
    req = urllib.request.Request(
        _base() + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=60)

    assert exc.value.code == 400
    assert "does not support image" in exc.value.read().decode("utf-8", "replace")
