"""P71-F027: 세무 전달 파일의 점검 코드가 백엔드 정본과 웹 라벨 사이에서 어긋나지 않는가.

라벨 키가 틀리면 그 코드가 올 때만 영문 코드가 화면에 한 줄 샌다. 화면은 정상으로 보이므로 아무도
모른다. 그래서 웹 라벨 표의 키를 소스에서 읽어 도메인의 코드 목록과 맞대고, 도메인이 실제로 내보내는
코드가 그 목록 안에 있는지도 확인한다.

이 파일에 표 이름이 나오는 것은 의도다. `test_web_label_tables_are_registered.py`는 이름이 `test/`
어디에도 없는 라벨 표의 개수를 센다. 이 표는 여기서 실제로 검사되므로 그 개수에 더하지 않는다.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from src.domain.services.tax_handoff import (
    GAP_CODE_PREFIXES,
    DayFigures,
    ExcludedMenu,
    HandoffInput,
    MenuFigure,
    PurchaseFigure,
    build_handoff,
)

_ROOT = Path(__file__).resolve().parents[2]
_TS = (_ROOT / "web/lib/tax-handoff.ts").read_text(encoding="utf-8")
_STORE = "11111111-1111-4111-8111-111111111111"


def _label_keys() -> set[str]:
    start = _TS.index("const GAP_LABELS")
    body = _TS[_TS.index("{", start) :]
    end = re.search(r"^\};", body, re.M)
    assert end is not None, "GAP_LABELS 표의 끝을 찾지 못했다"
    return set(re.findall(r"^\s*['\"]?([A-Za-z_]+)['\"]?:", body[: end.start()], re.M))


def test_the_extraction_reads_a_real_table() -> None:
    """양성 대조. 추출이 비면 아래 대조가 공허하게 통과한다."""
    assert len(_label_keys()) >= 8


def test_web_labels_cover_exactly_the_backend_gap_codes() -> None:
    assert _label_keys() == set(GAP_CODE_PREFIXES)


def test_every_code_the_domain_emits_has_a_registered_prefix() -> None:
    """도메인이 내는 모든 코드의 앞부분이 목록에 있고, 목록의 모든 코드가 실제로 나올 수 있다."""
    menu = MenuFigure("a", "A", 1, 1000, 100, None)
    days = (
        DayFigures(date(2026, 9, 1), "blocked", (), (), None, 0),
        DayFigures(
            date(2026, 9, 2),
            "partial",
            (menu,),
            (ExcludedMenu("m", 1),),
            5000,
            2,
            missing_fields=("sales.row:x.pos_quality",),
        ),
    )
    purchase = PurchaseFigure(date(2026, 9, 1), "s", "k", "kg", 1, None, "discrepancy", "ref")
    emitted = {
        gap.code.split(":")[0]
        for gap in build_handoff(
            HandoffInput(_STORE, date(2026, 9, 1), date(2026, 9, 2), days, (purchase,), None)
        ).gaps
    }
    emitted |= {
        gap.code.split(":")[0]
        for gap in build_handoff(
            HandoffInput(_STORE, date(2026, 9, 1), date(2026, 9, 2), days, (), None)
        ).gaps
    }
    assert emitted <= set(GAP_CODE_PREFIXES)
    assert emitted == set(GAP_CODE_PREFIXES), "내보낼 수 없는 코드가 목록에 남아 있다"
