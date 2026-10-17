"""P71-F050 파일 가져오기 계약: 형식 판별, 열 매핑, 검증, 미리보기, 행 식별 키.

점주가 올린 매출 내보내기 파일(CSV)을 `sales` 행 후보로 바꾸기 전에, 파일 안의 사실만으로
결정할 수 있는 것을 순수 함수로 판정한다. 이 모듈은 I/O, 데이터베이스, 시계를 쓰지 않는다.
오늘 날짜는 호출자가 `today`로 넘긴다.

근거가 있는 형식만 등재한다.

- `storeos-sales-csv-v1`: `scripts/ops/import_manual_sales_csv.py`의 열 4개에 선택 열
  `amount_krw`를 더한 Store OS 자체 형식.
- `tossplace-local-contract-draft-v1`: `map_tossplace_sales`가 받는 키 이름을 열 이름으로 쓴
  초안. 실제 내보내기 파일로 검증되지 않았으므로 상태를 `draft`로 표시한다.
- `smartstore-payout-export`: 정산 기준 파일이며 열 이름의 근거가 레포에 없다. 대표 파일을
  받기 전까지 `needs_sample`로만 등재하고 가져오지 않는다(PLAN_69 P69-I01).
- `custom-mapping-v1`: 점주가 열을 직접 지정한 파일.

정산 기준(payout) 파일은 판매 원장(`sales`)에 넣지 않는다. 판매 금액과 정산 지급 금액은 의미가
다르므로 PLAN_69 §0.1의 원장 분리 원칙을 따른다.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue

MAX_FILE_BYTES = 1024 * 1024
MAX_DATA_ROWS = 1000
MAX_LABEL_LENGTH = 64
MAPPING_VERSION = "sales-import-mapping-v1"
KEY_VERSION = "sales-import-key-v1"
KEY_PREFIX = "file-import:"
CUSTOM_FORMAT_KEY = "custom-mapping-v1"

_MAX_UNITS = 2_147_483_647
_MAX_AMOUNT_KRW = 10**12
_MAX_TEXT = 200
_UNITS = re.compile(r"[1-9][0-9]{0,9}")
_AMOUNT = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ImportField(StrEnum):
    BUSINESS_DATE = "business_date"
    MENU_ID = "menu_id"
    UNITS_SOLD = "units_sold"
    AMOUNT_KRW = "amount_krw"
    SOURCE_ROW_ID = "source_row_id"


REQUIRED_FIELDS = (ImportField.BUSINESS_DATE, ImportField.MENU_ID, ImportField.UNITS_SOLD)


class FormatStatus(StrEnum):
    VERIFIED = "verified"
    DRAFT = "draft"
    CUSTOM = "custom"
    NEEDS_SAMPLE = "needs_sample"


class SalesBasis(StrEnum):
    """파일 행이 말하는 금액의 의미. 판매 기준만 판매 원장에 들어간다."""

    SALE = "sale"
    PAYOUT = "payout"


class FileError(StrEnum):
    FILE_TOO_LARGE = "file_too_large"
    EMPTY_FILE = "empty_file"
    ENCODING_UNSUPPORTED = "encoding_unsupported"
    CSV_INVALID = "csv_invalid"
    HEADER_INVALID = "header_invalid"
    MAPPING_REQUIRED = "mapping_required"
    ROW_COUNT_OUT_OF_RANGE = "row_count_out_of_range"
    FORMAT_NOT_SUPPORTED = "format_not_supported"
    MISSING_REQUIRED_COLUMN = "missing_required_column"


class RowError(StrEnum):
    COLUMN_COUNT_MISMATCH = "column_count_mismatch"
    DATE_FORMAT = "date_format"
    DATE_IN_FUTURE = "date_in_future"
    MENU_ID_INVALID = "menu_id_invalid"
    UNITS_INVALID = "units_invalid"
    AMOUNT_INVALID = "amount_invalid"
    ROW_ID_INVALID = "row_id_invalid"
    ROW_ID_DUPLICATE = "row_id_duplicate_in_file"


@dataclass(frozen=True)
class ImportFormat:
    key: str
    label: str
    status: FormatStatus
    basis: SalesBasis
    #: ImportField 값 -> 허용하는 열 이름. 근거가 있는 이름만 적는다.
    aliases: Mapping[str, tuple[str, ...]]
    evidence: str


IMPORT_FORMATS: tuple[ImportFormat, ...] = (
    ImportFormat(
        key="storeos-sales-csv-v1",
        label="Store OS 매출 CSV",
        status=FormatStatus.VERIFIED,
        basis=SalesBasis.SALE,
        aliases={
            "business_date": ("business_date",),
            "menu_id": ("menu_id",),
            "units_sold": ("units_sold",),
            "amount_krw": ("amount_krw",),
            "source_row_id": ("source_row_id",),
        },
        evidence="scripts/ops/import_manual_sales_csv.py FIELDS (열 4개) + 선택 열 amount_krw",
    ),
    ImportFormat(
        key="tossplace-local-contract-draft-v1",
        label="토스플레이스 매출 (로컬 계약 초안)",
        status=FormatStatus.DRAFT,
        basis=SalesBasis.SALE,
        aliases={
            "business_date": ("businessDate",),
            "menu_id": ("menuId", "menu_id"),
            "units_sold": ("quantity", "units"),
            "amount_krw": ("amount", "amount_krw"),
            "source_row_id": ("saleId", "sourceRowId", "source_row_id", "id"),
        },
        evidence=(
            "src/infrastructure/drivers/pos_sales.py map_tossplace_sales 의 키 이름. "
            "DRAFT 계약이며 실제 내보내기 파일의 열 이름이 아니다."
        ),
    ),
    ImportFormat(
        key="smartstore-payout-export",
        label="스마트스토어 정산 내보내기",
        status=FormatStatus.NEEDS_SAMPLE,
        basis=SalesBasis.PAYOUT,
        aliases={},
        evidence="레포에 열 이름 근거가 없다. 대표 파일을 받은 뒤 정한다(PLAN_69 P69-I01).",
    ),
    ImportFormat(
        key=CUSTOM_FORMAT_KEY,
        label="열 직접 지정",
        status=FormatStatus.CUSTOM,
        basis=SalesBasis.SALE,
        aliases={},
        evidence="점주가 열을 직접 지정한다. 열 이름의 공급자 근거를 주장하지 않는다.",
    ),
)
_FORMATS_BY_KEY = {item.key: item for item in IMPORT_FORMATS}


def import_format(key: str) -> ImportFormat:
    try:
        return _FORMATS_BY_KEY[key]
    except KeyError:
        raise InvalidValue("unknown import format") from None


@dataclass(frozen=True)
class PreviewRow:
    row_no: int
    source_row_id: str | None
    business_date: str | None
    menu_id: str | None
    units_sold: int | None
    amount_krw: int | None
    idempotency_key: str | None
    error_codes: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        return not self.error_codes


@dataclass(frozen=True)
class ImportPreview:
    format_key: str | None
    format_status: FormatStatus | None
    basis: SalesBasis | None
    store_id: str
    source_label: str
    source_label_key: str
    mapping: dict[str, str]
    headers: tuple[str, ...]
    suggested_mapping: dict[str, str]
    encoding: str | None
    file_sha256: str
    byte_size: int
    identity_basis: str
    rows: tuple[PreviewRow, ...]
    file_errors: tuple[str, ...]
    approval_digest: str = field(default="")

    @property
    def counts(self) -> dict[str, int]:
        valid = sum(row.is_valid for row in self.rows)
        return {"total": len(self.rows), "valid": valid, "invalid": len(self.rows) - valid}

    def valid_rows(self) -> tuple[PreviewRow, ...]:
        return tuple(row for row in self.rows if row.is_valid)


def normalize_label(label: str) -> tuple[str, str]:
    """원천 이름을 검증하고 (표시 이름, 비교 키)를 돌려준다."""

    text = unicodedata.normalize("NFC", label).strip()
    if not 1 <= len(text) <= MAX_LABEL_LENGTH or not text.isprintable():
        raise InvalidValue("source label must be a short single line")
    return text, text.casefold()


def row_idempotency_key(*, store_id: str, label_key: str, identity: str) -> str:
    """같은 매장·원천·행 식별자는 어느 파일로 와도 같은 키를 만든다."""

    digest = _sha256_json([KEY_VERSION, store_id, label_key, identity])
    return KEY_PREFIX + digest


def build_preview(
    raw: bytes,
    *,
    store_id: str,
    source_label: str,
    today: date,
    format_key: str | None = None,
    column_mapping: Mapping[str, str] | None = None,
) -> ImportPreview:
    """파일 바이트를 읽어 미리보기를 만든다. 요청 자체가 잘못되면 `InvalidValue`를 낸다.

    파일 내용이 잘못된 경우는 예외가 아니라 `file_errors`와 행별 `error_codes`로 돌려준다.
    그래야 화면이 오류 위치를 보여 줄 수 있다.
    """

    store = _store_id(store_id)
    label, label_key = normalize_label(source_label)
    requested = import_format(format_key) if format_key is not None else None
    explicit = _clean_mapping_request(column_mapping)
    file_sha = hashlib.sha256(raw).hexdigest()

    def finish(**values: Any) -> ImportPreview:
        base = {
            "format_key": None,
            "format_status": None,
            "basis": None,
            "store_id": store,
            "source_label": label,
            "source_label_key": label_key,
            "mapping": {},
            "headers": (),
            "suggested_mapping": {},
            "encoding": None,
            "file_sha256": file_sha,
            "byte_size": len(raw),
            "identity_basis": "source_row_id",
            "rows": (),
            "file_errors": (),
        } | values
        preview = ImportPreview(**base)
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
    if len(set(name.casefold() for name in named)) != len(named):
        return finish(
            encoding=encoding, headers=headers, file_errors=(FileError.HEADER_INVALID.value,)
        )

    chosen, mapping, suggested = _resolve_format(headers, requested, explicit)
    base_values: dict[str, Any] = {
        "format_key": chosen.key,
        "format_status": chosen.status,
        "basis": chosen.basis,
        "encoding": encoding,
        "headers": headers,
        "mapping": mapping,
        "suggested_mapping": suggested,
        "identity_basis": (
            "source_row_id" if ImportField.SOURCE_ROW_ID.value in mapping else "content"
        ),
    }
    if chosen.status is FormatStatus.NEEDS_SAMPLE or chosen.basis is not SalesBasis.SALE:
        return finish(**base_values, file_errors=(FileError.FORMAT_NOT_SUPPORTED.value,))
    errors = [
        f"{FileError.MISSING_REQUIRED_COLUMN.value}:{item.value}"
        for item in REQUIRED_FIELDS
        if item.value not in mapping
    ]
    if errors:
        return finish(**base_values, file_errors=(*errors, FileError.MAPPING_REQUIRED.value))
    data = records[1:]
    if not 1 <= len(data) <= MAX_DATA_ROWS:
        return finish(**base_values, file_errors=(FileError.ROW_COUNT_OUT_OF_RANGE.value,))

    rows = _build_rows(
        data,
        headers=headers,
        mapping=mapping,
        store_id=store,
        label_key=label_key,
        today=today,
    )
    return finish(**base_values, rows=rows)


def _store_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise InvalidValue("store id must be a UUID") from None


def _clean_mapping_request(mapping: Mapping[str, str] | None) -> dict[str, str]:
    if not mapping:
        return {}
    allowed = {item.value for item in ImportField}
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


def _header_lookup(headers: tuple[str, ...]) -> dict[str, str]:
    return {name.casefold(): name for name in headers if name}


def _match_aliases(headers: tuple[str, ...], fmt: ImportFormat) -> dict[str, str]:
    lookup = _header_lookup(headers)
    mapping: dict[str, str] = {}
    for field_name, names in fmt.aliases.items():
        for name in names:
            found = lookup.get(name.casefold())
            if found is not None:
                mapping[field_name] = found
                break
    return mapping


def _resolve_format(
    headers: tuple[str, ...],
    requested: ImportFormat | None,
    explicit: dict[str, str],
) -> tuple[ImportFormat, dict[str, str], dict[str, str]]:
    """(형식, 열 매핑, 제안 매핑)을 정한다. 추측하지 않고 근거 있는 별칭만 쓴다."""

    lookup = _header_lookup(headers)
    if explicit:
        mapping: dict[str, str] = {}
        for field_name, header in explicit.items():
            found = lookup.get(header.casefold())
            if found is None:
                raise InvalidValue("column mapping names a column that is not in the file")
            mapping[field_name] = found
        return requested or _FORMATS_BY_KEY[CUSTOM_FORMAT_KEY], mapping, {}
    if requested is not None:
        mapping = _match_aliases(headers, requested)
        return requested, mapping, mapping if requested.key == CUSTOM_FORMAT_KEY else {}
    candidates = [
        item
        for item in IMPORT_FORMATS
        if item.aliases and item.status in {FormatStatus.VERIFIED, FormatStatus.DRAFT}
    ]
    required = {item.value for item in REQUIRED_FIELDS}
    for item in candidates:
        mapping = _match_aliases(headers, item)
        if required <= set(mapping):
            return item, mapping, {}
    suggested: dict[str, str] = {}
    for item in candidates:
        for field_name, header in _match_aliases(headers, item).items():
            if header not in suggested.values():
                suggested.setdefault(field_name, header)
    return _FORMATS_BY_KEY[CUSTOM_FORMAT_KEY], dict(suggested), suggested


def _parse_date(text: str, today: date) -> tuple[str | None, str | None]:
    if not _DATE.fullmatch(text):
        return None, RowError.DATE_FORMAT.value
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None, RowError.DATE_FORMAT.value
    if parsed.year < 2000:
        return None, RowError.DATE_FORMAT.value
    if parsed > today:
        return None, RowError.DATE_IN_FUTURE.value
    return parsed.isoformat(), None


def _build_rows(
    data: list[list[str]],
    *,
    headers: tuple[str, ...],
    mapping: dict[str, str],
    store_id: str,
    label_key: str,
    today: date,
) -> tuple[PreviewRow, ...]:
    position = {name: index for index, name in enumerate(headers) if name}
    parsed: list[dict[str, Any]] = []
    for offset, cells in enumerate(data):
        row_no = offset + 2
        item: dict[str, Any] = {
            "row_no": row_no,
            "errors": [],
            "date": None,
            "menu": None,
            "units": None,
            "amount": None,
            "row_id": None,
        }
        parsed.append(item)
        if len(cells) != len(headers):
            item["errors"].append(RowError.COLUMN_COUNT_MISMATCH.value)
            continue

        def cell(field_name: ImportField, cells: list[str] = cells) -> str | None:
            header = mapping.get(field_name.value)
            return None if header is None else cells[position[header]].strip()

        date_text = cell(ImportField.BUSINESS_DATE) or ""
        item["date"], date_error = _parse_date(date_text, today)
        if date_error:
            item["errors"].append(date_error)
        menu = cell(ImportField.MENU_ID) or ""
        if not 1 <= len(menu) <= _MAX_TEXT or not menu.isprintable():
            item["errors"].append(RowError.MENU_ID_INVALID.value)
        else:
            item["menu"] = menu
        units = cell(ImportField.UNITS_SOLD) or ""
        if _UNITS.fullmatch(units) and int(units) <= _MAX_UNITS:
            item["units"] = int(units)
        else:
            item["errors"].append(RowError.UNITS_INVALID.value)
        amount = cell(ImportField.AMOUNT_KRW)
        if amount:
            if _AMOUNT.fullmatch(amount) and int(amount.replace(",", "")) <= _MAX_AMOUNT_KRW:
                item["amount"] = int(amount.replace(",", ""))
            else:
                item["errors"].append(RowError.AMOUNT_INVALID.value)
        if ImportField.SOURCE_ROW_ID.value in mapping:
            row_id = cell(ImportField.SOURCE_ROW_ID) or ""
            if 1 <= len(row_id) <= _MAX_TEXT and row_id.isprintable():
                item["row_id"] = row_id
            else:
                item["errors"].append(RowError.ROW_ID_INVALID.value)

    by_source_row = ImportField.SOURCE_ROW_ID.value in mapping
    if by_source_row:
        repeated = {
            value
            for value, count in Counter(
                item["row_id"] for item in parsed if item["row_id"] is not None
            ).items()
            if count > 1
        }
        for item in parsed:
            if item["row_id"] in repeated:
                item["errors"].append(RowError.ROW_ID_DUPLICATE.value)
    else:
        seen: Counter[tuple[Any, ...]] = Counter()
        for item in parsed:
            if item["date"] and item["menu"] and item["units"] is not None:
                content = (item["date"], item["menu"], item["units"], item["amount"])
                occurrence = seen[content]
                seen[content] += 1
                item["row_id"] = "content:" + _sha256_json([*content, occurrence])

    rows: list[PreviewRow] = []
    for item in parsed:
        identity = item["row_id"]
        rows.append(
            PreviewRow(
                row_no=item["row_no"],
                source_row_id=identity if by_source_row else None,
                business_date=item["date"],
                menu_id=item["menu"],
                units_sold=item["units"],
                amount_krw=item["amount"],
                idempotency_key=(
                    None
                    if identity is None
                    else row_idempotency_key(
                        store_id=store_id, label_key=label_key, identity=identity
                    )
                ),
                error_codes=tuple(item["errors"]),
            )
        )
    return tuple(rows)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _with_digest(preview: ImportPreview) -> ImportPreview:
    payload = {
        "mapping_version": MAPPING_VERSION,
        "store_id": preview.store_id,
        "label_key": preview.source_label_key,
        "format_key": preview.format_key,
        "mapping": preview.mapping,
        "file_sha256": preview.file_sha256,
        "file_errors": list(preview.file_errors),
        "rows": [
            [
                row.row_no,
                row.idempotency_key,
                row.business_date,
                row.menu_id,
                row.units_sold,
                row.amount_krw,
                list(row.error_codes),
            ]
            for row in preview.rows
        ],
    }
    return ImportPreview(**{**preview.__dict__, "approval_digest": _sha256_json(payload)})
