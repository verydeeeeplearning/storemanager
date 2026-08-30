"""발송 허용 시간대가 **웹과 파이썬에서 같은 숫자인가** (PLAN_54 C7 Phase 7).

## 왜 웹에도 숫자가 있나

발송안 화면은 보내기 전에 **미리** 막아 준다. 백엔드 `CampaignPlanBody` 는 여섯 가지를
한꺼번에 보고 전부 `422` 하나로 답하는데, BFF 가 그것을 *"입력한 내용을 확인한 뒤 다시
시도해 주세요"* 로 접는다 — 문자 4,000자를 다 쓴 뒤 그 한 줄을 받으면 무엇이 틀렸는지
알 방법이 없다.

## 🔴 그래서 규칙이 두 벌이 된다

이 레포는 바로 앞 Phase 에서 **같은 규칙이 두 벌이던 것**을 고쳤다(쓰기는 인라인
리터럴, 읽기는 아예 안 봄). 웹에 사본을 두는 순간 그 위험이 되돌아온다. 사본을 없앨
수는 없으므로(브라우저는 파이썬을 import 하지 못한다) **어긋나는 순간 CI 가 잡게** 한다.

🔒 웹 쪽은 **예의상 미리 보기**이고 서버가 정본이다. 그래도 갈리면 화면이 허용한 시각을
   서버가 막는 상태가 되고, 점주는 자기 입력을 의심하게 된다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.campaign_send_window import (
    CAMPAIGN_SEND_END_HOUR,
    CAMPAIGN_SEND_START_HOUR,
)

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web" / "lib" / "campaign-plan.ts"

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"//[^\n]*")


def _web_constant(name: str) -> int:
    """⚠️ 주석을 먼저 걷어낸다 — 이 레포의 주석은 옛 값을 설명으로 인용한다."""

    source = _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", _WEB.read_text(encoding="utf-8")))
    match = re.search(rf"export const {name} = (?P<value>\d+);", source)
    assert match, f"{name} 을 못 찾았다 — 이름이 바뀌었으면 이 센서도 옮겨라"
    return int(match.group("value"))


def test_the_send_band_matches_the_python_source() -> None:
    assert _web_constant("CAMPAIGN_SEND_START_HOUR") == CAMPAIGN_SEND_START_HOUR
    assert _web_constant("CAMPAIGN_SEND_END_HOUR") == CAMPAIGN_SEND_END_HOUR


def test_the_band_is_not_degenerate() -> None:
    """🔒 양성 대조 — 둘 다 0이면 위 비교가 아무 말도 하지 않는다."""

    assert 0 <= CAMPAIGN_SEND_START_HOUR < CAMPAIGN_SEND_END_HOUR <= 24
