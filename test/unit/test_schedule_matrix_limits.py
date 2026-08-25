"""근무표 히트맵의 법정 상수가 **백엔드와 같은 값인가** (PLAN_56 Phase 7 항목 7.2).

## 🔴 왜 Python 이 TS 를 읽는가

`web/lib/schedule-matrix.ts` 는 야간 밴드(22:00~06:00)와 연속근무 한도(6일)를 써서
셀을 칠한다. 그 값의 **정본은 백엔드** `LaborLimits` 다 — 제56조·제55조가 근거다.

둘이 갈리면 화면과 백엔드가 **서로 다른 법**을 말하게 되고, 그 불일치는 어느 쪽도
빨갛게 만들지 않는다: 각자 자기 상수로 자기 테스트를 통과한다.

🥇 **경계를 넘는 계약은 양쪽에 닿는 언어에 둔다** (`[[sensor-cannot-reach-across-the-boundary]]`).
   vitest 는 `.py` 를 읽을 수 없다. pytest 는 둘 다 읽는다.

⚠️ 이 레포는 같은 값이 *"6군데 4이름 2타입"* 으로 흩어진 것을 이미 겪었다
   (`[[timezone-boundary-defects]]`). 그때의 교훈이 **"고칠 때 자기 상수 만들지 마라"** 였다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.services.labor_constraints import DEFAULT_LIMITS

_MATRIX_TS = Path(__file__).resolve().parents[2] / "web/lib/schedule-matrix.ts"

#: TS 쪽 상수 이름 → 백엔드 `LaborLimits` 필드 이름.
_MIRRORED = {
    "NIGHT_START_HOUR": "night_start_hour",
    "NIGHT_END_HOUR": "night_end_hour",
    "MAX_CONSECUTIVE_DAYS": "max_consecutive_days",
}


def _declared(source: str, name: str) -> int | None:
    """`export const NAME = 22;` 에서 22 를 뽑는다.

    🔒 `count(...) == 1` 로 못박는다 — `in` 은 *"어딘가에 있다"* 만 묻고, 그 이름이
       주석에도 있으면 선언을 지워도 초록이 된다(`[[grep-shaped-conclusions]]` 네 번째).
    """
    matches = re.findall(rf"^export const {name} = (\d+);$", source, flags=re.MULTILINE)
    return int(matches[0]) if len(matches) == 1 else None


@pytest.mark.parametrize(("ts_name", "field"), sorted(_MIRRORED.items()))
def test_the_web_heatmap_uses_the_backends_number(ts_name: str, field: str) -> None:
    source = _MATRIX_TS.read_text(encoding="utf-8")
    declared = _declared(source, ts_name)
    assert declared is not None, f"{_MATRIX_TS.name} 에 `export const {ts_name} = <숫자>;` 가 없다"
    assert declared == getattr(DEFAULT_LIMITS, field), (
        f"{ts_name}={declared} 인데 백엔드 LaborLimits.{field}"
        f"={getattr(DEFAULT_LIMITS, field)} 다 — 화면과 백엔드가 다른 법을 말한다"
    )


def test_the_probe_can_actually_fail() -> None:
    """🔒 **양성 대조.** 열거가 0건이면 위 검사는 전부 공허하게 통과한다.

    ⚠️ 이 파일을 만들며 실제로 겪은 함정은 아니지만, 이 레포에서 *"없는 것을 세고
       초록"* 이 반복해서 나왔다(`[[register-gaps-as-sensors]]`). 없는 이름을 물어
       `None` 이 나오는지 확인해 탐침이 살아 있음을 보인다.
    """
    source = _MATRIX_TS.read_text(encoding="utf-8")
    assert _declared(source, "NIGHT_START_HOUR") is not None
    assert _declared(source, "THERE_IS_NO_SUCH_CONSTANT") is None
