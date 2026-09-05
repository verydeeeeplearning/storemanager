"""`build_vision_gateway` — 사진 판정용 슬롯이 **제품 텍스트 슬롯과 다른 물건**인가.

🔴 이 조립이 없던 동안 `VisionDriver` 에 줄 수 있는 게이트웨이는 텍스트 슬롯뿐이었고,
그것은 사진을 못 본 채 `pass` 를 돌려준다([[capability-mismatch-answers-confidently]]).
가드가 그것을 막지만 가드는 **거절**일 뿐이다 — 이 파일이 지키는 것은 **허용**이다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.infrastructure.composition import build_vision_gateway
from src.infrastructure.model.deepseek_provider import DEFAULT_VISION_MODEL


@pytest.fixture(autouse=True)
def _no_ambient_key(monkeypatch: Any) -> None:
    """🔒 주변 env 가 결과를 정하지 않게 한다 — `.env` 가 있는 기계와 없는 기계에서
    같은 커밋이 다른 답을 내면 그 초록은 운에 대한 진술이다."""
    monkeypatch.delenv("DEEPSEEK_VISION_MODEL", raising=False)


def test_no_key_gives_none_not_a_pretend_gateway(monkeypatch: Any) -> None:
    """⚠️ 가짜 게이트웨이를 만들지 않는다.

    부르는 쪽이 `None` 을 보고 사진 항목을 **사람 검토로** 보내는 것이 옳은 저하다.
    저하 provider 를 끼우면 화면에는 판정이 뜨는데 아무도 사진을 안 본 상태가 된다.
    """
    monkeypatch.setattr("src.infrastructure.composition.config.deepseek_api_key", lambda: "")

    assert build_vision_gateway() is None


def test_the_slot_declares_itself_vision_capable(monkeypatch: Any) -> None:
    """🔴 이 한 줄이 없으면 자기 게이트웨이가 자기 요청을 BLOCK 한다."""
    monkeypatch.setattr("src.infrastructure.composition.config.deepseek_api_key", lambda: "k")

    gateway: Any = build_vision_gateway()

    assert gateway is not None
    assert gateway.vision_capable is True
    assert gateway.model_name == DEFAULT_VISION_MODEL
    assert gateway.provider_name == "deepseek"


def test_the_model_is_overridable_by_env(monkeypatch: Any) -> None:
    """⚠️ `-exp` 는 실험 딱지라 이름이 바뀔 수 있다 — 코드 배포 없이 갈아탈 문이 필요하다."""
    monkeypatch.setattr("src.infrastructure.composition.config.deepseek_api_key", lambda: "k")
    monkeypatch.setenv("DEEPSEEK_VISION_MODEL", "deepseek-v5-vision")

    gateway: Any = build_vision_gateway()

    assert gateway is not None
    assert gateway.model_name == "deepseek-v5-vision"


def test_it_is_not_the_text_gateway(monkeypatch: Any) -> None:
    """🥇 **대조군.** 제품 텍스트 게이트웨이는 여전히 눈이 멀어 있어야 한다.

    없으면 이 파일이 *"비전을 켰다"* 만 말하고, 그 김에 텍스트 슬롯까지 열렸는지는
    아무도 안 본다.
    """
    from src.infrastructure.composition import build_model_gateway

    monkeypatch.setattr("src.infrastructure.composition.config.deepseek_api_key", lambda: "k")

    text_gateway: Any = build_model_gateway()

    assert text_gateway.vision_capable is False


def test_the_vision_model_must_be_the_identity_model_and_be_allowed(monkeypatch: Any) -> None:
    """🔴 **여기가 배선의 함정이다.** 게이트웨이를 만들어도 정책이 안 따라오면 전부 BLOCK 이다.

    `_decide` 의 `identity` 라우트는 두 가지를 함께 요구한다:

        selected_model == request.identity.model_name        (게이트웨이 모델 = 신원 모델)
        selected_model in policy.allowed_models              (배포 allowlist)

    ⚠️ 그리고 그 BLOCK 은 **사진 항목이 전부 사람 검토로 가는 것**으로만 보인다 —
    *"모델이 사진을 잘 못 본다"* 로 읽히지 *"허용 목록에 없다"* 로 읽히지 않는다.
    그래서 Phase 9 는 `RuntimeIdentity.model_name` 을 비전 모델로 바꾸고
    `DEEPSEEK_ALLOWED_MODELS` 에 그것을 넣어야 한다.
    """
    from src.domain.interfaces.ports import ModelDecision, TokenBudget
    from src.infrastructure.drivers.vision import VisionDriver
    from src.infrastructure.model.gateway import StaticModelGateway
    from test.builders import make_identity, make_model_usage, make_policy
    from test.fakes import InMemoryPhotoStorage, PassthroughImageSanitizer

    vision = StaticModelGateway(
        # ⚠️ 정렬해야 하는 이름이 **셋**이다: 신원 · 게이트웨이 슬롯 · provider 가 보고하는
        #    usage 의 모델명. 셋째를 안 맞추면 `provider usage model mismatch` 로 막힌다
        #    (실 provider 는 자기가 부른 모델을 보고하므로 production 에서는 자동이다).
        provider=lambda _p: (
            '{"status":"pass","confidence":0.9}',
            make_model_usage(model_name=DEFAULT_VISION_MODEL),
        ),
        provider_name="anthropic",
        model_name=DEFAULT_VISION_MODEL,
        vision_capable=True,
    )
    driver = VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=vision,
        policy=make_policy(allowed_models=(DEFAULT_VISION_MODEL,)),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )

    # 신원이 텍스트 모델을 말하면 — 게이트웨이는 비전인데도 — 막힌다.
    mismatched = driver.evaluate(
        identity=make_identity(model_name="deepseek-v4-flash"),
        checklist=["청소"],
        photo_ref="p.jpg",
        data_class="public",
    )
    assert mismatched.status == "invalid"
    assert "not allowed" in (mismatched.reason or "")

    # 🥇 양성 대조 — 신원까지 비전 모델이면 통과한다.
    matched = driver.evaluate(
        identity=make_identity(model_name=DEFAULT_VISION_MODEL),
        checklist=["청소"],
        photo_ref="p.jpg",
        data_class="public",
    )
    assert matched.status == "pass", matched.reason
    assert vision.audit and vision.audit[-1]["decision"] != ModelDecision.BLOCK.value


def test_the_env_example_allowlist_contains_the_vision_model() -> None:
    """🔒 운영자가 채우는 목록이 코드의 기본값과 어긋나면 **첫 사진에서** 막힌다.

    `.env.example` 은 그 목록의 정본 템플릿이다. 여기가 어긋나면 새 환경을 세울 때마다
    같은 함정을 다시 밟는다([[list-agreement-is-not-correctness]] 의 반대 방향 — 여기서는
    소비자(게이트웨이)에서 역추적해 목록을 맞춘다).
    """
    from pathlib import Path

    text = (Path(__file__).resolve().parents[3] / ".env.example").read_text(encoding="utf-8")
    line = next(li for li in text.splitlines() if li.startswith("DEEPSEEK_ALLOWED_MODELS="))

    assert DEFAULT_VISION_MODEL in line, line


def test_the_image_sanitizer_is_wired_by_default(monkeypatch: Any) -> None:
    """🔒 직원 사진은 PII 이고 EXIF 에 촬영 위치·시각이 들어 있다.

    OKF 인입 vision 은 이미 정화한다. 같은 바이트가 다른 문으로 나갈 때만 안 하는
    상태를 만들지 않는다 — 그리고 **기본이 아니면 언젠가 안 넘긴다**
    ([[hard-fail-default-needs-a-supplier]]).
    """
    seen: list[Any] = []

    def _spy(**kwargs: Any) -> Any:
        seen.append(kwargs.get("image_sanitizer"))
        return lambda payload: ("", {})

    monkeypatch.setattr("src.infrastructure.composition.config.deepseek_api_key", lambda: "k")
    monkeypatch.setattr(
        "src.infrastructure.model.deepseek_provider.make_deepseek_vision_provider", _spy
    )

    build_vision_gateway()

    assert seen and seen[0] is not None, "정화기 없이 조립됐다"
    assert hasattr(seen[0], "sanitize")
