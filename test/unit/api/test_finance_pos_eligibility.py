"""POS quality markers must be honored before finance normalizes sales rows."""

from src.domain.value_objects.manager import DataSourceMode
from src.infrastructure.api.finance import PostgresFinanceService, _source_mode


def _row(**overrides):
    row = {
        "id": "sale-1",
        "menu_id": "coffee",
        "units_sold": 2,
        "qty": 2,
        "amount": 9000,
        "source": "tossplace",
        "source_row_id": "row-1",
        "business_date": "2026-09-10",
        "sold_at": None,
        "ingested_at": None,
        "pos_quality_blocked": False,
    }
    row.update(overrides)
    return row


def test_quarantined_pos_row_is_reported_as_missing_and_excluded() -> None:
    normalized = PostgresFinanceService._normalize_sales(
        [_row(id="quarantined", pos_quality_blocked=True)]
    )

    units, amounts, refs, invalid, missing = normalized
    assert units == {}
    assert amounts == {}
    assert refs == {}
    assert invalid == 1
    assert missing == ["sales.row:quarantined.pos_quality"]


def test_verified_pos_and_manual_rows_remain_eligible() -> None:
    normalized = PostgresFinanceService._normalize_sales(
        [
            _row(id="verified", menu_id="verified", pos_quality_blocked=False),
            _row(
                id="manual",
                menu_id="manual",
                source="user_input",
                pos_quality_blocked=True,
            ),
        ]
    )

    units, amounts, refs, invalid, missing = normalized
    assert units == {"manual": 2, "verified": 2}
    assert amounts == {"manual": 9000, "verified": 9000}
    assert set(refs) == {"manual", "verified"}
    assert invalid == 0
    assert missing == []


def test_unlinked_pos_row_keeps_legacy_direct_ingest_eligible() -> None:
    normalized = PostgresFinanceService._normalize_sales([_row(pos_quality_blocked=None)])

    assert normalized[0] == {"coffee": 2}
    assert normalized[3] == 0


def test_supported_pos_sources_share_the_live_provenance_mode() -> None:
    for source in ("pos", "tossplace", "codef", "pos_partner", "payhere"):
        assert _source_mode(source) is DataSourceMode.LIVE
