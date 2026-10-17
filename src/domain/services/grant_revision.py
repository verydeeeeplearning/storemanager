"""공고 내용 비교 규칙 - 같은 공고가 '개정됐는가'를 한 곳에서 판단한다 (P71-F030 후보 2).

같은 `external_id` 공고의 마감일이나 제목이 바뀐 채 다시 수집되면 그 공고는 개정된 것이다. 이 판단은
두 곳에서 필요하다. 수집(`ingest_grants`)은 저장한 행과 새로 받은 공고를 비교해 카탈로그를 개정하고,
감시(`BizinfoWatchSource`)는 받은 공고의 지문을 감지 큐의 마지막 지문과 비교해 개정 이벤트를 쌓는다.
두 판단이 다른 규칙을 쓰면 감시는 개정을 알리는데 카탈로그는 그대로이거나 그 반대가 된다. 그래서
정규화와 비교를 이 모듈 하나가 소유한다.

## 내용으로 세는 값

카탈로그 행에 실제로 저장되는 값만 센다. 소관 부처나 등록 시각처럼 저장하지 않는 값이 바뀌었다고
개정으로 세면 카탈로그는 그대로인데 이벤트만 쌓인다.

## 정규화

- 문자열은 앞뒤 공백을 지우고, 비어 있으면 `None` 이다.
- 날짜(`apply_start`, `apply_end`)는 `parse_apply_end` 로 해석해 ISO 문자열로 비교한다.
  `20261231` 과 `2026-12-31` 은 같은 날짜이므로 형식만 바뀐 것은 개정이 아니다. 해석하지
  못한 값은 앞뒤 공백만 지운 원문으로 비교한다(모르는 형식을 `None` 으로 삼키지 않는다).
- 읽은 축 목록은 순서와 무관하게 비교한다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from src.domain.services.grant_match import parse_apply_end
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements

APPLICATION_SOURCE_KEYS: tuple[str, ...] = ("detail_url", "receiving_inst")

CONTENT_KEYS: tuple[str, ...] = (
    "title",
    "support_field",
    "biz_type",
    "region",
    "max_revenue_krw",
    "min_employee_count",
    "max_employee_count",
    "requirement_axes_extracted",
    "apply_start",
    "apply_end",
    *APPLICATION_SOURCE_KEYS,
)
"""공고 내용으로 비교하는 카탈로그 열. 순서는 `changed_content_fields` 결과의 순서이기도 하다."""

_DATE_KEYS = frozenset({"apply_start", "apply_end"})
_COUNT_KEYS = frozenset({"max_revenue_krw", "min_employee_count", "max_employee_count"})


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _detail_url(value: object) -> str | None:
    text = _text(value)
    if text is None or len(text) > 2048 or any(ord(character) < 32 for character in text):
        return None
    try:
        parsed = urlsplit(text)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        _ = parsed.port
    except ValueError:
        return None
    return text


def _institution(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if text and len(text) <= 500 else None


def _date(value: object) -> str | None:
    text = _text(value)
    if text is None:
        return None
    parsed = parse_apply_end(text)
    return parsed.isoformat() if parsed is not None else text


def _count(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _axes(value: object) -> tuple[str, ...]:
    if not isinstance(value, list | tuple | set | frozenset):
        return ()
    return tuple(sorted(str(axis) for axis in value))


def _normalize(values: Mapping[str, Any]) -> dict[str, object]:
    content: dict[str, object] = {}
    for key in CONTENT_KEYS:
        raw = values.get(key)
        if key in _DATE_KEYS:
            content[key] = _date(raw)
        elif key in _COUNT_KEYS:
            content[key] = _count(raw)
        elif key == "detail_url":
            content[key] = _detail_url(raw)
        elif key == "receiving_inst":
            content[key] = _institution(raw)
        elif key == "requirement_axes_extracted":
            content[key] = _axes(raw)
        else:
            content[key] = _text(raw)
    return content


def catalog_row_values(catalog: GrantCatalog) -> dict[str, Any]:
    """받은 공고가 카탈로그에 저장하게 될 내용 열의 **저장 값**.

    수집이 행을 만들 때 이 값을 그대로 쓴다.

    업종 제한(`biz_type`)은 공고 본문에서 **읽은** 값만 적는다. 기업마당 지원분야는 업종이 아니므로
    `support_field` 에 따로 보존한다(P71-F030 과제 2).
    """
    requirements = catalog.requirements or GrantRequirements()
    return {
        "title": catalog.title,
        "support_field": _text(catalog.field),
        "biz_type": requirements.biz_type,
        "region": requirements.region,
        "max_revenue_krw": requirements.max_revenue_krw,
        "min_employee_count": requirements.min_employee_count,
        "max_employee_count": requirements.max_employee_count,
        "requirement_axes_extracted": list(requirements.extracted_axes),
        "apply_start": catalog.apply_start,
        "apply_end": catalog.apply_end,
        "detail_url": _detail_url(catalog.detail_url),
        "receiving_inst": _institution(catalog.receiving_inst),
    }


def catalog_content(catalog: GrantCatalog) -> dict[str, object]:
    """비교용으로 정규화한 내용. 저장 값(`catalog_row_values`)과 같은 출처에서 만든다."""
    return _normalize(catalog_row_values(catalog))


def row_content(row: Mapping[str, Any]) -> dict[str, object]:
    """저장된 카탈로그 행의 내용 열. 열이 없거나 비어 있는 옛 행은 '값 없음'으로 읽는다."""
    return _normalize(row)


def content_fingerprint(content: Mapping[str, object]) -> str:
    """정규화된 내용의 지문(sha256 16진수). 같은 내용이면 저장 형식과 무관하게 같다."""
    # Absent newly preserved metadata must not invalidate historical watch fingerprints.
    canonical = json.dumps(
        {
            key: content.get(key)
            for key in CONTENT_KEYS
            if key not in APPLICATION_SOURCE_KEYS or content.get(key) is not None
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=list,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def changed_content_fields(
    stored_row: Mapping[str, Any], incoming: Mapping[str, object]
) -> tuple[str, ...]:
    """저장된 행과 받은 내용이 다른 열의 이름. 같으면 빈 튜플이다."""
    stored = row_content(stored_row)
    wanted = _normalize(incoming)
    return tuple(key for key in CONTENT_KEYS if stored[key] != wanted[key])
