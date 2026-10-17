"""P71-F034 이카운트 발주 내보내기 파일 형식과 P71-F050 위의 이카운트 재고 가져오기 매핑.

모든 입력은 합성이다. 이카운트의 실제 엑셀 양식은 고객 계정의 상세 매뉴얼에 있어 레포와 이
시험은 그 열 이름을 알지 못한다. 그래서 확인하는 것은 다음과 같다.

1. 기본 열 이름은 추정값(`assumed`)으로 표시되고, 점주가 바꾸면 `custom`이 된다.
2. 열 이름과 순서는 설정 가능하며, 잘못된 설정(중복, 빈 이름, 모르는 필드)은 거절한다.
3. 단가가 없는 줄은 0원으로 채우지 않고 빈 칸으로 둔다.
4. 점주가 입력한 문자열은 표 계산 프로그램에서 수식으로 실행되지 않는다.
5. 재고 파일은 F050과 같은 한도와 오류 코드를 쓰고, 모르는 단위 환산이나 소수 수량을
   임의로 바꾸지 않는다.
6. 재고 파일에 없는 값(단가, 일 사용량)은 만들어 내지 않고 경고로 드러낸다.
"""

from __future__ import annotations

import csv
import io

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.ecount_files import (
    DEFAULT_INVENTORY_HEADERS,
    DEFAULT_ORDER_HEADERS,
    EXPORT_FORMAT_KEY,
    HeaderBasis,
    build_inventory_preview,
    render_order_csv,
    resolve_order_columns,
)
from src.domain.value_objects.sales_import import MAX_DATA_ROWS, MAX_FILE_BYTES, FileError

STORE = "11111111-1111-4111-8111-111111111111"
LINES = [
    {"sku": "beans", "unit": "kg", "quantity": 8, "unit_cost_krw": 1000, "total_krw": 8000},
    {"sku": "milk", "unit": "L", "quantity": 10, "unit_cost_krw": None, "total_krw": None},
]


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline="")))


def _render(columns=None, **overrides):
    resolved, _ = resolve_order_columns(columns)
    options = {
        "supplier_code": "sup-1",
        "order_date": "2026-10-10",
        "memo": "Store OS 발주안 7f7b5200",
        "columns": resolved,
    } | overrides
    return render_order_csv(LINES, **options)


# -- F034 내보내기 ---------------------------------------------------------------------------


def test_default_headers_are_marked_as_assumed():
    columns, basis = resolve_order_columns(None)
    assert basis is HeaderBasis.ASSUMED
    assert [c.header for c in columns] == list(DEFAULT_ORDER_HEADERS.values())
    assert EXPORT_FORMAT_KEY == "ecount-order-csv-v1"
    empty, basis_empty = resolve_order_columns([])
    assert basis_empty is HeaderBasis.ASSUMED and empty == columns


def test_default_file_has_one_row_per_line_and_leaves_missing_cost_blank():
    rows = _rows(_render())
    assert rows[0] == list(DEFAULT_ORDER_HEADERS.values())
    assert rows[1] == [
        "2026-10-10",
        "sup-1",
        "beans",
        "8",
        "kg",
        "1000",
        "8000",
        "Store OS 발주안 7f7b5200",
    ]
    assert rows[2][2] == "milk" and rows[2][5] == "" and rows[2][6] == ""
    assert len(rows) == 3


def test_owner_can_rename_reorder_and_drop_columns():
    columns, basis = resolve_order_columns(
        [
            {"field": "item_code", "header": "품목코드(자재)"},
            {"field": "quantity", "header": "수량"},
            {"field": "unit_price_krw", "header": "단가"},
        ]
    )
    assert basis is HeaderBasis.CUSTOM
    rows = _rows(
        render_order_csv(
            LINES, supplier_code="s", order_date="2026-10-10", memo="m", columns=columns
        )
    )
    assert rows[0] == ["품목코드(자재)", "수량", "단가"]
    assert rows[1] == ["beans", "8", "1000"]


def test_changing_only_the_order_or_one_header_is_custom_not_assumed():
    defaults = [{"field": f.value, "header": h} for f, h in DEFAULT_ORDER_HEADERS.items()]
    assert resolve_order_columns(defaults)[1] is HeaderBasis.ASSUMED
    swapped = [defaults[1], defaults[0], *defaults[2:]]
    assert resolve_order_columns(swapped)[1] is HeaderBasis.CUSTOM
    renamed = [{**defaults[0], "header": "주문일"}, *defaults[1:]]
    assert resolve_order_columns(renamed)[1] is HeaderBasis.CUSTOM


@pytest.mark.parametrize(
    "bad",
    [
        [{"field": "item_code", "header": ""}],
        [{"field": "item_code", "header": "   "}],
        [{"field": "nope", "header": "x"}],
        [{"field": "item_code", "header": "a"}, {"field": "item_code", "header": "b"}],
        [{"field": "item_code", "header": "a"}, {"field": "quantity", "header": "A"}],
        [{"field": "item_code", "header": "a\nb"}],
        [{"field": "item_code", "header": "x" * 41}],
        [{"field": "item_code"}],
        [{"header": "x"}],
        [{"field": "item_code", "header": "a", "extra": "1"}],
    ],
)
def test_invalid_column_settings_are_rejected(bad):
    with pytest.raises(InvalidValue):
        resolve_order_columns(bad)


def test_export_neutralizes_spreadsheet_formulas_in_every_user_controlled_cell():
    columns, _ = resolve_order_columns(
        [{"field": "item_code", "header": "=품목"}, {"field": "memo", "header": "@적요"}]
    )
    lines = [
        {
            "sku": "=cmd|' /C calc'!A0",
            "unit": "kg",
            "quantity": 1,
            "unit_cost_krw": 1,
            "total_krw": 1,
        }
    ]
    text = render_order_csv(
        lines, supplier_code="+s", order_date="2026-10-10", memo="-memo", columns=columns
    )
    for row in _rows(text):
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@", "\t", "\r")), cell


def test_export_round_trips_commas_quotes_and_newlines():
    lines = [{"sku": 'a,"b"\nc', "unit": "kg", "quantity": 1, "unit_cost_krw": 5, "total_krw": 5}]
    columns, _ = resolve_order_columns([{"field": "item_code", "header": "코드"}])
    rows = _rows(
        render_order_csv(
            lines, supplier_code="s", order_date="2026-10-10", memo="m", columns=columns
        )
    )
    assert rows[1] == ['a,"b"\nc']


def test_export_is_deterministic():
    assert _render() == _render()


# -- F050 위의 재고 가져오기 ------------------------------------------------------------------


def _inventory(text: str | bytes, **kwargs):
    raw = text.encode("utf-8") if isinstance(text, str) else text
    return build_inventory_preview(raw, store_id=STORE, **kwargs)


NL = chr(10)
HEADER = "품목코드,재고수량,단위" + NL
GOOD = "품목코드,재고수량,단위,단가\nbeans,12,kg,1000\nmilk,30,L,2000\n"


def test_default_headers_are_recognized_and_marked_as_assumed():
    preview = _inventory(GOOD)
    assert preview.file_errors == ()
    assert preview.mapping_basis == "assumed_headers"
    assert [(r.item_code, r.quantity, r.unit, r.unit_cost_krw) for r in preview.rows] == [
        ("beans", 12, "kg", 1000),
        ("milk", 30, "L", 2000),
    ]
    assert preview.counts == {"total": 2, "valid": 2, "invalid": 0}
    assert preview.source_watermark.startswith("ecount-file:")
    assert preview.idempotency_key == f"ecount-file:{STORE}:{preview.file_sha256}"


def test_unknown_headers_need_a_mapping_and_the_mapping_makes_it_importable():
    raw = "자재,현재고,단위명\nbeans,12,kg\n"
    blocked = _inventory(raw)
    assert "mapping_required" in blocked.file_errors
    assert blocked.headers == ("자재", "현재고", "단위명")
    mapped = _inventory(
        raw, column_mapping={"item_code": "자재", "quantity": "현재고", "unit": "단위명"}
    )
    assert mapped.file_errors == () and mapped.mapping_basis == "custom"
    assert mapped.rows[0].item_code == "beans"


def test_missing_cost_and_usage_are_warned_not_invented():
    raw = "품목코드,재고수량,단위\nbeans,12,kg\n"
    preview = _inventory(raw)
    row = preview.rows[0]
    assert row.unit_cost_krw is None and row.daily_usage_units is None
    assert "unit_cost_missing" in preview.warnings and "daily_usage_missing" in preview.warnings
    lines = preview.snapshot_lines()
    assert lines[0]["unitCostKrw"] == 0 and lines[0]["dailyUsageUnits"] == 0
    assert lines[0]["confidence"] <= 0.5


def test_decimal_negative_and_blank_quantities_are_row_errors_not_rounded():
    raw = "품목코드,재고수량,단위\na,1.5,kg\nb,-3,kg\nc,,kg\nd,abc,kg\ne,1 200,kg\nf,1,200,kg\n"
    preview = _inventory(raw)
    codes = [r.error_codes for r in preview.rows]
    assert codes[0] == ("quantity_not_integer",)
    assert codes[1] == ("quantity_negative",)
    assert codes[2] == ("quantity_invalid",)
    assert codes[3] == ("quantity_invalid",)
    assert preview.counts["valid"] == 0


def test_thousands_separator_quantity_is_accepted():
    preview = _inventory('품목코드,재고수량,단위\na,"1,200",kg\n')
    assert preview.rows[0].quantity == 1200 and preview.rows[0].error_codes == ()


def test_duplicate_item_codes_and_bad_units_are_row_errors():
    raw = "품목코드,재고수량,단위\na,1,kg\na,2,kg\nb,1,\nc,1," + "x" * 31 + "\n"
    preview = _inventory(raw)
    assert preview.rows[0].error_codes == ()
    assert preview.rows[1].error_codes == ("item_code_duplicate_in_file",)
    assert preview.rows[2].error_codes == ("unit_missing",)
    assert preview.rows[3].error_codes == ("unit_invalid",)


def test_file_limits_and_encoding_follow_the_f050_contract():
    assert _inventory(b"").file_errors == (FileError.EMPTY_FILE.value,)
    assert _inventory(b"x" * (MAX_FILE_BYTES + 1)).file_errors == (FileError.FILE_TOO_LARGE.value,)
    many = "품목코드,재고수량,단위\n" + "".join(f"s{i},1,kg\n" for i in range(MAX_DATA_ROWS + 1))
    assert _inventory(many).file_errors == (FileError.ROW_COUNT_OUT_OF_RANGE.value,)
    cp949 = "품목코드,재고수량,단위\n커피,1,kg\n".encode("cp949")
    preview = _inventory(cp949)
    assert preview.encoding == "cp949" and preview.rows[0].item_code == "커피"
    assert _inventory(b"\xff\xfe\x00\x00bad").file_errors


def test_digest_changes_with_file_mapping_and_rows():
    base = _inventory(GOOD)
    assert base.approval_digest == _inventory(GOOD).approval_digest
    assert base.approval_digest != _inventory(GOOD + "x,1,kg,5\n").approval_digest
    remapped = _inventory(
        GOOD, column_mapping={"item_code": "품목코드", "quantity": "재고수량", "unit": "단위"}
    )
    assert remapped.approval_digest != base.approval_digest


def test_mapping_request_is_validated():
    with pytest.raises(InvalidValue):
        _inventory(GOOD, column_mapping={"nope": "품목코드"})
    with pytest.raises(InvalidValue):
        _inventory(GOOD, column_mapping={"item_code": "없는열"})
    with pytest.raises(InvalidValue):
        _inventory(GOOD, column_mapping={"item_code": "품목코드", "quantity": "품목코드"})
    with pytest.raises(InvalidValue):
        build_inventory_preview(GOOD.encode(), store_id="not-a-uuid")


def test_default_inventory_headers_are_documented_as_assumptions():
    assert set(DEFAULT_INVENTORY_HEADERS) >= {"item_code", "quantity", "unit"}


def test_item_codes_are_kept_as_data_and_only_the_export_neutralizes_formulas():
    preview = _inventory(HEADER + "=cmd,1,kg" + NL)
    assert preview.rows[0].item_code == "=cmd" and preview.rows[0].error_codes == ()
    controlled = _inventory(HEADER + chr(34) + "a" + chr(7) + "b" + chr(34) + ",1,kg" + NL)
    assert controlled.rows[0].error_codes == ("item_code_invalid",)
