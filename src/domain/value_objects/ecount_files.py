"""P71-F034 이카운트 발주 내보내기 파일 형식과 P71-F050 위의 이카운트 재고 가져오기 매핑.

이카운트의 엑셀 입력·조회 양식은 고객 계정의 상세 매뉴얼에 있어 이 레포는 실제 열 이름을
알지 못한다. 그래서 두 방향 모두 열 이름을 설정 가능한 매핑으로 두고, 기본 열 이름은 추정값
(`assumed`)이라고 표시한다. 양방향 연동은 가정하지 않는다. 이 모듈은 파일 모양만 다룬다.

- 내보내기: 발주안의 품목 줄을 점주가 정한 열 이름과 순서의 CSV로 만든다. 단가가 없는 줄은
  0원으로 채우지 않고 빈 칸으로 둔다.
- 가져오기: 점주가 올린 재고 파일을 F050과 같은 한도(1MiB, 1000행), 같은 인코딩 규칙(UTF-8,
  실패하면 cp949), 같은 파일 수준 오류 코드로 읽어 재고 스냅샷 줄 후보를 만든다. 소수 수량이나
  음수 재고를 반올림하거나 바꾸지 않고 행 오류로 돌려준다. 파일에 없는 단가와 일 사용량은
  만들어 내지 않고 경고로 드러낸다.

I/O, 데이터베이스, 시계를 쓰지 않는다.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.services.csv_safety import safe_cell
from src.domain.value_objects.sales_import import MAX_DATA_ROWS, MAX_FILE_BYTES, FileError

EXPORT_FORMAT_KEY = "ecount-order-csv-v1"
INVENTORY_FORMAT_KEY = "ecount-inventory-csv-v1"
KEY_VERSION = "ecount-inventory-preview-v1"
MAX_HEADER_LENGTH = 40
#: 파일에 일 사용량이 없을 때 스냅샷에 넣는 신뢰도. 출처가 불확실한 값임을 숫자로 낮춰 둔다.
SNAPSHOT_CONFIDENCE = 0.5

_MAX_CODE = 200
_MAX_UNIT = 30
_MAX_QUANTITY = 2_147_483_647
_MAX_AMOUNT_KRW = 10**12
_QUANTITY = re.compile(r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)")
_QUANTITY_DECIMAL = re.compile(r"-?[0-9]+\.[0-9]+")
_AMOUNT = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)")
_USAGE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


# -- 내보내기 ---------------------------------------------------------------------------------


class EcountOrderField(StrEnum):
    ORDER_DATE = "order_date"
    SUPPLIER_CODE = "supplier_code"
    ITEM_CODE = "item_code"
    QUANTITY = "quantity"
    UNIT = "unit"
    UNIT_PRICE_KRW = "unit_price_krw"
    AMOUNT_KRW = "amount_krw"
    MEMO = "memo"


#: 추정값이다. 이카운트 양식에 맞게 점주가 바꿔 쓴다.
DEFAULT_ORDER_HEADERS: dict[EcountOrderField, str] = {
    EcountOrderField.ORDER_DATE: "일자",
    EcountOrderField.SUPPLIER_CODE: "거래처코드",
    EcountOrderField.ITEM_CODE: "품목코드",
    EcountOrderField.QUANTITY: "수량",
    EcountOrderField.UNIT: "단위",
    EcountOrderField.UNIT_PRICE_KRW: "단가",
    EcountOrderField.AMOUNT_KRW: "금액",
    EcountOrderField.MEMO: "적요",
}


class HeaderBasis(StrEnum):
    ASSUMED = "assumed"
    CUSTOM = "custom"


@dataclass(frozen=True)
class EcountColumn:
    field: EcountOrderField
    header: str


_DEFAULT_COLUMNS = tuple(EcountColumn(f, h) for f, h in DEFAULT_ORDER_HEADERS.items())


def _printable_header(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidValue("column header must be text")
    text = unicodedata.normalize("NFC", value).strip()
    if not 1 <= len(text) <= MAX_HEADER_LENGTH or not text.isprintable():
        raise InvalidValue("column header must be a short single line")
    return text


def resolve_order_columns(
    requested: Sequence[Mapping[str, Any]] | None,
) -> tuple[tuple[EcountColumn, ...], HeaderBasis]:
    """요청한 열 설정을 검증한다. 비어 있으면 추정 기본값을 쓴다."""

    if not requested:
        return _DEFAULT_COLUMNS, HeaderBasis.ASSUMED
    allowed = {item.value for item in EcountOrderField}
    columns: list[EcountColumn] = []
    for item in requested:
        if set(item) != {"field", "header"}:
            raise InvalidValue("each column needs exactly a field and a header")
        name = item["field"]
        if not isinstance(name, str) or name not in allowed:
            raise InvalidValue("column names an unknown field")
        columns.append(EcountColumn(EcountOrderField(name), _printable_header(item["header"])))
    if len({column.field for column in columns}) != len(columns):
        raise InvalidValue("a field can be used by one column only")
    if len({column.header.casefold() for column in columns}) != len(columns):
        raise InvalidValue("column headers must be unique")
    result = tuple(columns)
    return result, (HeaderBasis.ASSUMED if result == _DEFAULT_COLUMNS else HeaderBasis.CUSTOM)


def _line_amount(line: Mapping[str, Any]) -> int | None:
    total = line.get("total_krw")
    if total is not None:
        return int(total)
    cost = line.get("unit_cost_krw")
    return None if cost is None else int(cost) * int(line["quantity"])


def render_order_csv(
    lines: Sequence[Mapping[str, Any]],
    *,
    supplier_code: str,
    order_date: str,
    memo: str,
    columns: Sequence[EcountColumn],
) -> str:
    """발주안 줄을 CSV 본문으로 만든다. 파일로 내려줄 때 호출자가 BOM을 붙인다."""

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow([safe_cell(column.header) for column in columns])
    for line in lines:
        cost = line.get("unit_cost_krw")
        amount = _line_amount(line)
        values = {
            EcountOrderField.ORDER_DATE: order_date,
            EcountOrderField.SUPPLIER_CODE: supplier_code,
            EcountOrderField.ITEM_CODE: str(line["sku"]),
            EcountOrderField.QUANTITY: str(int(line["quantity"])),
            EcountOrderField.UNIT: str(line["unit"]),
            EcountOrderField.UNIT_PRICE_KRW: "" if cost is None else str(int(cost)),
            EcountOrderField.AMOUNT_KRW: "" if amount is None else str(amount),
            EcountOrderField.MEMO: memo,
        }
        writer.writerow([safe_cell(values[column.field]) for column in columns])
    return output.getvalue()


# -- 재고 가져오기 ----------------------------------------------------------------------------


class EcountInventoryField(StrEnum):
    ITEM_CODE = "item_code"
    QUANTITY = "quantity"
    UNIT = "unit"
    UNIT_COST_KRW = "unit_cost_krw"
    DAILY_USAGE_UNITS = "daily_usage_units"


REQUIRED_INVENTORY_FIELDS = (
    EcountInventoryField.ITEM_CODE,
    EcountInventoryField.QUANTITY,
    EcountInventoryField.UNIT,
)

#: 추정값이다. 파일에 이 이름이 있으면 자동으로 읽고, 아니면 점주가 열을 직접 지정한다.
DEFAULT_INVENTORY_HEADERS: dict[EcountInventoryField, str] = {
    EcountInventoryField.ITEM_CODE: "품목코드",
    EcountInventoryField.QUANTITY: "재고수량",
    EcountInventoryField.UNIT: "단위",
    EcountInventoryField.UNIT_COST_KRW: "단가",
}


@dataclass(frozen=True)
class InventoryFileRow:
    row_no: int
    item_code: str | None
    quantity: int | None
    unit: str | None
    unit_cost_krw: int | None
    daily_usage_units: float | None
    error_codes: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        return not self.error_codes


@dataclass(frozen=True)
class InventoryFilePreview:
    format_key: str
    store_id: str
    mapping: dict[str, str]
    #: `assumed_headers`(기본 열 이름 자동 인식), `custom`(점주가 지정), `unresolved`(열을 못 찾음)
    mapping_basis: str
    headers: tuple[str, ...]
    encoding: str | None
    file_sha256: str
    byte_size: int
    rows: tuple[InventoryFileRow, ...]
    file_errors: tuple[str, ...]
    warnings: tuple[str, ...]
    source_watermark: str
    idempotency_key: str
    approval_digest: str = field(default="")

    @property
    def counts(self) -> dict[str, int]:
        valid = sum(row.is_valid for row in self.rows)
        return {"total": len(self.rows), "valid": valid, "invalid": len(self.rows) - valid}

    def snapshot_lines(self) -> list[dict[str, Any]]:
        """기존 `POST /v1/inventory/snapshots` 본문의 `lines`에 넣을 수 있는 유효 행.

        파일에 없는 단가와 일 사용량은 0으로 두고 신뢰도를 낮춘다. 값을 지어내지 않았다는 사실은
        `warnings`가 말한다.
        """

        return [
            {
                "sku": row.item_code,
                "quantity": row.quantity,
                "unit": row.unit,
                "dailyUsageUnits": row.daily_usage_units or 0,
                "unitCostKrw": row.unit_cost_krw or 0,
                "confidence": SNAPSHOT_CONFIDENCE,
            }
            for row in self.rows
            if row.is_valid
        ]


def build_inventory_preview(
    raw: bytes,
    *,
    store_id: str,
    column_mapping: Mapping[str, str] | None = None,
) -> InventoryFilePreview:
    """재고 파일 바이트를 읽어 미리보기를 만든다. 요청 자체가 잘못되면 `InvalidValue`를 낸다.

    파일 내용이 잘못된 경우는 예외가 아니라 `file_errors`와 행별 `error_codes`로 돌려준다.
    """

    store = _store_id(store_id)
    explicit = _clean_mapping_request(column_mapping)
    file_sha = hashlib.sha256(raw).hexdigest()
    identity = {
        "source_watermark": f"ecount-file:{file_sha[:32]}",
        "idempotency_key": f"ecount-file:{store}:{file_sha}",
    }

    def finish(**values: Any) -> InventoryFilePreview:
        base: dict[str, Any] = (
            {
                "format_key": INVENTORY_FORMAT_KEY,
                "store_id": store,
                "mapping": {},
                "mapping_basis": "unresolved",
                "headers": (),
                "encoding": None,
                "file_sha256": file_sha,
                "byte_size": len(raw),
                "rows": (),
                "file_errors": (),
                "warnings": (),
            }
            | identity
            | values
        )
        preview = InventoryFilePreview(**base)
        return _with_digest(preview)

    if len(raw) > MAX_FILE_BYTES:
        return finish(file_errors=(FileError.FILE_TOO_LARGE.value,))
    if not raw.strip():
        return finish(file_errors=(FileError.EMPTY_FILE.value,))
    decoded = _decode(raw)
    if decoded is None:
        return finish(file_errors=(FileError.ENCODING_UNSUPPORTED.value,))
    text, encoding = decoded
    try:
        records = [
            cells
            for cells in csv.reader(io.StringIO(text, newline=""), strict=True)
            if any(cell.strip() for cell in cells)
        ]
    except csv.Error:
        return finish(encoding=encoding, file_errors=(FileError.CSV_INVALID.value,))
    if not records:
        return finish(encoding=encoding, file_errors=(FileError.EMPTY_FILE.value,))
    headers = tuple(cell.strip() for cell in records[0])
    named = [name for name in headers if name]
    if len({name.casefold() for name in named}) != len(named):
        return finish(
            encoding=encoding, headers=headers, file_errors=(FileError.HEADER_INVALID.value,)
        )

    lookup = {name.casefold(): name for name in headers if name}
    if explicit:
        mapping = {}
        for field_name, header in explicit.items():
            found = lookup.get(header.casefold())
            if found is None:
                raise InvalidValue("column mapping names a column that is not in the file")
            mapping[field_name] = found
        basis = "custom"
    else:
        mapping = {
            field_name.value: lookup[default.casefold()]
            for field_name, default in DEFAULT_INVENTORY_HEADERS.items()
            if default.casefold() in lookup
        }
        basis = "assumed_headers"
    missing = [
        f"{FileError.MISSING_REQUIRED_COLUMN.value}:{item.value}"
        for item in REQUIRED_INVENTORY_FIELDS
        if item.value not in mapping
    ]
    common: dict[str, Any] = {"encoding": encoding, "headers": headers, "mapping": mapping}
    if missing:
        return finish(
            **common,
            mapping_basis="unresolved",
            file_errors=(*missing, FileError.MAPPING_REQUIRED.value),
        )
    data = records[1:]
    if not 1 <= len(data) <= MAX_DATA_ROWS:
        return finish(
            **common, mapping_basis=basis, file_errors=(FileError.ROW_COUNT_OUT_OF_RANGE.value,)
        )
    rows = _build_rows(data, headers=headers, mapping=mapping)
    warnings: list[str] = []
    valid = [row for row in rows if row.is_valid]
    if any(row.unit_cost_krw is None for row in valid):
        warnings.append("unit_cost_missing")
    if any(row.daily_usage_units is None for row in valid):
        warnings.append("daily_usage_missing")
    return finish(**common, mapping_basis=basis, rows=rows, warnings=tuple(warnings))


def _store_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise InvalidValue("store id must be a UUID") from None


def _clean_mapping_request(mapping: Mapping[str, str] | None) -> dict[str, str]:
    if not mapping:
        return {}
    allowed = {item.value for item in EcountInventoryField}
    cleaned: dict[str, str] = {}
    for key, header in mapping.items():
        if key not in allowed or not isinstance(header, str) or not header.strip():
            raise InvalidValue("column mapping names an unknown field")
        cleaned[key] = header.strip()
    if len({header.casefold() for header in cleaned.values()}) != len(cleaned):
        raise InvalidValue("one column cannot feed two fields")
    return cleaned


def _decode(raw: bytes) -> tuple[str, str] | None:
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp949"), "cp949"
    except UnicodeDecodeError:
        return None


def _has_control(text: str) -> bool:
    return any(unicodedata.category(ch).startswith("C") for ch in text)


def _build_rows(
    data: list[list[str]], *, headers: tuple[str, ...], mapping: Mapping[str, str]
) -> tuple[InventoryFileRow, ...]:
    index = {name: position for position, name in enumerate(headers) if name}
    seen: set[str] = set()
    rows: list[InventoryFileRow] = []
    for offset, cells in enumerate(data):
        row_no = offset + 2
        if len(cells) != len(headers):
            rows.append(
                InventoryFileRow(row_no, None, None, None, None, None, ("column_count_mismatch",))
            )
            continue

        def cell(name: str, cells: list[str] = cells) -> str | None:
            column = mapping.get(name)
            return None if column is None else cells[index[column]].strip()

        errors: list[str] = []
        code = cell(EcountInventoryField.ITEM_CODE.value) or ""
        code = unicodedata.normalize("NFC", code)
        if not 1 <= len(code) <= _MAX_CODE or _has_control(code):
            errors.append("item_code_invalid")
            code_value = None
        else:
            code_value = code
            if code in seen:
                errors.append("item_code_duplicate_in_file")
            seen.add(code)

        quantity, quantity_error = _quantity(cell(EcountInventoryField.QUANTITY.value) or "")
        if quantity_error:
            errors.append(quantity_error)

        unit = cell(EcountInventoryField.UNIT.value) or ""
        unit_value: str | None = None
        if not unit:
            errors.append("unit_missing")
        elif len(unit) > _MAX_UNIT or _has_control(unit):
            errors.append("unit_invalid")
        else:
            unit_value = unicodedata.normalize("NFC", unit)

        cost: int | None = None
        cost_text = cell(EcountInventoryField.UNIT_COST_KRW.value)
        if cost_text:
            if _AMOUNT.fullmatch(cost_text) and int(cost_text.replace(",", "")) <= _MAX_AMOUNT_KRW:
                cost = int(cost_text.replace(",", ""))
            else:
                errors.append("unit_cost_invalid")

        usage: float | None = None
        usage_text = cell(EcountInventoryField.DAILY_USAGE_UNITS.value)
        if usage_text:
            if _USAGE.fullmatch(usage_text) and float(usage_text) <= _MAX_QUANTITY:
                usage = float(usage_text)
            else:
                errors.append("daily_usage_invalid")

        rows.append(
            InventoryFileRow(
                row_no=row_no,
                item_code=code_value,
                quantity=quantity,
                unit=unit_value,
                unit_cost_krw=cost,
                daily_usage_units=usage,
                error_codes=tuple(errors),
            )
        )
    return tuple(rows)


def _quantity(text: str) -> tuple[int | None, str | None]:
    if _QUANTITY.fullmatch(text):
        value = int(text.replace(",", ""))
        if value < 0:
            return None, "quantity_negative"
        if value > _MAX_QUANTITY:
            return None, "quantity_invalid"
        return value, None
    if _QUANTITY_DECIMAL.fullmatch(text):
        whole, fraction = text.split(".")
        if set(fraction) == {"0"}:
            return _quantity(whole)
        return None, "quantity_not_integer"
    return None, "quantity_invalid"


def _with_digest(preview: InventoryFilePreview) -> InventoryFilePreview:
    payload = [
        KEY_VERSION,
        preview.store_id,
        preview.file_sha256,
        sorted(preview.mapping.items()),
        preview.mapping_basis,
        [
            [
                row.row_no,
                row.item_code,
                row.quantity,
                row.unit,
                row.unit_cost_krw,
                row.daily_usage_units,
                list(row.error_codes),
            ]
            for row in preview.rows
        ],
        list(preview.file_errors),
    ]
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()
    return InventoryFilePreview(**{**preview.__dict__, "approval_digest": digest})
