"""P71-F050/F051: 매출 파일 가져오기 어휘가 백엔드 정본과 웹 라벨 사이에서 어긋나지 않는가.

라벨 키가 틀리면 그 값이 올 때만 영문 코드가 화면에 한 줄 샌다. 화면은 정상으로 보이므로 아무도
모른다. 그래서 웹 라벨 표의 키를 소스에서 읽어 백엔드 열거형과 맞댄다. 기대 목록을 손으로 적지
않고 양쪽 소스가 정본이다.

이 파일에 표 이름이 나오는 것은 의도다. `test_web_label_tables_are_registered.py`는 이름이 `test/`
어디에도 없는 라벨 표의 개수를 센다. 이 표들은 여기서 실제로 검사되므로 그 개수에 더하지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

from src.domain.services.sales_source_reconciliation import (
    POS_SOURCE_VALUES,
    SOURCE_SEMANTICS,
    SalesSourceKind,
)
from src.domain.value_objects.sales_import import (
    MAX_FILE_BYTES,
    FileError,
    FormatStatus,
    ImportField,
    RowError,
)
from src.infrastructure.api import finance, sales_imports

_ROOT = Path(__file__).resolve().parents[2]
_TS = (_ROOT / "web/lib/sales-import.ts").read_text(encoding="utf-8")

#: 파일 수준 코드 중 유스케이스가 직접 내는 것(`ImportRejected`). 열거형 `FileError`에는 없다.
_APPLICATION_CODES = {"no_valid_rows", "date_range_reversed", "date_range_too_long"}


def _object_keys(name: str) -> set[str]:
    start = _TS.index(f"export const {name}")
    body = _TS[_TS.index("{", start) :]
    end = re.search(r"^\}(?: as const)?;", body, re.M)
    assert end is not None, f"{name} 표의 끝을 찾지 못했다"
    return set(re.findall(r"^\s*['\"]?([A-Za-z_]+)['\"]?:", body[: end.start()], re.M))


def _array_values(name: str) -> list[str]:
    start = _TS.index(f"export const {name}")
    body = _TS[_TS.index("[", start) : _TS.index("] as const", start)]
    return re.findall(r"'([a-z_]+)'", body)


def test_the_extraction_reads_real_tables() -> None:
    """양성 대조. 추출이 비면 아래 대조가 공허하게 통과한다."""
    assert len(_object_keys("SALES_IMPORT_FIELD_LABELS")) == 5
    assert len(_object_keys("SALES_IMPORT_ROW_ERROR_LABELS")) >= 8


def test_field_names_and_limits_match() -> None:
    assert set(_array_values("SALES_IMPORT_FIELDS")) == {item.value for item in ImportField}
    assert _object_keys("SALES_IMPORT_FIELD_LABELS") == {item.value for item in ImportField}
    assert f"SALES_IMPORT_MAX_FILE_BYTES = {MAX_FILE_BYTES // 1024} * 1024" in _TS
    assert (MAX_FILE_BYTES * 4) // 3 + 8 == sales_imports._MAX_BASE64_CHARS


def test_every_backend_error_code_has_a_korean_label_and_none_is_invented() -> None:
    row = _object_keys("SALES_IMPORT_ROW_ERROR_LABELS")
    assert row == {item.value for item in RowError}
    file_labels = _object_keys("SALES_IMPORT_FILE_ERROR_LABELS")
    # `missing_required_column`은 열 이름이 붙어 `describeFileError`가 따로 풀어 쓴다.
    expected = (
        {item.value for item in FileError} - {FileError.MISSING_REQUIRED_COLUMN.value}
    ) | _APPLICATION_CODES
    assert file_labels == expected
    assert "missing_required_column" in _TS


def test_format_status_and_source_kind_vocabularies_match() -> None:
    assert _object_keys("SALES_IMPORT_FORMAT_STATUS_LABELS") == {
        item.value for item in FormatStatus
    }
    assert _object_keys("SALES_SOURCE_KIND_LABELS") == {item.value for item in SalesSourceKind}
    assert set(SOURCE_SEMANTICS) == set(SalesSourceKind)


def test_response_vocabularies_match_the_api_contract() -> None:
    row_state = set(get_args(sales_imports.PreviewRowDTO.model_fields["state"].annotation))
    assert _object_keys("SALES_IMPORT_ROW_STATE_LABELS") == row_state
    result = set(get_args(sales_imports.BatchRowDTO.model_fields["status"].annotation))
    assert _object_keys("SALES_IMPORT_ROW_RESULT_LABELS") == result
    day = set(get_args(sales_imports.DayReconciliationDTO.model_fields["status"].annotation))
    menu = set(get_args(sales_imports.MenuReconciliationDTO.model_fields["status"].annotation))
    assert _object_keys("SALES_RECONCILIATION_STATUS_LABELS") == day | menu
    amount = set(
        get_args(sales_imports.DayReconciliationDTO.model_fields["amount_status"].annotation)
    )
    assert _object_keys("SALES_AMOUNT_STATUS_LABELS") == amount


def test_pos_source_values_are_the_same_set_the_margin_reader_uses() -> None:
    """같은 사실을 담은 목록이 둘이면 한쪽만 갱신된다. 두 목록이 다르면 여기서 멈춘다."""
    assert POS_SOURCE_VALUES == finance._POS_SOURCE_VALUES


def test_the_margin_reader_selects_counted_rows_through_the_shared_rule() -> None:
    """마진 입력 읽기가 원천 우선순위 규칙을 우회하는 경로가 생기지 않게 한다."""
    source = (_ROOT / "src/infrastructure/api/finance.py").read_text(encoding="utf-8")
    reader = source[
        source.index("def _read_inputs") : source.index("def _read_contribution_inputs")
    ]
    assert "select_counted_rows(" in reader
