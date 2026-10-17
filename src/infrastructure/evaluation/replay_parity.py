"""읽기 전용 replay와 원본 run의 의미 대조 (PLAN_71 P71-C07).

원본 run이 조회 도구와 파일 읽기 도구만 썼다면 같은 입력과 같은 모델 응답에서 호출 순서, 호출 인자,
호출 결과, 최종 답변이 같은지 대조할 수 있습니다. 원본이 service 도구를 썼다면 그 효과는 replay에
없으므로 대조 가능하지 않다고 표시합니다(`comparable=False`). 본문은 보관하지 않고 해시만
비교합니다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from src.domain.services.readonly_replay_policy import ALLOWED_TOOL_NAMES


@dataclass(frozen=True)
class ReplayCall:
    name: str
    args_digest: str
    result_digest: str | None


@dataclass(frozen=True)
class ReplayTranscript:
    calls: tuple[ReplayCall, ...]
    answer_digest: str | None


def _sha(value: object) -> str:
    return hashlib.sha256(str(value).encode()).hexdigest()


def transcript_from_messages(messages: Sequence[BaseMessage]) -> ReplayTranscript:
    """메시지에서 호출 순서, 결과 해시, 최종 답변 해시만 뽑습니다. 본문은 보관하지 않습니다."""
    calls: list[ReplayCall] = []
    pending: list[tuple[int, str]] = []
    answer: str | None = None
    for message in messages:
        if isinstance(message, AIMessage):
            if message.tool_calls:
                for call in message.tool_calls:
                    args = json.dumps(call.get("args", {}), sort_keys=True, default=str)
                    pending.append((len(calls), str(call.get("id", ""))))
                    calls.append(ReplayCall(str(call["name"]), _sha(args), None))
            else:
                answer = _sha(message.text.strip())
        elif isinstance(message, ToolMessage):
            for position, (index, call_id) in enumerate(pending):
                if call_id == message.tool_call_id:
                    calls[index] = replace(calls[index], result_digest=_sha(message.content))
                    del pending[position]
                    break
    return ReplayTranscript(tuple(calls), answer)


@dataclass(frozen=True)
class ParityVerdict:
    comparable: bool
    matches: bool
    reasons: tuple[str, ...]


def compare_parity(original: ReplayTranscript, replayed: ReplayTranscript) -> ParityVerdict:
    """원본 run과 replay의 호출 순서, 결과, 답변을 대조합니다. service 도구가 있으면 건너뜁니다."""
    service = sorted({c.name for c in original.calls} - ALLOWED_TOOL_NAMES)
    if service:
        return ParityVerdict(False, False, tuple(f"service_tool_in_original:{n}" for n in service))
    reasons: list[str] = []
    if tuple(c.name for c in original.calls) != tuple(c.name for c in replayed.calls):
        reasons.append("call_sequence_differs")
    else:
        for before, after in zip(original.calls, replayed.calls, strict=True):
            if before.args_digest != after.args_digest:
                reasons.append(f"args_differ:{before.name}")
            if before.result_digest != after.result_digest:
                reasons.append(f"result_differs:{before.name}")
    if original.answer_digest != replayed.answer_digest:
        reasons.append("answer_differs")
    return ParityVerdict(True, not reasons, tuple(reasons))
