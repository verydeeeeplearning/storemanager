"""시연 시드가 심는 **영업일**이 서울 날짜인가.

## 왜 이 센서가 생겼나 (실측 2026-08-21)

시연 전날 밤에 시드를 돌리고 다음 날 아침 마진 화면(`/store/margin`)을 열면 **빈 화면**이었다.
실행 중인 API 에 직접 물어 확인했다:

    date=2026-08-21 → calculation_status "complete"  (칠곡 63.1% / 광안·수성 67.3%)
    date=2026-08-22 → calculation_status "blocked"   lines []  missing_fields ["sales"]

원인은 **같은 "오늘"을 두 코드가 다른 시간대로 읽는 것**이었다:

| 곳 | 무엇을 쓰나 |
|---|---|
| 시드 | `NOW.date()` — `NOW = datetime.now(UTC)` 이므로 **UTC 날짜** |
| 화면 | `seoulToday()` = `Intl.DateTimeFormat` `Asia/Seoul` (`web/lib/ops-deep.ts:75`) |
| 백엔드 | `COALESCE(business_date, …)=%s` **정확히 일치** (`finance.py:272`) |

KST = UTC+9 이므로 **KST 00:00~09:00 에 시드하면 전날 날짜가 박힌다.** 하루 중 9시간만
틀리고 15시간은 맞으므로, 낮에 확인하면 영원히 정상으로 보인다. 시연 당일 아침 재시드는
가장 자연스러운 행동인데 그것이 정확히 결함을 **확정**하는 시각대다.

🔒 **빈 목록은 렌더에 성공한다.** 증상이 오류가 아니라 *"판매 기록이 아직 없습니다"* 라는
   정상 문구라, 스위트도 사람도 조용하다. 시드의 `verify()` 는 `sales`·`menu_costs` 를
   **한 번도 세지 않는다**(stores·cases·proposals·policies 만 본다).

⚠️ **`NOW.date()` 는 한 곳이 아니라 세 곳이었다** — 매출 영업일(F05)뿐 아니라 지원사업
   `apply_start`(F06)와 동의기록 `version` 도 같은 병을 앓고 있었다. 진단은 한 곳만 지목했다.
   그래서 이 센서는 값 하나가 아니라 **`NOW.date()` 가 모듈에서 사라졌는지**를 함께 본다.
"""

from __future__ import annotations

import ast
import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "scripts" / "seed" / "seed_cheongsolro9_demo.py"


def _load() -> ModuleType:
    """시드 모듈을 부작용 없이 import 한다 (`main()` 은 `__main__` 가드 뒤에 있다)."""
    spec = importlib.util.spec_from_file_location("cs9_seed_under_test", SEED)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        # 🔴 결함이 사는 창(KST 00:00~09:00). UTC 날짜로 읽으면 8/21 이 된다.
        (datetime(2026, 8, 21, 23, 30, tzinfo=UTC), date(2026, 8, 22)),
        # KST 자정 정각 경계.
        (datetime(2026, 8, 21, 15, 0, tzinfo=UTC), date(2026, 8, 22)),
        # KST 자정 1분 전 — 아직 전날이다.
        (datetime(2026, 8, 21, 14, 59, tzinfo=UTC), date(2026, 8, 21)),
        # 낮 시간대. 두 시간대가 일치하므로 이것만으로는 결함을 못 잡는다.
        (datetime(2026, 8, 22, 10, 5, tzinfo=UTC), date(2026, 8, 22)),
    ],
)
def test_seed_business_date_is_seoul(moment: datetime, expected: date) -> None:
    module = _load()
    assert module.seoul_date(moment) == expected


def test_the_failing_window_actually_differs_from_utc() -> None:
    """🔒 양성 대조 — 위 첫 케이스가 **공허하지 않다**는 증거.

    두 시간대가 같은 답을 내는 시각만 골라 두면 테스트는 통과하면서 아무것도 지키지 않는다.
    """
    moment = datetime(2026, 8, 21, 23, 30, tzinfo=UTC)
    assert moment.date() == date(2026, 8, 21), "UTC 날짜는 전날이어야 이 대조가 성립한다"
    module = _load()
    assert module.seoul_date(moment) != moment.date()


def test_module_constant_matches_helper() -> None:
    """시드가 실제로 쓰는 상수가 헬퍼와 같은 값이어야 한다 (헬퍼만 고치고 호출부가 남는 것 방지)."""
    module = _load()
    assert module.SEOUL_TODAY == module.seoul_date(module.NOW)


def test_no_utc_calendar_date_remains_in_seed() -> None:
    """`NOW.date()` 가 모듈에서 사라졌는가 — 세 곳 중 하나만 고치는 것을 막는다.

    🔒 문자열 검색이 아니라 **AST** 다. 이 파일의 docstring·주석이 `NOW.date()` 를 여러 번
       인용하므로 문자열 센서는 자기 설명에 헛맞는다(이 레포가 이미 겪은 형태).
    """
    tree = ast.parse(SEED.read_text(encoding="utf-8"))
    offenders = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "date"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "NOW"
    ]
    assert offenders == [], (
        f"`NOW.date()` 는 UTC 달력 날짜다 — 서울 날짜(`SEOUL_TODAY`)를 써라. 줄: {offenders}"
    )
