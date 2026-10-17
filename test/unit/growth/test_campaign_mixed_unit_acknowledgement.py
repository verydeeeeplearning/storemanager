"""F10 단위가 섞인 재고의 점주 확인 규칙 (P71-F040b).

사용자 결정(2026-10-10): 재고 단위가 섞인 매장은 점주가 '재고 비교가 정확하지 않을 수 있음'을
확인한 기록이 있을 때만 캠페인 계획을 허용한다. 이 파일은 그 순수 규칙만 시험한다.
"""

from src.domain.services.campaign_opportunity import (
    INVENTORY_BASIS_ACKNOWLEDGEMENT_REQUIRED,
    INVENTORY_BASIS_EXACT_UNIT,
    INVENTORY_BASIS_NOT_ACKNOWLEDGEABLE,
    INVENTORY_BASIS_REFERENCE_ONLY,
    MIXED_UNIT_ACK_ROLES,
    StockLine,
    decide_inventory_basis,
    summarize_stock_by_unit,
    unit_composition_fingerprint,
)

_MIXED = [StockLine("beans", "kg", 100, True), StockLine("cups", "ea", 500, True)]


def test_composition_lists_every_line_by_sku_and_unit_without_quantity() -> None:
    summary = summarize_stock_by_unit(
        [StockLine("cups", "ea", 500, True), StockLine("beans", "kg", 100, True)]
    )

    assert summary.composition == (("beans", "kg", True), ("cups", "ea", True))


def test_reference_total_adds_every_line_regardless_of_unit() -> None:
    """단위를 무시한 합계는 쿠폰 상한 비교의 참고값으로만 쓰인다(F040 이전 동작과 같다)."""
    summary = summarize_stock_by_unit([*_MIXED, StockLine("tape", "box", 7, False)])

    assert summary.reference_total_units == 607
    # 정확한 합계는 여전히 없다.
    assert summary.total_units is None


def test_fingerprint_ignores_order_and_quantity() -> None:
    first = summarize_stock_by_unit(_MIXED).composition
    reordered = summarize_stock_by_unit(list(reversed(_MIXED))).composition
    refilled = summarize_stock_by_unit(
        [StockLine("beans", "kg", 1, True), StockLine("cups", "ea", 9999, True)]
    ).composition

    assert unit_composition_fingerprint(first) == unit_composition_fingerprint(reordered)
    assert unit_composition_fingerprint(first) == unit_composition_fingerprint(refilled)
    assert len(unit_composition_fingerprint(first)) == 64


def test_fingerprint_changes_when_the_unit_composition_changes() -> None:
    base = unit_composition_fingerprint(summarize_stock_by_unit(_MIXED).composition)
    unit_changed = unit_composition_fingerprint(
        summarize_stock_by_unit(
            [StockLine("beans", "kg", 100, True), StockLine("cups", "box", 500, True)]
        ).composition
    )
    line_added = unit_composition_fingerprint(
        summarize_stock_by_unit([*_MIXED, StockLine("milk", "l", 3, True)]).composition
    )
    line_removed = unit_composition_fingerprint(summarize_stock_by_unit(_MIXED[:1]).composition)
    verification_lost = unit_composition_fingerprint(
        summarize_stock_by_unit(
            [StockLine("beans", "kg", 100, True), StockLine("cups", "ea", 500, False)]
        ).composition
    )

    assert len({base, unit_changed, line_added, line_removed, verification_lost}) == 5


def test_single_unit_stock_needs_no_acknowledgement() -> None:
    summary = summarize_stock_by_unit([StockLine("beans", "kg", 100, True)])

    assert decide_inventory_basis(summary, acknowledged=False) == INVENTORY_BASIS_EXACT_UNIT
    assert decide_inventory_basis(summary, acknowledged=True) == INVENTORY_BASIS_EXACT_UNIT


def test_mixed_units_need_an_acknowledgement_and_then_become_reference_only() -> None:
    summary = summarize_stock_by_unit(_MIXED)

    assert (
        decide_inventory_basis(summary, acknowledged=False)
        == INVENTORY_BASIS_ACKNOWLEDGEMENT_REQUIRED
    )
    assert decide_inventory_basis(summary, acknowledged=True) == INVENTORY_BASIS_REFERENCE_ONLY


def test_unverified_unit_lines_can_never_be_acknowledged_into_a_plan() -> None:
    """정책 단위와 어긋난 줄은 환산 규칙이 없다. 확인으로 열 수 있는 대상이 아니다."""
    summary = summarize_stock_by_unit(
        [StockLine("beans", "kg", 100, True), StockLine("cups", "box", 7, False)]
    )

    for acknowledged in (False, True):
        assert (
            decide_inventory_basis(summary, acknowledged=acknowledged)
            == INVENTORY_BASIS_NOT_ACKNOWLEDGEABLE
        )


def test_only_owner_and_hq_admin_may_acknowledge() -> None:
    assert frozenset({"owner", "hq_admin"}) == MIXED_UNIT_ACK_ROLES
