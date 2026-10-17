"""P71-F051 판매 원천 의미와 대사.

같은 날짜·매장의 매출이 POS, 파일 가져오기, 직접 입력에서 함께 오면 `sales`에 행이 따로
쌓인다. 이 모듈은 두 가지를 순수 함수로 정한다.

1. 집계에 쓸 행 고르기(`select_counted_rows`): 메뉴 하나에 원천이 둘 이상이면 우선순위가 가장
   높은 원천의 행만 집계에 쓴다. 낮은 원천의 행은 지우지 않고 대사에만 쓴다. 따라서 같은
   판매가 두 번 세어지지 않는다.
2. 대사 결과 만들기(`reconcile_day`): 메뉴마다 원천별 수량을 비교해 일치, 차이, 원천 누락을
   판정한다. 금액은 모든 활성 원천이 금액을 제공할 때만 비교한다.

우선순위는 기본값일 뿐이다. 함수가 순서를 인자로 받으므로 매장별 설정을 나중에 연결할 수 있다.

POS 원천 값 집합은 `src/infrastructure/api/finance.py`의 `_POS_SOURCE_VALUES`와 같아야 한다.
두 목록이 어긋나면 `test/harness/test_sales_import_vocab_parity.py`가 실패한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.value_objects.sales_import import SalesBasis

POS_SOURCE_VALUES: frozenset[str] = frozenset(
    {"pos", "live", "pos_partner", "toss", "tossplace", "toss_place", "payhere", "okpos", "codef"}
)


class SalesSourceKind(StrEnum):
    POS = "pos"
    FILE_IMPORT = "file_import"
    MANUAL_ENTRY = "manual_entry"
    CORRECTION = "correction"


@dataclass(frozen=True)
class SourceSemantics:
    kind: SalesSourceKind
    basis: SalesBasis
    #: 작을수록 우선한다. 정정 행은 순위가 없고 항상 집계에 들어간다.
    rank: int | None
    meaning: str


SOURCE_SEMANTICS: dict[SalesSourceKind, SourceSemantics] = {
    SalesSourceKind.POS: SourceSemantics(
        SalesSourceKind.POS,
        SalesBasis.SALE,
        1,
        "POS가 보낸 판매 거래(서명과 품질 검증을 통과한 행)",
    ),
    SalesSourceKind.FILE_IMPORT: SourceSemantics(
        SalesSourceKind.FILE_IMPORT, SalesBasis.SALE, 2, "점주가 올린 내보내기 파일의 판매 행"
    ),
    SalesSourceKind.MANUAL_ENTRY: SourceSemantics(
        SalesSourceKind.MANUAL_ENTRY, SalesBasis.SALE, 3, "점주가 직접 입력한 판매 수량"
    ),
    SalesSourceKind.CORRECTION: SourceSemantics(
        SalesSourceKind.CORRECTION, SalesBasis.SALE, None, "운영자가 증빙을 붙여 추가한 정정 행"
    ),
}

DEFAULT_PRECEDENCE: tuple[SalesSourceKind, ...] = (
    SalesSourceKind.POS,
    SalesSourceKind.FILE_IMPORT,
    SalesSourceKind.MANUAL_ENTRY,
)


def classify_source(source: object) -> SalesSourceKind:
    """`sales.source` 값을 원천 종류로 바꾼다. 모르는 값은 수기로 본다."""

    value = str(source or "user_input").strip().lower()
    if value in POS_SOURCE_VALUES:
        return SalesSourceKind.POS
    if value == "csv":
        return SalesSourceKind.FILE_IMPORT
    if value == "manual_attestation":
        return SalesSourceKind.CORRECTION
    return SalesSourceKind.MANUAL_ENTRY


def _menu(row: Mapping[str, Any]) -> str:
    return str(row.get("menu_id") or "").strip()


def _is_blocked(row: Mapping[str, Any], kind: SalesSourceKind) -> bool:
    return kind is SalesSourceKind.POS and row.get("pos_quality_blocked") is True


def select_counted_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    precedence: Sequence[SalesSourceKind] = DEFAULT_PRECEDENCE,
) -> list[Mapping[str, Any]]:
    """집계에 쓸 행만 입력 순서대로 돌려준다. 입력을 바꾸지 않는다.

    - 메뉴마다 따로 정한다. 하루 전체가 아니라 메뉴 단위다.
    - 품질 격리된 POS 행은 원천이 있다고 보지 않는다. 그 행은 그대로 흘려 보내 기존 품질
      집계가 세게 하고, 낮은 원천의 행을 가리지 않는다.
    - 정정 행과 메뉴가 없는 행은 항상 통과한다.
    """

    order = {kind: index for index, kind in enumerate(precedence)}
    active: dict[str, set[SalesSourceKind]] = {}
    for row in rows:
        kind = classify_source(row.get("source"))
        menu = _menu(row)
        if menu and kind in order and not _is_blocked(row, kind):
            active.setdefault(menu, set()).add(kind)
    winner = {menu: min(kinds, key=lambda item: order[item]) for menu, kinds in active.items()}
    counted: list[Mapping[str, Any]] = []
    for row in rows:
        kind = classify_source(row.get("source"))
        menu = _menu(row)
        if (
            not menu
            or kind not in order
            or _is_blocked(row, kind)
            or menu not in winner
            or winner[menu] is kind
        ):
            counted.append(row)
    return counted


@dataclass(frozen=True)
class KindTotals:
    kind: str
    row_count: int
    units: int
    amount_krw: int | None


@dataclass(frozen=True)
class MenuReconciliation:
    menu_id: str
    status: str
    by_kind: tuple[KindTotals, ...]
    counted_kind: str | None
    counted_units: int
    missing_kinds: tuple[str, ...]
    units_spread: int
    amount_status: str


@dataclass(frozen=True)
class DayReconciliation:
    business_date: str
    status: str
    kinds_present: tuple[str, ...]
    menus: tuple[MenuReconciliation, ...]
    counts: dict[str, int]
    blocked_row_count: int
    counted_units_total: int
    amount_status: str


def _units(row: Mapping[str, Any]) -> int:
    value = row.get("units_sold")
    if value is None:
        value = row.get("qty")
    return int(value or 0)


def _amount(row: Mapping[str, Any]) -> Decimal | None:
    value = row.get("amount")
    return None if value is None else Decimal(str(value))


def _exact_int(value: Decimal | None) -> int | None:
    if value is None or value != value.to_integral_value():
        return None
    return int(value)


def reconcile_day(
    rows: Iterable[Mapping[str, Any]],
    *,
    business_date: str,
    precedence: Sequence[SalesSourceKind] = DEFAULT_PRECEDENCE,
) -> DayReconciliation:
    """하루치 `sales` 행을 원천별로 비교한다."""

    items = list(rows)
    order = {kind: index for index, kind in enumerate(precedence)}
    blocked = 0
    grouped: dict[str, dict[SalesSourceKind, list[Mapping[str, Any]]]] = {}
    for row in items:
        kind = classify_source(row.get("source"))
        if _is_blocked(row, kind):
            blocked += 1
            continue
        menu = _menu(row)
        if not menu:
            continue
        grouped.setdefault(menu, {}).setdefault(kind, []).append(row)

    compared = [kind for kind in precedence if any(kind in per for per in grouped.values())]
    menus: list[MenuReconciliation] = []
    for menu in sorted(grouped):
        per_kind = grouped[menu]
        totals: list[KindTotals] = []
        amounts: dict[SalesSourceKind, Decimal | None] = {}
        for kind in [*precedence, SalesSourceKind.CORRECTION]:
            kind_rows = per_kind.get(kind)
            if not kind_rows:
                continue
            row_amounts = [_amount(row) for row in kind_rows]
            total_amount = (
                None
                if any(amount is None for amount in row_amounts)
                else sum((a for a in row_amounts if a is not None), Decimal(0))
            )
            amounts[kind] = total_amount
            totals.append(
                KindTotals(
                    kind=kind.value,
                    row_count=len(kind_rows),
                    units=sum(_units(row) for row in kind_rows),
                    amount_krw=_exact_int(total_amount),
                )
            )
        present = [kind for kind in precedence if kind in per_kind]
        missing = tuple(kind.value for kind in compared if kind not in per_kind)
        unit_by_kind = {item.kind: item.units for item in totals}
        unit_values = [unit_by_kind[kind.value] for kind in present]
        spread = (max(unit_values) - min(unit_values)) if unit_values else 0
        if len(compared) < 2:
            status = "single_source"
        elif spread > 0:
            status = "difference"
        elif missing:
            status = "missing_in_source"
        else:
            status = "match"
        winner = min(present, key=lambda item: order[item]) if present else None
        correction_units = unit_by_kind.get(SalesSourceKind.CORRECTION.value, 0)
        counted_units = (unit_by_kind[winner.value] if winner else 0) + correction_units
        comparable = [amounts[kind] for kind in present]
        if len(present) < 2 or any(amount is None for amount in comparable):
            amount_status = "not_comparable"
        elif len({amount for amount in comparable}) == 1:
            amount_status = "match"
        else:
            amount_status = "difference"
        menus.append(
            MenuReconciliation(
                menu_id=menu,
                status=status,
                by_kind=tuple(totals),
                counted_kind=winner.value if winner else None,
                counted_units=counted_units,
                missing_kinds=missing,
                units_spread=spread,
                amount_status=amount_status,
            )
        )

    counts = {
        key: sum(menu.status == key for menu in menus)
        for key in ("match", "difference", "missing_in_source", "single_source")
    }
    if not menus:
        status = "no_data"
    elif counts["difference"]:
        status = "difference"
    elif counts["missing_in_source"]:
        status = "missing_source"
    elif counts["match"]:
        status = "match"
    else:
        status = "single_source"
    amount_statuses = {menu.amount_status for menu in menus}
    day_amount = (
        "difference"
        if "difference" in amount_statuses
        else "match"
        if "match" in amount_statuses
        else "not_comparable"
    )
    return DayReconciliation(
        business_date=business_date,
        status=status,
        kinds_present=tuple(kind.value for kind in compared),
        menus=tuple(menus),
        counts=counts,
        blocked_row_count=blocked,
        counted_units_total=sum(menu.counted_units for menu in menus),
        amount_status=day_amount,
    )
