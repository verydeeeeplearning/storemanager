"""정제 요약 — 사람·에이전트가 쓴 텍스트를 참조 뒤에 두는 저장 단위 (PLAN_50).

## 왜 있나

사고 인입(`IncidentIntakeBody`)과 고객 문의 인입(`ManualIntakeBody`)은 `redacted:` 로
시작하는 참조를 **필수**로 받는다. 그런데 그 참조가 가리키는 것을 저장하는 곳이 레포
어디에도 없었다 — 에이전트 경로마저 `f"redacted:{dedupe_key}"` 로 **가리킬 대상 없는**
문자열을 만든다(`incidents.py:607`). 그래서 사고가 무엇인지 아무도 모르는 상태였다.

`redacted:` 접두사는 *"텍스트를 쓰지 마라"* 가 아니라 *"정제한 요약을 어딘가 두고 그
주소를 달라"* 는 뜻이다. 이 모듈이 그 "어딘가"의 규칙을 소유한다.

## 무엇을 보장하고 무엇을 보장하지 않나

🔒 **보장한다**: 구조화된 식별자(전화·이메일·주민등록번호·사업자등록번호)와 자격증명·
지시문 모양의 내용은 **저장되지 않는다**. 마스킹이 아니라 **거부**다(PLAN_50 D-1) —
한국어 인명 마스킹은 신뢰할 수 없고, 놓쳐서 저장된 개인정보는 되돌릴 수 없다.

⚠️ **보장하지 않는다**: **사람 이름.** 한국어 인명에는 패턴이 없다. `수연 씨가 오늘 못
나옵니다` 는 통과한다. 이 저장소를 "개인정보 안전"으로 읽으면 안 된다 — 그 자리는
보존기한과 접근통제(테넌트 RLS + 매장 멤버십)가 맡는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.services.safe_model_data import (
    contains_sensitive_identity_data,
    sanitize_model_text,
)

# 🔒 4KB(`sanitize_model_text` 기본값)가 아니라 2KB 다. 사고 요약은 폰에서 읽는 몇 줄이고,
#    길어질수록 개인정보가 섞일 확률만 오른다. 한글 기준 약 660자.
MAX_SUMMARY_BYTES = 2_000

# `redacted:<uuid>` — 용도를 ref 에 박지 않는다(PLAN_50 D-3). 용도는 행의 컬럼이다.
_REF = re.compile(r"^redacted:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")


class SummaryPurpose(StrEnum):
    INCIDENT_SUMMARY = "incident_summary"
    CUSTOMER_CASE_BODY = "customer_case_body"


class RejectionCode(StrEnum):
    """거부 **사유**만 소유한다 — 사용자에게 보일 문구는 표면이 정한다.

    도메인이 한국어 문구를 들고 있으면 웹·모바일·알림이 서로 다른 말을 하기 시작한다.
    """

    EMPTY = "empty"
    TOO_LONG = "too_long"
    IDENTITY_DATA = "identity_data"
    UNSAFE_CONTENT = "unsafe_content"


def summary_rejection(body: str) -> RejectionCode | None:
    """저장할 수 없는 이유. `None` 이면 저장 가능.

    🔒 **검사 순서가 의미를 만든다.** 길이를 먼저 보는 이유는, 아주 긴 입력을 PII 스캐너에
    통째로 넣지 않기 위해서다. 그리고 `sanitize_model_text` 는 길이와 내용을 **같은 예외**로
    던지므로, 길이를 먼저 걸러야 사용자에게 정확한 사유를 줄 수 있다.
    """
    trimmed = body.strip()
    if not trimmed:
        return RejectionCode.EMPTY
    if len(trimmed.encode("utf-8")) > MAX_SUMMARY_BYTES:
        return RejectionCode.TOO_LONG
    if contains_sensitive_identity_data(trimmed):
        return RejectionCode.IDENTITY_DATA
    try:
        sanitize_model_text(trimmed, max_bytes=MAX_SUMMARY_BYTES)
    except ValueError:
        return RejectionCode.UNSAFE_CONTENT
    return None


def normalize_summary_body(body: str) -> str:
    reason = summary_rejection(body)
    if reason is not None:
        raise InvalidValue(f"redacted summary rejected: {reason.value}")
    return body.strip()


def redacted_summary_ref(summary_id: str) -> str:
    return f"redacted:{summary_id}"


def summary_id_from_ref(ref: str) -> str | None:
    """`None` = **우리 저장소의 참조가 아니다** — 읽기 실패가 아니다.

    🔒 저장소가 생기기 전에 만들어진 참조가 전부 이 모양이다(`redacted:incident-summary-1`).
    여기서 예외를 던지면 에이전트가 만든 정상 사고가 통째로 고장으로 보인다(PLAN_50 D-4).
    """
    match = _REF.fullmatch(ref)
    return match.group(1) if match else None


@dataclass(frozen=True)
class RedactedSummary:
    id: str
    tenant_id: str
    store_id: str
    purpose: SummaryPurpose
    body: str
    author_id: str
    author_role: str
    created_at: datetime
    retention_until: datetime

    def __post_init__(self) -> None:
        if summary_rejection(self.body) is not None:
            raise InvalidValue("redacted summary body did not pass its own rules")
        if self.retention_until <= self.created_at:
            raise InvalidValue("retention_until must follow created_at")

    @property
    def ref(self) -> str:
        return redacted_summary_ref(self.id)
