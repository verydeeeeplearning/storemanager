"""수기 주문 수량과 입고 수량을 대조하는 순수 규칙 (P71-F034/F032).

공급자 기능이 없으므로 점주가 직접 적은 주문 기록과 입고 기록만 대조한다.
이 모듈은 입출력과 외부 의존이 없고, 서버가 저장하는 수량 상태와 이동 중 수량을
한 곳에서 정한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

QuantityStatus = Literal["complete", "short", "excess"]


@dataclass(frozen=True)
class OrderedLine:
    sku: str
    unit: str
    quantity: int


def ordered_lines(
    proposal_lines: Iterable[Mapping[str, Any]],
    edited_lines: Iterable[Mapping[str, Any]],
) -> dict[str, OrderedLine]:
    """점주가 실제로 주문한 품목별 수량을 구한다.

    준비본의 수량이 기본이고, 주문 기록에 적힌 수정 줄은 같은 품목의 수량만 바꾼다.
    """
    ordered = {
        str(line["sku"]): OrderedLine(str(line["sku"]), str(line["unit"]), int(line["quantity"]))
        for line in proposal_lines
    }
    for edited in edited_lines:
        sku = str(edited["sku"])
        base = ordered.get(sku)
        if base is not None:
            ordered[sku] = OrderedLine(sku, base.unit, int(edited["quantity"]))
    return ordered


def received_totals(events: Iterable[Iterable[Mapping[str, Any]]]) -> dict[str, Decimal]:
    """입고 기록 전체에서 품목별 누적 수량을 구한다."""
    totals: dict[str, Decimal] = {}
    for lines in events:
        for line in lines:
            sku = str(line["sku"])
            totals[sku] = totals.get(sku, Decimal(0)) + Decimal(str(line["quantity"]))
    return totals


def quantity_status(
    ordered: Mapping[str, OrderedLine], received: Mapping[str, int | Decimal]
) -> QuantityStatus:
    """누적 입고 수량이 주문 수량과 맞는지 판단한다.

    하나라도 주문보다 많으면 `excess`다. 그렇지 않고 하나라도 모자라면 `short`다.
    모든 품목이 정확히 맞을 때만 `complete`다.
    """
    if any(received.get(sku, 0) > line.quantity for sku, line in ordered.items()):
        return "excess"
    if any(sku not in ordered for sku in received):
        return "excess"
    if any(received.get(sku, 0) < line.quantity for sku, line in ordered.items()):
        return "short"
    return "complete"


def remaining_inbound(
    ordered: Mapping[str, OrderedLine], received: Mapping[str, int | Decimal]
) -> dict[tuple[str, str], Decimal]:
    """아직 도착하지 않은 수량을 (품목, 단위)별로 구한다. 0 이하인 품목은 뺀다."""
    remaining: dict[tuple[str, str], Decimal] = {}
    for sku, line in ordered.items():
        left = Decimal(line.quantity) - received.get(sku, 0)
        if left > 0:
            remaining[(sku, line.unit)] = left
    return remaining
