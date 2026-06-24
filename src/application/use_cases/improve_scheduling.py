"""Learn 루프 — 스케줄 telemetry → 규칙 개선 제안 + PEO-01 eval 차원 (Phase 5).

PLAN_05 PEO-01 Phase 5 · SPEC §8.2 · PLAN_31 T8-F7·T12-F9.

- telemetry(작성시간 절감·미충족·위반0)를 집계해 **스케줄 규칙 개선을 제안**한다
  (propose→admin 승인, 직접 쓰기 0). **근로기준법은 개선 대상이 아니다**(법은 고정;
  조정 대상은 인력 수요·선호 가중치 등 스케줄 휴리스틱뿐).
- PEO-01 전용 eval 차원 `rule_constraint_satisfied`는 **binary**(PASS/FAIL), 근로기준법
  위반이 1건이라도 있으면 **즉시 FAIL**(점수 평균 불가, 단락 실패). code-based cheap_grader.
- telemetry 이벤트는 최소 필드 스키마를 따르고 `tenant_id·run_id·policy_snapshot_hash`는
  NOT NULL 계약.

도메인·application use case에만 의존(Clean Arch). LLM 자동 commit 없음(propose-only).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from src.application.use_cases.generate_schedule import ScheduleDraft
from src.domain.errors import InvalidValue

# 개선 제안 staging seam — 제안 dict → PendingWriteId (직접 쓰기 금지).
ProposeSkill = Callable[[Mapping[str, Any]], str]

# 충분 표본 + 미충족 비율 임계(이상이면 규칙 개선 제안).
MIN_SAMPLES = 3
UNFILLED_RATE_THRESHOLD = 0.5

# telemetry NOT NULL 계약 필드(PLAN_31 T12-F9).
_NOT_NULL = ("tenant_id", "run_id", "policy_snapshot_hash")


@dataclass(frozen=True)
class SchedulingTelemetry:
    """스케줄 작성 1건 telemetry — Learn 입력(작성시간·미충족·위반)."""

    tenant_id: str
    run_id: str
    policy_snapshot_hash: str
    draft_generation_ms: int
    constraint_violations_found: int
    staff_preference_weight_applied: bool
    unfilled_slots: int = 0
    demand_slots: int = 0


def rule_constraint_satisfied_grade(draft: ScheduleDraft) -> Literal["PASS", "FAIL"]:
    """PEO-01 전용 eval 차원(cheap_grader, code-based). 위반 1건이라도 있으면 즉시 FAIL.

    binary 전용 — 연속 점수/산술평균 금지. 이 차원이 FAIL이면 나머지 항목과 무관하게
    해당 eval run은 실패(단락). PLAN_31 T8-F7.
    """
    return "FAIL" if draft.violations else "PASS"


def _require_not_null(event: dict[str, Any]) -> dict[str, Any]:
    for key in _NOT_NULL:
        if not event.get(key):
            raise InvalidValue(f"telemetry NOT NULL 위반: {key}")
    return event


def schedule_draft_event(
    *,
    draft: ScheduleDraft,
    tenant_id: str,
    run_id: str,
    policy_snapshot_hash: str,
    draft_generation_ms: int,
) -> dict[str, Any]:
    """`schedule_draft_generated` telemetry 이벤트(최소 필드 스키마, PLAN_31 T12-F9)."""
    return _require_not_null(
        {
            "event_type": "schedule_draft_generated",
            "tenant_id": tenant_id,
            "run_id": run_id,
            "policy_snapshot_hash": policy_snapshot_hash,
            "draft_generation_ms": draft_generation_ms,
            "constraint_violations_found": len(draft.violations),
            "staff_preference_weight_applied": draft.weights_applied,
        }
    )


def _unfilled_rate(telemetry: Sequence[SchedulingTelemetry]) -> float:
    total_demand = sum(t.demand_slots for t in telemetry)
    total_unfilled = sum(t.unfilled_slots for t in telemetry)
    return total_unfilled / total_demand if total_demand else 0.0


def improve_scheduling(
    *,
    telemetry: Sequence[SchedulingTelemetry],
    propose: ProposeSkill,
    min_samples: int = MIN_SAMPLES,
    unfilled_threshold: float = UNFILLED_RATE_THRESHOLD,
) -> list[str]:
    """미충족 비율이 임계 이상이면 스케줄 규칙 개선을 제안(propose→approve).

    제안 대상은 스케줄 휴리스틱(인력 수요·선호 가중치)뿐 — 근로기준법은 고정이라 제안하지 않는다.
    LLM 자동 commit 금지: 이벤트는 approval_required=True로 staging만 한다.
    """
    if len(telemetry) < min_samples:
        return []
    if _unfilled_rate(telemetry) < unfilled_threshold:
        return []

    latest = telemetry[-1]
    event = _require_not_null(
        {
            "event_type": "rule_improvement_proposed",
            "tenant_id": latest.tenant_id,
            "run_id": latest.run_id,
            "policy_snapshot_hash": latest.policy_snapshot_hash,
            # 조정 대상은 스케줄 휴리스틱 — 근로기준법(고정)은 제외.
            "proposed_rule_ref": "scheduling:staffing_demand_or_preference_weight",
            "approval_required": True,
        }
    )
    return [propose(event)]
