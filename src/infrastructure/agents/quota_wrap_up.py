"""도구 호출 한도에 걸린 호출을 run 실패 대신 마무리 안내로 돌려줍니다 (PLAN71 R1 유예 결함).

실행당 도구 호출 한도(`max_tool_calls`)는 모델이 도구를 끝없이 돌리지 않게 하는 안전장치이므로
없애지 않습니다. 다만 한도 거부가 예외로 run 전체를 끝내면, 답변 도구 몫
(`RESERVED_ANSWER_CALLS`)이 남아 있어도 모델이 그 몫을 쓸 기회가 없습니다. 이 객체는 한도 거부만
모델에게 안내로 돌려주어 남은 몫으로 답하게 합니다.

## 규칙

1. 한도 거부(`tool_quota_exceeded`)만 대상입니다. 허용 목록·인자 검증·권한 거부는 안내하지 않고
   이전처럼 예외로 run을 멈춥니다.
2. 안내는 서로 다른 모델 응답 `MAX_WRAP_UP_TURNS`번까지만 줍니다. 한 응답 안에서 병렬로 호출한
   거부는 같은 몫을 씁니다. 모델이 안내를 무시하고 계속 호출하면 이전처럼 예외로 멈춥니다.
3. 안내는 도구를 실행하지 않습니다. 거부 감사 기록과 trace는 호출자가 그대로 남깁니다.
4. 설정하지 않은 호출자(기본값 None)는 이전과 똑같이 동작합니다.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from typing import Any

from langchain_core.messages import AIMessage

from src.infrastructure.kernel.policy_hook import ANSWER_TOOLS

QUOTA_DENY_CODE = "tool_quota_exceeded"
#: 안내를 줄 수 있는 서로 다른 모델 응답의 수. 한도 뒤에 모델이 답할 기회로는 충분히 작다.
MAX_WRAP_UP_TURNS = 2

_AFTER_READ = json.dumps(
    {
        "status": QUOTA_DENY_CODE,
        "instruction": (
            "이 실행의 도구 호출 한도에 도달해 방금 호출은 실행되지 않았습니다. "
            "도구를 더 호출하지 말고, 지금까지 확인한 내용만으로 manager_answer 도구를 호출해 "
            "사용자에게 답하십시오. 확인하지 못한 내용은 확인하지 못했다고 밝히십시오."
        ),
    },
    ensure_ascii=False,
)
#: 답변 도구 자신이 한도에 걸렸다. 답변 도구를 다시 부르라고 하면 같은 거부를 반복한다.
_AFTER_ANSWER = json.dumps(
    {
        "status": QUOTA_DENY_CODE,
        "instruction": (
            "답변 도구의 호출 한도에도 도달해 방금 호출은 실행되지 않았습니다. "
            "도구를 더 호출하지 말고, 지금까지 확인한 내용만으로 사용자에게 일반 문장 하나로 "
            "답하십시오. 도구나 한도 같은 내부 사정은 설명하지 말고, 확인하지 못한 내용만 "
            "확인하지 못했다고 밝히십시오. 앞선 답변 시도가 보류 사유를 알려 주었다면 그 요구 "
            "문장을 그대로 포함하십시오."
        ),
    },
    ensure_ascii=False,
)


class QuotaWrapUp:
    """run 하나가 한도 안내를 받은 모델 응답을 기억한다. run마다 새로 만든다."""

    def __init__(self, *, max_turns: int = MAX_WRAP_UP_TURNS) -> None:
        self._max_turns = max_turns
        self._turns: set[str] = set()
        self._lock = threading.Lock()

    def notice(self, reason_code: str, turn_key: str, *, tool_name: str) -> str | None:
        """한도 거부면 안내 본문을, 그 밖의 사유이거나 안내를 다 썼으면 None을 돌려준다.

        거부된 도구가 답변 도구이면 답변 도구를 다시 부르라고 하지 않는다.
        """

        if reason_code != QUOTA_DENY_CODE:
            return None
        with self._lock:
            if turn_key not in self._turns:
                if len(self._turns) >= self._max_turns:
                    return None
                self._turns.add(turn_key)
        return _AFTER_ANSWER if tool_name in ANSWER_TOOLS else _AFTER_READ


def quota_turn_key(state: Any, call_id: str) -> str:
    """이 호출을 만든 모델 응답의 식별자. 찾지 못하면 호출 식별자를 쓴다."""

    messages = state.get("messages") if isinstance(state, Mapping) else None
    if isinstance(messages, (list, tuple)):
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                identity = message.id
                return identity if isinstance(identity, str) and identity.strip() else call_id
    return call_id
