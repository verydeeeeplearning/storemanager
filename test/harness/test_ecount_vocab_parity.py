"""P71-F034: 이카운트 발주 파일 어휘가 백엔드 정본과 웹 사이에서 어긋나지 않는가.

열 필드 이름이나 기본 열 이름이 한쪽만 바뀌면 화면은 정상으로 보이지만 서버가 422로 거절하거나,
점주가 보는 기본 열 이름이 실제 파일과 달라진다. 웹 소스를 읽어 백엔드 정본과 맞댄다.
기대 목록을 손으로 적지 않고 양쪽 소스가 정본이다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

from src.domain.value_objects.ecount_files import (
    DEFAULT_ORDER_HEADERS,
    EcountOrderField,
)
from src.infrastructure.api.internal_operations import OrderProposalExportBody

_ROOT = Path(__file__).resolve().parents[2]
_ECOUNT_TS = (_ROOT / "web/lib/ecount-files.ts").read_text(encoding="utf-8")
_BFF = (_ROOT / "web/lib/manager-bff.ts").read_text(encoding="utf-8")
_VOCAB = (_ROOT / "web/lib/feature-vocab.ts").read_text(encoding="utf-8")


def _ts_fields() -> list[tuple[str, str]]:
    return re.findall(
        r"\{ field: '([a-z_]+)', label: '[^']*', defaultHeader: '([^']*)' \}", _ECOUNT_TS
    )


def test_the_extraction_reads_real_entries() -> None:
    """양성 대조. 추출이 비면 아래 대조가 공허하게 통과한다."""
    assert len(_ts_fields()) == 8


def test_default_headers_and_order_match_the_backend() -> None:
    expected = [(field.value, header) for field, header in DEFAULT_ORDER_HEADERS.items()]
    assert _ts_fields() == expected


def test_every_backend_field_is_accepted_by_the_bff_validator() -> None:
    block = _BFF[_BFF.index("const ecountColumn") : _BFF.index("const arrivalLine")]
    accepted = set(re.findall(r"'([a-z_]+)'", block))
    assert {item.value for item in EcountOrderField} <= accepted


def test_export_format_labels_cover_the_backend_literal() -> None:
    formats = set(get_args(OrderProposalExportBody.model_fields["format"].annotation))
    start = _VOCAB.index("const EXPORT_FORMAT_LABEL")
    body = _VOCAB[_VOCAB.index("{", start) : _VOCAB.index("};", start)]
    labelled = set(re.findall(r"^\s*([a-z_]+):", body, re.M))
    assert labelled == formats
    bff = re.search(r"case 'order-export': return shape\(value, \{[^}]*literal\(([^)]*)\)", _BFF)
    assert bff is not None
    assert set(re.findall(r"'([a-z_]+)'", bff.group(1))) == formats
