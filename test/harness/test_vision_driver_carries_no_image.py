"""🔴 `VisionDriver` 는 **사진을 안 실어 보낸다** — 비전 모델이 생겨도 그렇다.

## 왜 이 파일이 있나

2026-08-31 에 비전 슬롯을 세웠다(`build_vision_gateway` · `deepseek-v4-flash-vision-exp`).
그다음 **조립된 것으로 관통시키려다** 이것을 발견했다([[seam-verification-both-sides]]):

    VisionDriver payload  ->  {"prompt": "vision:checklist:v1",
                               "photo_ref": "...", "checklist": ["냉장고 문이 닫혔는가"]}
    _to_vision_messages   ->  [{"role":"user","content":[{"type":"text",
                                "text":"vision:checklist:v1"}]}]

⇒ 모델이 받는 것은 **프롬프트 버전 문자열 한 줄**이다. 이미지도 체크리스트도, 질문조차
없다. `_to_vision_messages` 는 `image_data` 를 읽는데 드라이버는 `photo_ref`(참조 문자열)를
싣기 때문이다. 드라이버 자신이 그것을 알고 있었다 — `drivers/vision.py:44-47` 이
*"실 이미지 바이트를 다루지 않으므로 … ref→bytes 해소 지점의 잔여 과제"* 라고 적어 뒀다.

## 🥇 왜 기존 테스트가 전부 초록인가

`VisionDriver` 를 쓰는 테스트의 fake provider 는 **payload 를 보지 않고** 캔 JSON 을
돌려준다. 그래서 판정 경로가 통째로 비어 있어도 초록이다([[fakes-cannot-say-it-runs]]).

## ⚠️ 파급 범위를 정확히 적는다 — 과장도 축소도 하지 않는다

`evaluate_manual_check` 는 비전 판정을 **PASS/FAIL 에 쓰지 않는다.** 쓰는 것은 한 줄이다:

    photo_valid = judgment.status != "invalid"
    status = judge(manual, item_results, photo_valid=photo_valid)   # 결정론

즉 이행 판정은 *"필수 항목이 다 체크됐는가"* 라는 **결정론적 비교**이고, 모델의 몫은
*"이 사진이 증빙으로 쓸 만한가"* 뿐이다. 그래서 이 공백의 실제 해악은
*"모델이 사진을 잘못 읽는다"* 가 아니라 **사진 유효성이 사진을 본 적 없는 모델의 답으로
정해진다** 는 것이다 — 그 답은 프롬프트 버전 문자열 한 줄에 대한 대답이다.

🔒 지금은 게이트웨이가 fail-closed 라 그 경로가 `invalid` 로 떨어지고, Phase 5.10 이
*"판정할 기준이 없으면 INVALID"* 를 고쳐 뒀으므로 **사람 검토로 간다.** 옳은 저하다.

## 🔒 이 센서가 말하는 것

*"비전 게이트웨이가 생겼으니 사진 판정이 된다"* 로 읽히지 않게 한다. 지금 생긴 것은
**능력이지 배선이 아니다.** 고치는 자리는 **PLAN_61 Phase 9.4** 이고 재료는 이미 있다 —
`StoragePort.get(key) -> bytes`(2026-08-18 신설, 같은 종류의 공백을 닫으려고 만든 것).

🥇 이 파일은 **빨개지면 좋은 일**이다: 드라이버가 이미지를 싣기 시작했다는 뜻이므로,
지우고 대신 `build_vision_gateway()` → `VisionDriver` → 실 모델을 관통하는 라이브
테스트로 바꿔라.
"""

from __future__ import annotations

import json
from typing import Any

from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.openai_provider import _to_vision_messages
from test.builders import make_identity, make_model_usage, make_policy

_PHOTO = "PRETEND-BASE64-IMAGE-BYTES"
_ITEM = "냉장고 문이 닫혔는가"


def _payload_the_provider_sees() -> dict[str, Any]:
    seen: list[dict[str, Any]] = []

    def _provider(payload: Any) -> tuple[str, Any]:
        seen.append(dict(payload))
        return json.dumps({"status": "pass", "confidence": 0.9}), make_model_usage()

    driver = VisionDriver(
        gateway=StaticModelGateway(
            provider=_provider,
            provider_name="anthropic",
            model_name="claude",
            vision_capable=True,
        ),
        policy=make_policy(),
        budget=TokenBudget(max_input_tokens=9000, max_output_tokens=900, max_cost_krw=900),
    )
    driver.evaluate(
        identity=make_identity(), checklist=[_ITEM], photo_ref=_PHOTO, data_class="public"
    )
    return seen[0]


def test_the_driver_still_sends_a_reference_not_the_image() -> None:
    """🔴 빨개지면 드라이버가 바이트를 싣기 시작한 것이다 — 이 파일을 지워라."""
    payload = _payload_the_provider_sees()

    assert "image_data" not in payload, (
        "🎉 `VisionDriver` 가 이미지를 싣기 시작했다.\n"
        "→ 이 센서 파일을 **지우고**, `build_vision_gateway()` → `VisionDriver` → 실 모델을\n"
        "   관통하는 라이브 테스트로 대체하라. 그때 이름 셋(신원 모델·게이트웨이 슬롯·\n"
        "   `DEEPSEEK_ALLOWED_MODELS`)이 정렬돼야 한다."
    )
    assert payload["photo_ref"] == _PHOTO


def test_what_the_model_would_actually_receive_is_only_a_version_string() -> None:
    """🥇 **결과를 눈에 보이게 적어 둔다.**

    *"이미지가 안 실린다"* 만으로는 얼마나 나쁜지 안 보인다. 실제로 남는 것은 질문도
    아니고 **프롬프트 버전 문자열**이다 — 그 상태로 모델에게 pass/fail 을 요구하면
    돌아오는 것은 판정이 아니라 [[capability-mismatch-answers-confidently]] 다.
    """
    messages = _to_vision_messages(_payload_the_provider_sees())

    blob = json.dumps(messages, ensure_ascii=False)
    assert "image_url" not in blob
    assert _ITEM not in blob, "체크리스트마저 실리지 않는다"
    assert "vision:checklist:v1" in blob


def test_the_bytes_resolver_the_fix_needs_already_exists() -> None:
    """🥇 **고칠 재료가 있다는 것을 함께 고정한다.**

    없으면 이 공백이 *"큰 일이라 미룬다"* 로 남는다. `StoragePort.get` 은 정확히 이
    종류의 공백(워커가 원본 바이트를 되읽을 계약이 없었다)을 닫으려고 2026-08-18 에
    생겼다 — 같은 문을 두 번 열지 않는다.
    """
    from src.domain.interfaces.ports import StoragePort

    assert hasattr(StoragePort, "get")
