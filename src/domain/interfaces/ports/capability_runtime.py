"""capability 실행 경계 DTO.

PLAN: PLAN_27 runtime orchestration contract · PLAN_44 Phase 3

`DecideResult`는 종전에 `application/capability_tick.py`에 있었으나, **존치**
`infrastructure/runtime/schedule_approval.py`가 이 타입으로 결과를 만든다. 에이전트 층이
교체돼도 이 경계는 남아야 하므로 포트로 옮긴다 — 경계는 DTO로 교차한다(Clean Arch).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports.model_gateway import ModelResult
from src.domain.interfaces.ports.runtime_control import TerminationReason
from src.domain.interfaces.ports.tool_execution import ToolCallEnvelope, ToolDecision


@dataclass(frozen=True)
class DecideResult:
    """decide 산출 — 모델 결정 + 게이트 결정 + 종료사유(act 분기 입력)."""

    model_result: ModelResult | None
    termination_reason: TerminationReason
    blocked: bool = False
    tool_call: ToolCallEnvelope | None = None
    tool_decision: ToolDecision | None = None
