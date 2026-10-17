"""P71-F050 파일 가져오기 계약: 형식 판별, 열 매핑, 검증, 미리보기, 행 식별 키.

모든 입력은 **합성(synthetic)** 이다. 스마트스토어 정산 내보내기와 토스플레이스 내보내기 파일의
실제 열 이름은 레포에 근거가 없으므로(2026-10-10 조사) 이 시험은 공급자 파일 모양을 흉내 내지
않는다. 근거가 있는 형식은 두 가지뿐이다.

- `storeos-sales-csv-v1`: 운영 스크립트 `scripts/ops/import_manual_sales_csv.py`의 열 4개에
  선택 열 `amount_krw` 하나를 더한 Store OS 자체 형식.
- `tossplace-local-contract-draft-v1`: `map_tossplace_sales`가 받는 키 이름(menuId, quantity,
  amount, businessDate, saleId)만 열 이름으로 쓰는 초안. 실제 내보내기 파일로 검증되지 않았다.
"""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.sales_import import (
    IMPORT_FORMATS,
    MAX_DATA_ROWS,
    MAX_FILE_BYTES,
    FormatStatus,
    SalesBasis,
    build_preview,
)

STORE = "11111111-1111-4111-8111-111111111111"
OTHER_STORE = "22222222-2222-4222-8222-222222222222"
TODAY = date(2026, 10, 10)
STOREOS_HEADER = "business_date,menu_id,units_sold,source_row_id\n"


def _preview(text: str | bytes, **kwargs):
    raw = text.encode("utf-8") if isinstance(text, str) else text
    options = {"store_id": STORE, "source_label": "합성-수기", "today": TODAY} | kwargs
    return build_preview(raw, **options)


def test_format_registry_is_honest_about_what_has_evidence():
    by_key = {item.key: item for item in IMPORT_FORMATS}
    assert by_key["storeos-sales-csv-v1"].status is FormatStatus.VERIFIED
    assert by_key["tossplace-local-contract-draft-v1"].status is FormatStatus.DRAFT
    # 근거 없는 공급자 파일은 열 이름을 갖지 않고 '대표 파일 필요'로만 등재한다.
    smartstore = by_key["smartstore-payout-export"]
    assert smartstore.status is FormatStatus.NEEDS_SAMPLE
    assert smartstore.basis is SalesBasis.PAYOUT
    assert smartstore.aliases == {}
    assert by_key["custom-mapping-v1"].status is FormatStatus.CUSTOM


def test_storeos_format_is_detected_and_rows_are_normalized():
    preview = _preview(STOREOS_HEADER + "2026-09-01,americano,3,r1\n2026-09-01,latte,2,r2\n")
    assert preview.file_errors == ()
    assert preview.format_key == "storeos-sales-csv-v1"
    assert preview.format_status is FormatStatus.VERIFIED
    assert preview.basis is SalesBasis.SALE
    assert preview.counts == {"total": 2, "valid": 2, "invalid": 0}
    first = preview.rows[0]
    assert (first.row_no, first.business_date, first.menu_id, first.units_sold) == (
        2,
        "2026-09-01",
        "americano",
        3,
    )
    assert first.amount_krw is None and first.error_codes == ()
    assert preview.identity_basis == "source_row_id"


def test_optional_amount_column_is_parsed_as_integer_krw():
    preview = _preview(
        "business_date,menu_id,units_sold,source_row_id,amount_krw\n"
        '2026-09-01,americano,3,r1,13500\n2026-09-01,latte,2,r2,\n2026-09-01,tea,1,r3,"4,500"\n'
    )
    assert [row.amount_krw for row in preview.rows] == [13500, None, 4500]
    assert preview.counts["invalid"] == 0


def test_tossplace_draft_columns_are_detected_but_flagged_unverified():
    preview = _preview(
        "businessDate,menuId,quantity,amount,saleId\n2026-09-01,americano,3,13500,s-1\n"
    )
    assert preview.format_key == "tossplace-local-contract-draft-v1"
    assert preview.format_status is FormatStatus.DRAFT
    assert preview.mapping == {
        "business_date": "businessDate",
        "menu_id": "menuId",
        "units_sold": "quantity",
        "amount_krw": "amount",
        "source_row_id": "saleId",
    }
    assert preview.rows[0].amount_krw == 13500


def test_unknown_headers_require_a_user_mapping_and_offer_suggestions():
    preview = _preview("날짜,상품,수량\n2026-09-01,americano,3\n")
    assert preview.format_key == "custom-mapping-v1"
    assert "mapping_required" in preview.file_errors
    assert preview.headers == ("날짜", "상품", "수량")
    # 추측하지 않는다: 근거 있는 별칭이 없으면 제안도 비어 있다.
    assert preview.suggested_mapping == {}
    assert preview.rows == ()


def test_user_mapping_makes_an_unknown_file_importable_without_a_row_id_column():
    text = "날짜,상품,수량,금액\n2026-09-01,americano,3,13500\n2026-09-01,americano,3,13500\n"
    mapping = {
        "business_date": "날짜",
        "menu_id": "상품",
        "units_sold": "수량",
        "amount_krw": "금액",
    }
    preview = _preview(text, column_mapping=mapping)
    assert preview.file_errors == ()
    assert preview.format_key == "custom-mapping-v1"
    assert preview.format_status is FormatStatus.CUSTOM
    # 행 식별 열이 없으면 내용과 같은 내용의 출현 순번으로 키를 만들고, 그 사실을 표시한다.
    assert preview.identity_basis == "content"
    assert len({row.idempotency_key for row in preview.rows}) == 2
    assert preview.counts["invalid"] == 0
    again = _preview(text, column_mapping=mapping)
    assert [r.idempotency_key for r in again.rows] == [r.idempotency_key for r in preview.rows]


def test_mapping_must_name_existing_columns_and_known_fields():
    with pytest.raises(InvalidValue):
        _preview(STOREOS_HEADER + "2026-09-01,a,1,r\n", column_mapping={"menu_id": "없는열"})
    with pytest.raises(InvalidValue):
        _preview(STOREOS_HEADER + "2026-09-01,a,1,r\n", column_mapping={"price": "menu_id"})
    with pytest.raises(InvalidValue):
        _preview(
            STOREOS_HEADER + "2026-09-01,a,1,r\n",
            column_mapping={"menu_id": "menu_id", "units_sold": "menu_id"},
        )


def test_missing_required_column_is_a_file_level_error_not_a_guess():
    preview = _preview("business_date,menu_id,source_row_id\n2026-09-01,a,r1\n")
    assert preview.file_errors == ("missing_required_column:units_sold", "mapping_required")
    assert preview.rows == ()


@pytest.mark.parametrize(
    "line,code",
    [
        ("2026/09/01,a,1,r", "date_format"),
        ("2026-13-01,a,1,r", "date_format"),
        ("2026-09-01 12:30,a,1,r", "date_format"),
        ("2026-10-11,a,1,r", "date_in_future"),
        ("2026-09-01,,1,r", "menu_id_invalid"),
        ("2026-09-01,a,0,r", "units_invalid"),
        ("2026-09-01,a,-2,r", "units_invalid"),
        ("2026-09-01,a,1.5,r", "units_invalid"),
        ("2026-09-01,a,99999999999,r", "units_invalid"),
        ("2026-09-01,a,1,", "row_id_invalid"),
    ],
)
def test_each_row_error_has_a_machine_code_and_other_rows_stay_valid(line, code):
    preview = _preview(STOREOS_HEADER + line + "\n2026-09-01,ok,1,good\n")
    assert preview.rows[0].error_codes == (code,)
    assert preview.rows[1].error_codes == ()
    assert preview.counts == {"total": 2, "valid": 1, "invalid": 1}


@pytest.mark.parametrize("amount", ["-100", "12.5", "abc", "1e3"])
def test_invalid_amounts_are_row_errors_and_negative_amounts_are_not_silently_refunds(amount):
    preview = _preview(
        f"business_date,menu_id,units_sold,source_row_id,amount_krw\n2026-09-01,a,1,r1,{amount}\n"
    )
    assert preview.rows[0].error_codes == ("amount_invalid",)


def test_repeated_source_row_id_marks_every_occurrence():
    preview = _preview(
        STOREOS_HEADER + "2026-09-01,a,1,dup\n2026-09-01,b,2,dup\n2026-09-01,c,1,ok\n"
    )
    assert preview.rows[0].error_codes == ("row_id_duplicate_in_file",)
    assert preview.rows[1].error_codes == ("row_id_duplicate_in_file",)
    assert preview.rows[2].error_codes == ()


def test_row_count_and_size_limits():
    body = "".join(f"2026-09-01,m{i},1,r{i}\n" for i in range(MAX_DATA_ROWS + 1))
    assert _preview(STOREOS_HEADER + body).file_errors == ("row_count_out_of_range",)
    assert _preview(STOREOS_HEADER).file_errors == ("row_count_out_of_range",)
    assert _preview(b"x" * (MAX_FILE_BYTES + 1)).file_errors == ("file_too_large",)
    assert _preview(b"").file_errors == ("empty_file",)


def test_encoding_utf8_with_bom_and_cp949_are_accepted_and_garbage_is_not():
    text = STOREOS_HEADER + "2026-09-01,아메리카노,2,r1\n"
    assert _preview(b"\xef\xbb\xbf" + text.encode("utf-8")).rows[0].menu_id == "아메리카노"
    cp949 = _preview(text.encode("cp949"))
    assert cp949.rows[0].menu_id == "아메리카노" and cp949.encoding == "cp949"
    assert _preview(b"\xff\xfe\x00\x81\x81\x81 broken").file_errors == ("encoding_unsupported",)


def test_invalid_csv_quoting_is_a_file_error():
    assert _preview(STOREOS_HEADER + '2026-09-01,"a,1,r\n').file_errors == ("csv_invalid",)


def test_row_with_wrong_column_count_is_a_row_error():
    preview = _preview(STOREOS_HEADER + "2026-09-01,a,1\n2026-09-01,b,1,r2\n")
    assert preview.rows[0].error_codes == ("column_count_mismatch",)
    assert preview.rows[1].error_codes == ()


def test_unsupported_or_payout_formats_are_refused_not_imported_as_sales():
    preview = _preview(STOREOS_HEADER + "2026-09-01,a,1,r\n", format_key="smartstore-payout-export")
    assert preview.file_errors == ("format_not_supported",)
    assert preview.rows == ()
    with pytest.raises(InvalidValue):
        _preview(STOREOS_HEADER + "2026-09-01,a,1,r\n", format_key="unknown-format")


def test_idempotency_key_is_stable_per_store_and_label_not_per_file_or_mapping():
    text = STOREOS_HEADER + "2026-09-01,a,1,r1\n"
    base = _preview(text).rows[0].idempotency_key
    assert base.startswith("file-import:")
    assert (
        _preview(text.replace("2026-09-01,a,1", "2026-09-02,b,5")).rows[0].idempotency_key == base
    )
    assert _preview(text, store_id=OTHER_STORE).rows[0].idempotency_key != base
    assert _preview(text, source_label="합성-다른원천").rows[0].idempotency_key != base
    # 라벨은 앞뒤 공백과 대소문자 차이를 같은 원천으로 본다.
    assert _preview(text, source_label=" 합성-수기 ").rows[0].idempotency_key == base


def test_digest_binds_file_store_label_and_mapping_and_ignores_database_state():
    text = STOREOS_HEADER + "2026-09-01,a,1,r1\n"
    base = _preview(text)
    assert _preview(text).approval_digest == base.approval_digest
    assert _preview(text + "2026-09-01,b,1,r2\n").approval_digest != base.approval_digest
    assert _preview(text, store_id=OTHER_STORE).approval_digest != base.approval_digest
    assert _preview(text, source_label="합성-다른").approval_digest != base.approval_digest


@pytest.mark.parametrize("label", ["", " ", "x" * 65, "line\nbreak"])
def test_source_label_must_be_a_short_single_line(label):
    with pytest.raises(InvalidValue):
        _preview(STOREOS_HEADER + "2026-09-01,a,1,r1\n", source_label=label)


def test_store_id_must_be_a_uuid():
    with pytest.raises(InvalidValue):
        _preview(STOREOS_HEADER + "2026-09-01,a,1,r1\n", store_id="not-a-uuid")
