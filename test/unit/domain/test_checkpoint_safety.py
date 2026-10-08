"""체크포인트에 무엇이 영속될 수 있는가 — 도메인 경계에서 직접 검증.

PLAN: PLAN_39 M0.4 · PLAN_44 Phase 1.2 (A6)

체크포인트는 durable Postgres 행이다. 전화번호나 API 키가 여기 들어가면 개인정보 사고이자
크리덴셜 유출이다. 종전에 이 방어는 `graph_driver.py`의 private 함수로만 존재했고
유일한 센서(`integration/test_checkpoint_state_json_safe.py`)도 그 파일 전체에 결합돼 있었다.
규칙을 `domain/services/checkpoint_safety.py`로 옮겼으므로 여기서 직접 고정한다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import ContextFact, Observation
from src.domain.services.checkpoint_safety import (
    MAX_CHECKPOINT_FACT_TEXT_BYTES,
    MAX_CHECKPOINT_FACTS,
    checkpoint_fact,
    checkpoint_observation,
    checkpoint_ref,
    checkpoint_safe_signals,
    mask_identity_in_model_text,
)
from src.domain.services.observability import REDACTED_SPAN
from src.domain.services.safe_model_data import contains_sensitive_identity_data

_PHONE = "summary:010-1234-5678"
_API_KEY = "source:nvapi-ABCDEFGH12345678"


def _fact(**over: object) -> ContextFact:
    base: dict[str, object] = {
        "fact_ref": "fact:grant-001",
        "text": "지원금 공고가 갱신되었다",
        "citation_ref": "ref:source/bizinfo",
        "data_class": "public",
        "trust_level": "reviewed",
    }
    base.update(over)
    return ContextFact(**base)  # type: ignore[arg-type]


def test_opaque_refs_pass_and_are_returned_unchanged() -> None:
    assert checkpoint_ref("summary:grant/2026-01", "summary_ref") == "summary:grant/2026-01"
    assert checkpoint_ref("fact:a.b-c_d", "fact_ref") == "fact:a.b-c_d"


@pytest.mark.parametrize(
    "value",
    [
        _PHONE,
        _API_KEY,
        "summary:홍길동",
        "summary:hong@example.com",
    ],
    ids=["phone", "api_key", "person_name", "email"],
)
def test_sensitive_values_never_reach_a_checkpoint_ref(value: str) -> None:
    """민감정보가 ref 형태를 갖췄더라도 거부된다 — 패턴 통과가 면죄부가 아니다."""
    with pytest.raises(ValueError, match="bounded opaque reference"):
        checkpoint_ref(value, "summary_ref")


@pytest.mark.parametrize(
    "value",
    [
        123,
        None,
        "",
        "no-colon-here",
        "1leading-digit:x",
        "summary:" + "a" * 600,
        "summary:공백 포함",
    ],
    ids=["int", "none", "empty", "no_colon", "leading_digit", "too_long", "space"],
)
def test_non_opaque_values_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="bounded opaque reference"):
        checkpoint_ref(value, "summary_ref")


def test_signals_are_an_allowlist_and_unknown_keys_are_dropped() -> None:
    """미지 신호는 조용히 버린다 — sensor가 임의 키로 체크포인트를 오염시킬 수 없다."""
    admitted = checkpoint_safe_signals(
        {
            "source": "source:bizinfo",
            "row_count": "42",
            "data_class": "internal",
            "attacker_note": "010-1234-5678",
            "free_text": "무엇이든",
        }
    )
    assert admitted == {"source": "source:bizinfo", "row_count": "42", "data_class": "internal"}


@pytest.mark.parametrize(
    "signals",
    [
        {"source": _PHONE},
        {"row_count": "-1"},
        {"row_count": "1e9"},
        {"data_class": "top_secret"},
        {"source": 5},
        {"data_class": "a" * 200},
        dict.fromkeys((f"k{i}" for i in range(17)), "v"),
    ],
    ids=[
        "sensitive_source",
        "negative_count",
        "scientific_count",
        "unknown_class",
        "non_string",
        "over_length",
        "too_many_signals",
    ],
)
def test_invalid_signals_fail_closed(signals: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        checkpoint_safe_signals(signals)


def test_clean_fact_persists_a_digest_and_no_text() -> None:
    persisted = checkpoint_fact(_fact())

    assert persisted["contains_pii"] is False
    assert persisted["content_ref"].startswith("sha256:")
    assert "text" not in persisted
    assert persisted["fact_ref"] == "fact:grant-001"


def test_unflagged_sensitive_text_is_detected_and_its_digest_is_omitted() -> None:
    """`contains_pii=False`라고 주장해도 텍스트가 민감하면 digest를 만들지 않는다.

    digest는 짧은 평문에 대해 사전공격이 가능하므로, 민감 텍스트에 대해서는
    해시조차 남기지 않는 것이 계약이다. sensor의 자기신고를 신뢰하지 않는다.
    """
    persisted = checkpoint_fact(_fact(text="연락처는 010-1234-5678 이다", contains_pii=False))

    assert persisted["contains_pii"] is True
    assert persisted["content_ref"] is None


def test_declared_pii_omits_the_digest_even_when_text_looks_clean() -> None:
    persisted = checkpoint_fact(_fact(text="특이사항 없음", contains_pii=True))

    assert persisted["contains_pii"] is True
    assert persisted["content_ref"] is None


@pytest.mark.parametrize(
    "over",
    [
        {"text": 123},
        {"text": "가" * MAX_CHECKPOINT_FACT_TEXT_BYTES},
        {"data_class": "secret"},
        {"trust_level": "unknown"},
        {"contains_pii": 1},
        {"fact_ref": _PHONE},
        {"citation_ref": "not-a-ref"},
    ],
    ids=[
        "non_string_text",
        "oversized_text",
        "bad_data_class",
        "bad_trust_level",
        "truthy_non_bool_pii",
        "sensitive_fact_ref",
        "bad_citation_ref",
    ],
)
def test_invalid_facts_fail_closed(over: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        checkpoint_fact(_fact(**over))


def test_observation_projection_is_bounded_and_deduplicated() -> None:
    ok = checkpoint_observation(
        Observation(
            capability="mon03",
            summary_ref="summary:grant",
            signals={"source": "source:bizinfo"},
            facts=(_fact(), _fact(fact_ref="fact:grant-002")),
        )
    )
    assert [f["fact_ref"] for f in ok["facts"]] == ["fact:grant-001", "fact:grant-002"]
    assert ok["signals"] == {"source": "source:bizinfo"}

    with pytest.raises(ValueError, match="capability is invalid"):
        checkpoint_observation(
            Observation(capability="not_a_capability", summary_ref="summary:x", signals={})
        )

    with pytest.raises(ValueError, match="facts exceed"):
        checkpoint_observation(
            Observation(
                capability="mon03",
                summary_ref="summary:x",
                signals={},
                facts=tuple(_fact(fact_ref=f"fact:{i}") for i in range(MAX_CHECKPOINT_FACTS + 1)),
            )
        )

    with pytest.raises(ValueError, match="unique"):
        checkpoint_observation(
            Observation(
                capability="mon03",
                summary_ref="summary:x",
                signals={},
                facts=(_fact(), _fact()),
            )
        )


# ── D-57: 모델이 쓴 문장에서 식별번호를 가린다 ─────────────────────────────────────


def test_clean_model_text_passes_through_unchanged() -> None:
    """양성 대조 — 식별번호가 없는 문장은 한 글자도 바뀌지 않는다.

    이 대조가 없으면 모든 문장을 가려 버려도 아래 시험이 전부 초록이다.
    """
    text = "냉장고 온도가 5도 이하로 유지되어 통과입니다. 항목 3건 중 2건 확인, 습도 45%."

    assert mask_identity_in_model_text(text) == text


@pytest.mark.parametrize(
    ("text", "secret", "kept"),
    [
        ("연락처 010-1234-5678 로 전화", "010-1234-5678", ("연락처", "로 전화")),
        ("문의 owner@example.com 로 회신", "owner@example.com", ("문의", "로 회신")),
        ("주민번호 900101-1234567 확인", "900101-1234567", ("주민번호", "확인")),
        ("키 sk-abcdef123456789 사용", "sk-abcdef123456789", ("키", "사용")),
        # 감지 함수는 010 계열만 전화로 안다. 구간 가림은 하이픈 표기 일반 전화도 가린다.
        ("매장 전화 02-1234-5678 로", "02-1234-5678", ("매장 전화", "로")),
    ],
    ids=["phone", "email", "national_id", "api_key", "landline"],
)
def test_identity_span_is_masked_and_the_rest_of_the_sentence_is_kept(
    text: str, secret: str, kept: tuple[str, ...]
) -> None:
    """식별번호 구간만 가린다 — 판정 이유의 나머지 문장은 사람이 읽을 수 있게 남는다."""
    masked = mask_identity_in_model_text(text)

    assert secret not in masked
    assert REDACTED_SPAN in masked
    assert all(part in masked for part in kept)
    assert not contains_sensitive_identity_data(masked)


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("연락처 01012345678 로 전화", "01012345678"),
        ("사업자 123-45-67890 입니다", "123-45-67890"),
        ("헤더 Bearer abcdefgh12345678 사용", "abcdefgh12345678"),
    ],
    ids=["phone_without_hyphen", "business_number", "bearer_token"],
)
def test_unmaskable_identity_text_is_replaced_as_a_whole(text: str, secret: str) -> None:
    """구간 가림이 못 지우는 식별번호는 문장 전체를 가린다 — 일부만 남기지 않는다.

    구간 가림(`redact_sensitive_text`)은 하이픈 표기 전화·메일·주민번호·`sk-` 키만 안다. 감지
    함수(`contains_sensitive_identity_data`)는 더 넓다. 둘의 차이가 그대로 새는 길이므로
    가린 결과를 감지 함수로 다시 확인하고, 남아 있으면 통째로 바꾼다.
    """
    masked = mask_identity_in_model_text(text)

    assert secret not in masked
    assert masked == REDACTED_SPAN


def test_masking_is_idempotent() -> None:
    once = mask_identity_in_model_text("연락처 010-1234-5678 로 전화")

    assert mask_identity_in_model_text(once) == once


@pytest.mark.parametrize("value", [None, 5, b"010-1234-5678", ["010-1234-5678"]])
def test_non_string_model_text_is_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="model text must be a string"):
        mask_identity_in_model_text(value)  # type: ignore[arg-type]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "D-57: 기존 감지·가림 함수(contains_sensitive_identity_data, redact_sensitive_text)는 "
        "은행 계좌번호 모양을 모른다. 새 규칙을 만들지 않는다는 결정에 따라 공백으로 등재한다. "
        "계좌번호 규칙이 생기면 XPASS(strict)로 빨개지니 xfail을 지우고 정상 시험으로 바꾼다."
    ),
)
def test_bank_account_number_is_masked() -> None:
    masked = mask_identity_in_model_text("계좌 110-123-456789 로 송금")

    assert "110-123-456789" not in masked
