"""런타임 관측 봉투를 sink 독립 투영 입력으로 옮기는 순수 함수 (PLAN_71 P71-C04).

`ObservabilityEnvelope` 는 이미 run 단위 root(`trace_id`)와 span 부모(`parent_span_id`)를 갖고
있고, 두 값 모두 `run_id` 와 logical key 에서 결정론적으로 파생됩니다. 그래서 재시도와 resume 에서
같은 값이 나옵니다. 이 모듈은 그 값을 C03 의 투영 계약(`project_trace_event`)이 받는 불투명 ref
(`trace_ref`, `source_event_ref`, `parent_event_ref`)로 바꿉니다.

규칙은 다음과 같습니다.
1. ref 는 원본 id 의 해시입니다. 원본 id 나 `actor_id` 는 어떤 필드에도 들어가지 않습니다.
2. 같은 (tenant, trace, span) 은 언제나 같은 ref 를 냅니다. 재시도와 resume 도 새 ref 를 만들지
   않습니다.
3. 비용은 금액이 아니라 `cost_ref` 로만 잇습니다. 금액의 정본은 비용 원장이고 trace 는 정본이
   아닙니다.
4. 이 모듈은 어떤 sink 도 조립하지 않습니다. 도메인은 stdlib 와 `src.domain` 만 import 합니다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from hashlib import sha256
from typing import Any

from src.domain.interfaces.ports import ObservabilityEnvelope

_REF_HEX_LENGTH = 48

#: 투영 metadata 의 닫힌 token 키 중 봉투가 그대로 채울 수 있는 것.
_TOKEN_FIELDS = (
    "capability",
    "event_name",
    "span_kind",
    "graph_version",
    "prompt_version",
    "agent_version",
    "tool_registry_version",
    "model_policy_version",
    "model_name",
    "data_class",
    "retention_class",
    "redaction_policy_ref",
    "trace_policy_ref",
)
_REF_FIELDS = ("payload_ref", "cost_ref", "eval_ref")

_TERMINATION_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{0,63}")

_LLM_EVENTS = frozenset({"model.turn"})
_TOOL_EVENTS = frozenset({"tool.call", "driver.call", "outbox.dispatch"})
_ERROR_EVENTS = {"guardrail.block": "guardrail.block"}


def _hashed(namespace: str, *parts: str) -> str:
    digest = sha256(":".join(parts).encode()).hexdigest()[:_REF_HEX_LENGTH]
    return f"{namespace}:{digest}"


def trace_ref(envelope: ObservabilityEnvelope) -> str:
    """run 하나의 trace root 를 가리키는 불투명 ref."""
    return _hashed("trace-ref", envelope.tenant_id, envelope.trace_id)


def event_ref(envelope: ObservabilityEnvelope, span_id: str | None = None) -> str:
    """span 하나를 가리키는 불투명 ref. `span_id` 를 주면 같은 run 의 다른 span(부모)을 가리킨다."""
    return _hashed("event-ref", envelope.tenant_id, envelope.run_id, span_id or envelope.span_id)


def operation_ref(envelope: ObservabilityEnvelope) -> str:
    """run 하나(=추적 목적지를 고정하는 단위)를 가리키는 불투명 ref.

    retry, child, resume 에서 같은 값이다. 목적지 pin 과 sink 선택은 이 값을 키로 쓴다.
    """
    return _hashed("op-ref", envelope.tenant_id, envelope.run_id)


def execution_binding_ref(envelope: ObservabilityEnvelope) -> str:
    """run 이 시작할 때 얼린 실행 버전 묶음의 ref. 같은 run 의 모든 span 에서 같다."""
    return _hashed(
        "exec-binding",
        envelope.graph_version,
        envelope.prompt_version,
        envelope.agent_version,
        envelope.tool_registry_version,
        envelope.model_policy_version,
        envelope.policy_snapshot_hash,
    )


def projection_source_from_envelope(
    envelope: ObservabilityEnvelope,
    *,
    usage: Mapping[str, Any] | None = None,
    termination_reason: str | None = None,
) -> dict[str, Any]:
    """봉투 하나를 `project_trace_event` 의 출처 이벤트로 옮긴다.

    금액, `actor_id`, `actor_role`, 원문은 싣지 않습니다.
    비용은 `usage_refs` 의 `cost_ref` 한 개로만 잇습니다.

    `usage` 는 원장이 청구한 사용량(`model.turn` 의 `ModelUsage`)이며 토큰 수 두 개만 옮깁니다.
    `termination_reason` 은 닫힌 token 모양일 때만 metadata 로 옮기고, 아니면 버립니다.
    """
    metadata: dict[str, str] = {
        name: str(getattr(envelope, name))
        for name in _TOKEN_FIELDS
        if getattr(envelope, name) is not None
    }
    for name in _REF_FIELDS:
        value = getattr(envelope, name)
        if value is not None:
            metadata[name] = value
    outputs = {"payload": envelope.payload_ref} if envelope.payload_ref else {}
    source: dict[str, Any] = {
        "source_event_ref": event_ref(envelope),
        "execution_binding_ref": execution_binding_ref(envelope),
        "trace_ref": trace_ref(envelope),
        "name": envelope.event_name,
        "run_type": _run_type(envelope.event_name),
        "metadata": metadata,
        "inputs": {},
        "outputs": outputs,
        "started_at": envelope.started_at,
        "ended_at": envelope.ended_at,
        "usage_refs": [envelope.cost_ref] if envelope.cost_ref else [],
    }
    counts = _usage_counts(usage)
    if counts:
        source["usage_counts"] = counts
    if termination_reason is not None and _TERMINATION_PATTERN.fullmatch(termination_reason):
        metadata["termination_reason"] = termination_reason
    if envelope.parent_span_id is not None:
        source["parent_event_ref"] = event_ref(envelope, envelope.parent_span_id)
    error_code = _ERROR_EVENTS.get(envelope.event_name)
    if error_code is not None:
        source["error_code"] = error_code
    return source


def _usage_counts(usage: Mapping[str, Any] | None) -> dict[str, int]:
    if usage is None:
        return {}
    counts: dict[str, int] = {}
    for name, field in (("input", "input_tokens"), ("output", "output_tokens")):
        value = usage.get(field)
        if type(value) is int and value >= 0:
            counts[name] = value
    return counts


def _run_type(event_name: str) -> str:
    if event_name in _LLM_EVENTS:
        return "llm"
    if event_name in _TOOL_EVENTS:
        return "tool"
    return "chain"
