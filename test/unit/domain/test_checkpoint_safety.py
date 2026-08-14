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
)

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
