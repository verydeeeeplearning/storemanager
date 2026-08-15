"""도구 대화를 실으면서 **스캔 사각지대를 만들지 않는다** (PLAN_46 F-13).

## 무엇을 열었고, 그래서 무엇을 막아야 했나

F-13을 고치려면 `messages`에 도구 필드를 실어야 한다 — `tool_call_id`(불투명 id)와
assistant의 `tool_calls`. 그런데 `tool_calls[].function.arguments`는 **런타임 데이터**다.
Phase 3B가 `tool_schemas`를 별도 필드로 뺄 때 명시한 규칙이 정확히 여기 걸린다:

    🔒 여기 실리는 값은 **코드에서 파생된 것뿐**이다(도구 정의·도메인 스키마).
       런타임 데이터가 들어오면 PII 스캐너(= `messages`만 본다)를 우회하는 구멍이 된다.

## 사각지대의 정확한 위치

게이트웨이의 잔여 PII 스캔은 세 갈래였다:

1. `input`을 본다
2. `messages`를 보되 **`content`만** 읽는다
3. 나머지 payload 키를 본다 — 단 `{"input","messages"}`는 **제외**

그래서 메시지의 `content` **밖** 필드는 2가 안 보고 3이 건너뛴다. 도구 인자가 정확히
거기 들어온다. 채널을 열기 **전에** 2를 넓혔다(`_has_unstructured_message_pii`).

redaction 쪽은 이미 덮여 있었다 — `_redact_value`가 재귀적이라 중첩 dict/list까지 내려간다.
두 방어가 **함께** 성립해야 이 필드를 실을 수 있다.
"""

from __future__ import annotations

import json

import pytest
from src.infrastructure.model.gateway import _has_unstructured_message_pii

pytestmark = pytest.mark.security


def _assistant_with_args(arguments: dict[str, object]) -> list[dict[str, object]]:
    return [
        {
            "role": "assistant",
            "content": "",
            # 우리 payload 형상이다. OpenAI의 `{"function": {"name": ...}}`를 쓰지 않는
            # 이유는 `name` 키가 person-identity 가드에 걸려 **정상 호출이 전부 차단**되기
            # 때문이다(실측). wire 변환은 `openai_provider._to_messages`가 한다.
            "tool_calls": [
                {
                    "id": "call_00_abc",
                    "tool": "notify_owner",
                    "arguments": json.dumps(arguments, ensure_ascii=False),
                }
            ],
        }
    ]


class TestToolArgumentsAreScanned:
    """🔒 인자에 원문 신원정보가 들어오면 **차단**된다."""

    def test_a_phone_number_in_tool_arguments_is_caught(self) -> None:
        messages = _assistant_with_args({"phone": "010-1234-5678"})
        assert _has_unstructured_message_pii(
            messages, ("phone",), model_input=None, trusted_candidate_tools=None
        )

    def test_a_person_name_in_tool_arguments_is_caught(self) -> None:
        messages = _assistant_with_args({"owner_name": "김민수"})
        assert _has_unstructured_message_pii(
            messages, ("personal_name",), model_input=None, trusted_candidate_tools=None
        )

    def test_clean_arguments_pass(self) -> None:
        """정상 인자는 통과해야 한다 — 전부 막으면 도구가 죽는다."""
        messages = _assistant_with_args({"store_id": "store-001", "limit": 5})
        assert not _has_unstructured_message_pii(
            messages, (), model_input=None, trusted_candidate_tools=None
        )


class TestTheOpaqueIdIsNotMistakenForData:
    def test_a_tool_call_id_alone_does_not_trip_the_scanner(self) -> None:
        """`tool_call_id`는 provider가 만든 불투명 id다 — 이것까지 막으면 루프가 안 돈다."""
        messages = [
            {"role": "tool", "content": "기준집합 3건", "tool_call_id": "call_00_MYxqqE95U8JB"}
        ]
        assert not _has_unstructured_message_pii(
            messages, (), model_input=None, trusted_candidate_tools=None
        )


class TestTheWireShapeStaysOutOfThePayload:
    """🔒 OpenAI 형상을 payload에 쓰면 정상 도구 호출이 **전부** 차단된다 (실측)."""

    def test_a_bare_name_key_would_trip_the_person_identity_guard(self) -> None:
        from src.infrastructure.model.gateway import _contains_unredactable_person_identity

        openai_shape = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "retrieve_store_profile", "arguments": "{}"},
                }
            ],
        }
        assert _contains_unredactable_person_identity(openai_shape, trusted_candidate_tools=None), (
            "가드가 `name` 키를 더 이상 보지 않습니다 — "
            "우리 형상을 쓰는 이유가 사라졌는지 확인하세요."
        )

    def test_our_shape_passes_the_same_guard(self) -> None:
        from src.infrastructure.model.gateway import _contains_unredactable_person_identity

        ours = {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "c1", "tool": "retrieve_store_profile", "arguments": "{}"}],
        }
        assert not _contains_unredactable_person_identity(ours, trusted_candidate_tools=None)
