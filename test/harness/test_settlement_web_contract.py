"""정산 상태·경고의 웹 문구가 정본 enum과 어긋나지 않습니다."""

import re
from pathlib import Path

from src.domain.services.settlement_reconciliation import SettlementStatus, SettlementWarning

SOURCE = Path(__file__).resolve().parents[2] / "web/lib/settlement.ts"


def _keys(name: str) -> set[str]:
    text = SOURCE.read_text(encoding="utf-8")
    match = re.search(rf"export const {name} = \{{(.*?)\}} as const", text, re.S)
    assert match is not None
    return set(re.findall(r"\b([a-z][a-z_]*)\s*:", match.group(1)))


def test_every_settlement_status_and_warning_has_a_web_label():
    assert _keys("SETTLEMENT_STATUS") == {item.value for item in SettlementStatus}
    assert _keys("SETTLEMENT_WARNINGS") == {item.value for item in SettlementWarning}
