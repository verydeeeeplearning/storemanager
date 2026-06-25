"""스케줄 확정 + 공유 use case — 1-click 확정(L2/R3) → 직원 알림 (PLAN_05 PEO-01 Phase 4).

SPEC §8.2 · §5.4.

- 확정 권한은 **store_mgr+** (RBAC commit 게이트, server-side 강제). staff는 거부(PermissionDenied).
- 확정 전 안전장치(maker≠checker): **위반 있는 draft는 확정 불가** — 룰엔진 위반 0인 draft만 commit.
- 확정 시 Shift를 `shifts`에 commit(테넌트 스코프) → 직원 모바일웹으로 outbox notify(인앱).
- audit 기록(누가·언제·무엇을 확정).

도메인·포트·application 정책(rbac)에만 의존(Clean Arch). LLM 호출 없음.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from src.application.rbac import authorize_tool_for_role
from src.application.use_cases.generate_schedule import ScheduleDraft
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    DeliveryResult,
    NotifyPort,
    Row,
    StateRepository,
    TenantScope,
)
from src.domain.value_objects.enums import AutonomyLevel


@dataclass(frozen=True)
class ConfirmResult:
    """확정 결과 — commit된 교대 행 + 직원 알림 결과 + audit. autonomy L2(사람 확정)."""

    committed_shifts: tuple[Row, ...]
    notified: tuple[DeliveryResult, ...]
    audit: Row
    autonomy_level: AutonomyLevel


def confirm_schedule(
    *,
    actor: Any,
    draft: ScheduleDraft,
    repo: StateRepository,
    scope: TenantScope,
    notifier: NotifyPort,
    link: str,
    store_id: str,
) -> ConfirmResult:
    """draft를 확정(commit)하고 직원에게 공유. store_mgr+ 권한·위반 0 draft만 허용.

    shifts는 매장 소유(tenant_id, store_id 복합 FK)라 store_id가 필수다.
    """
    # 1) RBAC: 확정 = commit = store_mgr+ (L2/R3) server-side 강제. staff → PermissionDenied.
    authorize_tool_for_role(actor.role, "commit")

    # 2) 안전장치(maker≠checker): 위반·충돌이 있는 스케줄은 확정 불가(위반 0만 commit).
    if draft.violations or draft.conflicts:
        raise InvalidValue(
            f"위반 {len(draft.violations)}·충돌 {len(draft.conflicts)}건 스케줄 확정 불가"
        )

    # 3) Shift commit (테넌트 스코프, RLS).
    committed: list[Row] = []
    for shift in draft.shifts:
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": scope.tenant_id,
            "store_id": store_id,  # 매장 소유(복합 FK) — shifts.store_id NOT NULL
            "shift_id": shift.shift_id,
            "staff_id": shift.staff_id,
            "start_at": shift.start_at.isoformat(),
            "end_at": shift.end_at.isoformat(),
            "break_minutes": shift.break_minutes,
            "status": "committed",
        }
        committed.append(repo.insert("shifts", row, scope))

    # 4) 직원 모바일웹으로 outbox notify(인앱). 직원별 1회(결정적 순서).
    notified: list[DeliveryResult] = []
    for staff_id in sorted({shift.staff_id for shift in draft.shifts}):
        message = {
            "type": "schedule_confirmed",
            "staff_id": staff_id,
            "shift_count": sum(1 for s in draft.shifts if s.staff_id == staff_id),
            "link": link,
        }
        notified.append(notifier.send({"id": staff_id}, message, "app"))

    # 5) audit 기록(audit_log 스키마: actor_id·action·target·diff_ref, ts는 DB 기본값).
    audit_row: Row = {
        "id": str(uuid4()),
        "tenant_id": scope.tenant_id,
        "actor_id": actor.id,
        "action": "schedule_confirm",
        "target": "schedule",
        "diff_ref": f"shifts={len(committed)};autonomy={AutonomyLevel.L2.value}",
    }
    audit = repo.insert("audit_log", audit_row, scope)

    return ConfirmResult(
        committed_shifts=tuple(committed),
        notified=tuple(notified),
        audit=audit,
        autonomy_level=AutonomyLevel.L2,
    )
