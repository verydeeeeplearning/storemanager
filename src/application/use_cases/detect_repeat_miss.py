"""Learn 루프 — 반복 미이행 감지 → skill 개선 제안 (PLAN_03 Phase 5 · SPEC §6.2).

telemetry(`ManualCheckEvaluatedEvent`)에서 반복 미이행을 감지하면 직접 쓰기 대신 **제안**
(propose→admin 승인, 진단 §E-6)을 만든다. 자율 개선이 아니라 사람 승인 경로. 포트/도메인 의존.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from src.domain.events.manual_check_evaluated import ManualCheckEvaluatedEvent

# 개선 제안 staging seam — 제안 dict → PendingWriteId (직접 쓰기 금지).
ProposeSkill = Callable[[dict[str, Any]], str]
RepeatMissHook = Callable[[ManualCheckEvaluatedEvent], None]

_REPEAT_MISS_THRESHOLD = 3


def emit_manual_check_evaluated(
    event: ManualCheckEvaluatedEvent,
    *,
    telemetry_sink: Callable[[ManualCheckEvaluatedEvent], None],
    on_repeat_miss: RepeatMissHook | None = None,
) -> None:
    """판정 telemetry를 sink에 기록. is_repeat_miss면 Learn 훅을 호출한다."""
    telemetry_sink(event)
    if event.is_repeat_miss and on_repeat_miss is not None:
        on_repeat_miss(event)


def detect_repeat_miss(
    *,
    events: Sequence[ManualCheckEvaluatedEvent],
    store_id: str,
    manual_id: str,
    propose: ProposeSkill,
    threshold: int = _REPEAT_MISS_THRESHOLD,
) -> str | None:
    """미이행(FAIL/INVALID)이 임계 이상이면 '사전 알림' skill 개선을 제안(staging). 아니면 None."""
    misses = sum(1 for e in events if e.status in ("FAIL", "INVALID"))
    if misses < threshold:
        return None
    return propose(
        {
            "kind": "skill_improvement",
            "store_id": store_id,
            "manual_id": manual_id,
            "suggestion": "마감 30분 전 사전 알림",
            "evidence_miss_count": misses,
        }
    )
