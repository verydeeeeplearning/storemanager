"""구조화 출력 계약 — ManualCheckEvalResult (PLAN_03 §1 · PLAN_31 T3-F5).

subagent → parent 반환은 자유텍스트 금지. 이 frozen dataclass가 유일한 판정 반환 계약이며
`finalize_projection`이 이것만 소비한다(dict/str 입력 시 TypeError로 거부). 외부 무의존.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.value_objects.manual_eval import ItemResult


@dataclass(frozen=True)
class ManualCheckEvalResult:
    check_id: str
    status: Literal["PASS", "FAIL", "INVALID"]
    confidence: float
    checklist_results: tuple[ItemResult, ...]
    grader_rounds: int = 1
    escalated: bool = False
