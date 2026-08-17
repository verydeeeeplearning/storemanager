"""사용량이 **싱크가 읽는 이름**으로 나가는가 (PLAN_51 Phase 7 · 5번 A안).

## 왜 별 테스트인가 — `storeos.usage.*` 를 Langfuse 는 하나도 읽지 않았다

`test_usage_projection.py` 는 `storeos.usage.input_tokens == "1200"` 을 확인하고 통과했다.
그런데 Langfuse 를 **실제로 조회**하니 전부 0이었다:

    model.turn  type=SPAN  usage={input:0, output:0}  costDetails={}  latency=0.872

속성은 실재했지만 **그 일을 하지 못했다** — `[[existence-check-is-not-correctness]]`. 동작한
것은 `latency` 뿐이고 그건 span 폭에서 나오므로 이름과 무관하다. 나는 내가 쓴 필드를 되읽고
배달됐다고 보고했다(`[[true-return-value-is-not-delivery]]` 의 새 형태 — 반대편 시스템을
조회하긴 했으나 **내가 채운 칸**을 읽었다).

## 무슨 이름이어야 하나 — 실측 (2026-08-17, self-host Langfuse)

| 보낸 이름 | type | model | 토큰 | costDetails |
|---|---|---|---|---|
| `storeos.usage.*` | SPAN | – | 0 | `{}` |
| `gen_ai.*` (벤더 중립 semconv) | GENERATION | ✅ | ✅ | **`{}`** |
| `langfuse.observation.cost_details` | GENERATION | ✅ | ✅ | **✅** |

즉 `AGENTS.md §5` "벤더 접두사 금지" 예외는 비평(M-7)이 예상한 4~5개가 아니라 **비용 1개**다.
타입·모델·토큰은 벤더 중립 이름으로 전부 된다. 사용자 결정 = **A안**(예외 1개 허용).

## 비용 키는 `total` 이어야 한다 — 단위를 이름에 담을 수 없다

`{"krw": 47}` 로 보내면 `costDetails` 에는 남지만 `calculatedTotalCost` 가 **0** 이다(실측)
— 집계·알림이 죽는다. 그래서 `total` 을 쓰고, 단위의 정본은 `storeos.usage.cost_krw` 가
함께 실려 유지한다. `{"input":…,"output":…}` 로 주면 Langfuse 가 스스로 합산한다.

## 타입은 넓히지 않았다

`gen_ai.usage.*` 는 문자열·정수 **둘 다** 파싱된다(실측). 그래서 투영의 `dict[str, str]`
계약을 건드릴 이유가 없다.

## 🔒 예외 허용 목록을 센서로 등재한다

§5 는 지금까지 **주석**이었다(`observability.py:230`). 주석은 다음 벤더 접두사가 조용히
들어오는 것을 막지 못한다 — 그래서 여기서 집합으로 고정한다(`[[register-gaps-as-sensors]]`).
"""

from __future__ import annotations

import json

from src.domain.services.observability import to_langfuse_otlp_attributes

from test.unit.observability.test_usage_projection import USAGE, _envelope

#: 벤더 이름을 접두사로 쓰는 것이 **허용된** 속성. 늘리려면 §5 예외를 넓히는 결정이 선행한다.
VENDOR_PREFIXED_ALLOWLIST = frozenset(
    {
        "langfuse.session.id",  # 세션 묶기 — 없으면 `sessionId: null`(2026-08-15 실측)
        "langfuse.observation.cost_details",  # 비용 집계 — `gen_ai.*` 로는 안 된다(A안)
    }
)

#: 벤더 중립이므로 예외가 아니다 — OTel semantic conventions.
NEUTRAL_PREFIXES = ("storeos.", "gen_ai.")


def test_tokens_and_model_go_out_under_vendor_neutral_names() -> None:
    """🔑 `gen_ai.*` 하나로 type=GENERATION · model · 토큰이 전부 채워진다(실측)."""
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    assert attrs["gen_ai.request.model"] == "deepseek-chat"
    assert attrs["gen_ai.usage.input_tokens"] == "1200"
    assert attrs["gen_ai.usage.output_tokens"] == "340"


def test_cost_goes_out_under_the_one_name_langfuse_aggregates() -> None:
    """비용만 벤더 접두사를 요구한다. `total` 키여야 `calculatedTotalCost` 가 채워진다."""
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    assert json.loads(attrs["langfuse.observation.cost_details"]) == {"total": 47}


def test_our_namespace_keeps_the_unit_of_record() -> None:
    """`total` 은 단위를 못 담으므로 KRW 표기는 우리 이름이 계속 소유한다."""
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    assert attrs["storeos.usage.cost_krw"] == "47"


def test_absent_usage_adds_no_sink_readable_attribute() -> None:
    """미지와 0 은 다르다 — 사용량이 없으면 GENERATION 으로 승격하지도 않는다."""
    attrs = to_langfuse_otlp_attributes(_envelope())

    assert not [key for key in attrs if key.startswith("gen_ai.")]
    assert "langfuse.observation.cost_details" not in attrs


def test_vendor_prefixed_attributes_are_exactly_the_allowlist() -> None:
    """🔒 §5 예외 집합을 고정한다 — 주석은 다음 벤더 접두사를 막지 못한다.

    양성 대조를 함께 둔다: 허용 목록이 **비어 있지 않고** 실제로 발화되고 있어야 한다
    (`[[register-gaps-as-sensors]]` — 열거 0건이면 단언이 공허하다).
    """
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    vendor_prefixed = {key for key in attrs if not key.startswith(NEUTRAL_PREFIXES)}

    assert vendor_prefixed == set(VENDOR_PREFIXED_ALLOWLIST), (
        "벤더 접두사 속성이 허용 목록과 다르다 — §5 예외를 넓히는 결정이 선행해야 한다"
    )
    assert vendor_prefixed, "양성 대조 실패: 허용 목록이 실제로 발화되지 않았다"
