"""telemetry 이벤트 — manual_check.evaluated (PLAN_03 Phase 5 · PLAN_31 T12-F9).

5개 필드 모두 NOT NULL, status는 3종 Literal, event 이름 고정. Literal/타입 위반은 런타임
검증으로 거부(ValueError/TypeError) — dataclass만으로는 Literal을 강제하지 못하므로 __post_init__.
`evaluate_manual_check` 완료 시 emit하고 ObservabilityEnvelope와 같은 run_id에 결박한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

_EVENT_NAME = "manual_check.evaluated"
_VALID_STATUS = ("PASS", "FAIL", "INVALID")


@dataclass(frozen=True)
class ManualCheckEvaluatedEvent:
    event: Literal["manual_check.evaluated"]
    run_id: str
    tenant_id: str
    status: Literal["PASS", "FAIL", "INVALID"]
    confidence: float
    is_repeat_miss: bool

    def __post_init__(self) -> None:
        if self.event != _EVENT_NAME:
            raise ValueError(f"event는 {_EVENT_NAME!r}여야 함 (받음: {self.event!r})")
        if self.status not in _VALID_STATUS:
            raise ValueError(f"status는 {_VALID_STATUS} 중 하나여야 함 (받음: {self.status!r})")
        # bool은 int subclass라 명시 제외(타입 오염 방지).
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, int | float):
            raise TypeError("confidence는 float여야 함")
        if not isinstance(self.is_repeat_miss, bool):
            raise TypeError("is_repeat_miss는 bool여야 함")
