"""사진 판정을 **이미지를 모르는 모델**에 보낼 수 없다.

🔴 사용자 지적(2026-08-31): *"일반 deepseek v4 flash 는 vision encoder 가 없어서 vision
정보를 못 받을꺼야."* 맞고, 그것이 위험한 이유는 **조용하기 때문**이다.

## 실측한 경로 (2026-08-31)

    build_model_gateway()  →  text = DeepSeek · review = DeepSeek · embedding = OpenAI
    classify()             →  _run() 그대로   — **vision 전용 슬롯이 없다**
    deepseek_provider      →  _to_messages 는 prompt·text·input 만 읽는다

⇒ `VisionDriver` 를 제품 게이트웨이에 꽂으면 이미지가 **조용히 사라진다.** 그런데 대답은
오류가 아니라 **pass/fail 과 confidence** 이고, 그것이 판정으로 저장된다. 장애가 아니라
**환각**이다 — 점검 기록이 사진을 본 적 없는 모델의 자신감으로 채워진다
([[capability-mismatch-answers-confidently]]).

## ⚠️ 2026-09-01 개정 — 드라이버 쪽 공백은 **닫혔다**

PLAN_61 Phase 9.4a 가 `photo_ref` → `StoragePort.get` → 정화 → base64 `image_data` 를
배선했다. 그러니 위 *"payload 에 이미지가 없다"* 는 더 이상 사실이 아니다 —
`test/unit/drivers/test_vision_driver_carries_the_image.py` 가 그 반대를 단언한다.

🔒 **그래서 이 파일이 더 중요해졌다.** 이제 이미지는 실리므로, 남은 유일한 벽이
*"그 슬롯이 이미지를 볼 줄 아는가"* 다. 눈먼 슬롯에 꽂히면 그 이미지는 조용히 버려지고
증상은 이전과 **똑같다**.

## 🥇 아직 production 조립은 0건이다

`VisionDriver(` production 조립 0건 · `evaluate_manual_check` production 호출자 0건 —
사진 판정을 실제로 부르는 곳은 아직 없다. 그날이 오면 이 게이트웨이가 거절한다
([[register-gaps-as-sensors]]).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    PrivacyDecision,
    TokenBudget,
)
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import InMemoryPhotoStorage, PassthroughImageSanitizer

pytestmark = pytest.mark.security

_SRC = Path(__file__).resolve().parents[2] / "src"
_BUDGET = TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000)


def _provider(payload: dict[str, Any]) -> tuple[str, Any]:
    """⚠️ 텍스트 모델을 흉내낸다 — 사진을 못 봤음에도 **자신 있게** 답한다."""
    return json.dumps({"status": "pass", "confidence": 0.95}), make_model_usage()


def _gateway(*, vision_capable: bool = False) -> StaticModelGateway:
    return StaticModelGateway(
        provider=_provider,
        provider_name="anthropic",
        model_name="claude",
        vision_capable=vision_capable,
    )


def _driver(*, vision_capable: bool) -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=_gateway(vision_capable=vision_capable),
        policy=make_policy(),
        budget=_BUDGET,
    )


def test_a_photo_judgment_is_refused_by_a_blind_gateway() -> None:
    """🔒 거절은 `invalid` 로 나온다 — **pass 가 아니다.**"""
    judgment = _driver(vision_capable=False).evaluate(
        identity=make_identity(), checklist=["청소"], photo_ref="p.jpg", data_class="public"
    )

    assert judgment.status == "invalid"
    assert judgment.confidence == 0.0
    assert "vision encoder" in (judgment.reason or "")


def test_the_same_photo_passes_when_the_slot_actually_sees_images() -> None:
    """🥇 **양성 대조.** 없으면 위 거절이 *"이 경로가 아예 죽었다"* 로도 통과한다."""
    judgment = _driver(vision_capable=True).evaluate(
        identity=make_identity(), checklist=["청소"], photo_ref="p.jpg", data_class="public"
    )

    assert judgment.status == "pass"


def _request(payload: dict[str, Any], *, profile: str) -> ModelRequest:
    policy = make_policy()
    common: dict[str, Any] = {
        "request_id": "req-1",
        "purpose": "okf_ingest",
        "data_class": "public",
        "redaction_profile": profile,
        "trace_policy": "redacted_trace",
        "legal_basis": "legitimate_interest",
        "consent_refs": (),
    }
    return ModelRequest(
        identity=make_identity(),
        pii_categories=(),
        eval_sampling_policy="none",
        retention_class="short",
        provider_allowlist=policy.provider_allowlist,
        model_policy_version=policy.model_policy_version,
        prompt_ref="p:v1",
        raw_payload=payload,
        privacy_decision=PrivacyDecision(
            decision_id="pd:req-1",
            policy_version=policy.policy_version,
            data_classification_row_id="DCM-000",
            data_classification_policy_ref=policy.data_classification_policy_ref,
            allowed_provider_transfer=True,
            **common,
        ),
        **common,
    )


@pytest.mark.parametrize("key", ["image_data", "image_url", "signed_url", "photo_ref"])
def test_every_image_key_is_refused_by_a_blind_gateway(key: str) -> None:
    result = _gateway().complete(
        _request({"prompt": "판정하라", key: "x"}, profile="vision"), make_policy(), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK
    assert key in (result.reason or "")


def test_okf_text_extraction_is_not_caught_by_the_guard() -> None:
    """🔴 `okf_ingest` 는 **텍스트 추출**에도 쓰인다(`lightrag_bridge.py`).

    그래서 가드는 프로필이 아니라 **payload 에 실린 것**을 본다. 프로필로 판별했으면
    지식그래프 인입이 통째로 멈췄을 것이고, 그 증상은 인입 장애처럼 보였을 것이다 —
    원인과 전혀 닮지 않게.
    """
    result = _gateway().complete(
        _request({"prompt": "엔티티를 뽑아라", "system_prompt": "형식"}, profile="okf_ingest"),
        make_policy(),
        _BUDGET,
    )

    assert result.decision is not ModelDecision.BLOCK


def test_the_deepseek_text_provider_really_does_drop_images() -> None:
    """🥇 위 가드의 **전제를 직접 잰다.**

    이 단언이 없으면 가드는 산문이 된다 — *"텍스트 모델은 이미지를 못 본다고 들었다."*
    언젠가 DeepSeek 이 비전을 얻고 `_to_messages` 가 이미지 키를 읽기 시작하면 이것이
    빨개지고, 그때 이 결정을 다시 읽으면 된다.
    """
    from src.infrastructure.model.openai_provider import _to_messages

    messages = _to_messages(
        {
            "prompt": "vision:checklist:v1",
            "photo_ref": "p.jpg",
            "image_data": "BASE64",
            "checklist": ["청소"],
        }
    )

    blob = json.dumps(messages, ensure_ascii=False)
    assert "BASE64" not in blob, "이미지가 실렸다 — 가드의 전제가 바뀌었다"
    assert "p.jpg" not in blob
    assert "청소" not in blob


def test_only_the_okf_vision_slot_declares_itself_vision_capable() -> None:
    """🔒 `vision_capable=True` 는 **진짜 비전 모델 앞에만** 붙는다.

    제품 게이트웨이에 이 플래그가 붙으면 가드가 그 자리에서 무력해진다 — 코드 한 줄로
    조용히 되돌릴 수 있는 종류의 변경이라 센서로 등재한다.
    """
    declaring: list[str] = []
    for path in _SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name != "StaticModelGateway":
                continue
            for kw in node.keywords:
                if kw.arg == "vision_capable" and getattr(kw.value, "value", None) is True:
                    declaring.append(path.relative_to(_SRC.parent).as_posix())

    assert sorted(set(declaring)) == ["src/infrastructure/composition/parts.py"], (
        "비전 선언이 새로 생겼다: "
        + ", ".join(sorted(set(declaring)))
        + "\n→ 그 슬롯의 provider 가 **정말 이미지를 읽는지** 확인하고, 맞다면 이 목록을 늘려라."
    )
