"""F10 캠페인 **사유 코드**를 실제로 방출시켜 화면 번역표와 맞춘다 (PLAN_54 C7 Phase 1).

## 왜 enum 대조로는 못 잡나

다른 어휘는 `StrEnum` 이나 `Literal` 이 정본이라 `test_contract_enum_label_parity.py` 가
AST 로 읽는다. 그런데 캠페인 **사유**는 계약 목록이 아니라 **계산된 문자열**이다 —
`f"{code}_missing"` 열한 개와 분기마다 붙는 리터럴 열하나. 그것을 센서에 손으로 옮겨
적으면 검사가 아니라 **정의**가 된다(이 레포가 반복해 경계한 모양이다).

## 그래서 대신 하는 일

**진짜 함수를 돌린다.** 모든 분기를 지나도록 입력을 만들고, `compose_campaign_opportunity`
가 실제로 돌려주는 `outcome`·`reasons` 를 모아 화면 번역표와 집합 비교한다. 재구성이
아니라 **관찰**이라 계산식이 바뀌면 그대로 따라온다.

🔴 이 파일이 잡으려는 결함은 조용하다. 사유 하나가 번역표에서 빠지면 화면은 정상으로
   보이고, **그 사유가 실제로 발생하는 날에만** 영문 은어가 한 줄 샌다. 그런 줄은
   *"최근 수신거부가 많아 보류합니다"* 처럼 점주가 반드시 읽어야 하는 문장이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.campaign_opportunity import (
    CAMPAIGN_OUTCOMES,
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)

_ROOT = Path(__file__).resolve().parents[2]
_FEATURE_VOCAB = _ROOT / "web" / "lib" / "feature-vocab.ts"

#: 모든 분기를 통과하는 입력. 🔒 값은 **정상 조합**이고, 각 사례가 하나씩만 어긋난다 —
#: 두 가지를 동시에 어긋내면 앞의 분기에서 반환돼 뒤 코드가 방출되지 않는다.
_HEALTHY = {
    "forecast_quality": 0.9,
    "forecast_is_stale": False,
    "expected_demand_units": 10,
    "capacity_units": 100,
    "inventory_available": True,
    "direct_cost_margin_floor_met": True,
    "consented_audience_count": 50,
    "quiet_hours_blocked": False,
    "budget_available": True,
    "recent_complaint_rate": 0.0,
    "recent_opt_out_rate": 0.0,
}

#: (설명, 바꿀 필드) — 하나씩 어긋내며 사유를 방출시킨다.
_CASES: tuple[tuple[str, dict[str, object]], ...] = (
    ("정상", {}),
    *(
        (f"{field} 없음", {field: None})
        # 🔒 필드 목록을 손으로 적지 않는다 — 정상 조합의 키가 곧 필수 입력 전체다.
        for field in _HEALTHY
    ),
    ("예측이 낡음", {"forecast_is_stale": True}),
    ("예측 정확도 미달", {"forecast_quality": 0.1}),
    ("재고 부족", {"inventory_available": False}),
    ("마진 미달", {"direct_cost_margin_floor_met": False}),
    ("동의 고객 없음", {"consented_audience_count": 0}),
    ("발송 금지 시간", {"quiet_hours_blocked": True}),
    ("예산 없음", {"budget_available": False}),
    ("불만율 높음", {"recent_complaint_rate": 0.9}),
    ("수신거부율 높음", {"recent_opt_out_rate": 0.9}),
    ("여유 수량 적음", {"capacity_units": 12}),
)


def _emitted() -> tuple[set[str], set[str]]:
    """(방출된 outcome 집합, 방출된 reason 코드 집합)."""

    outcomes: set[str] = set()
    reasons: set[str] = set()
    for _, override in _CASES:
        decision = compose_campaign_opportunity(
            CampaignOpportunityInputs(**{**_HEALTHY, **override})  # type: ignore[arg-type]
        )
        outcomes.add(decision.outcome)
        reasons |= set(decision.reasons)
    return outcomes, reasons


def _label_keys(name: str) -> set[str]:
    """`const NAME: Record<string, string> = { key: '…' }` 의 키 집합.

    ⚠️ 주석을 먼저 걷어낸다 — 이 레포의 주석은 **틀렸던 옛 값**을 설명으로 인용한다.
    """

    source = _FEATURE_VOCAB.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    match = re.search(rf"const\s+{name}\s*:\s*Record<[^,<>]+,\s*[^>]+>\s*=\s*\{{", source)
    assert match, f"{name} 표를 못 찾았다 — 이름이 바뀌었으면 이 센서도 옮겨라"
    depth = 0
    start = match.end() - 1
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                body = source[start + 1 : index]
                break
    else:  # pragma: no cover - 파서가 균형을 못 찾으면 검사가 공허해진다
        raise AssertionError(f"{name} 표의 중괄호가 안 맞는다")
    return set(re.findall(r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", body))


def test_the_branches_actually_run() -> None:
    """🔒 양성 대조 — 사례가 분기를 실제로 갈라야 아래 비교가 의미를 갖는다."""

    outcomes, reasons = _emitted()
    assert outcomes == set(CAMPAIGN_OUTCOMES), (
        f"네 결과를 다 방출하지 못했다: {sorted(outcomes)}. 사례가 앞 분기에서 걸려 "
        "뒤 코드가 실행되지 않았을 수 있다 — 그러면 아래 비교가 공허하다."
    )
    # 열한 개의 `_missing` 과 열한 개의 분기 사유. 개수가 줄면 사례가 덮지 못한 것이다.
    assert len(reasons) >= 22, f"사유가 {len(reasons)}종뿐이다 — 사례가 분기를 덜 덮는다"


def test_every_emitted_reason_has_korean() -> None:
    """🔴 방출되는 사유는 **전부** 번역돼야 한다.

    빠지면 화면은 정상으로 보이고, 그 사유가 실제로 발생하는 날에만 영문 은어가 샌다.
    """

    _, reasons = _emitted()
    labelled = _label_keys("CAMPAIGN_REASON_LABEL")
    missing = sorted(reasons - labelled)
    assert not missing, (
        f"번역이 없는 사유: {missing}. `web/lib/feature-vocab.ts` 의 "
        "`CAMPAIGN_REASON_LABEL` 에 우리말을 더하라."
    )


def test_the_label_table_has_no_invented_codes() -> None:
    """🔒 반대 방향 — 표에만 있고 **방출되지 않는** 코드는 죽은 항목이다.

    죽은 항목은 해롭지 않아 보이지만, 그것이 있으면 *"이 어휘는 다 덮여 있다"* 는 인상을
    주면서 실제 커버리지를 가린다. 실제로 `forecast_peak_units_proxy` 가 한계 표에
    섞여 있었다 — 그것은 사유도 한계도 아니라 `capacity_basis` 필드 값이었다.
    """

    _, reasons = _emitted()
    labelled = _label_keys("CAMPAIGN_REASON_LABEL")
    extra = sorted(labelled - reasons)
    assert not extra, f"방출되지 않는 사유가 표에 남아 있다: {extra}"
