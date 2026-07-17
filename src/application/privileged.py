"""R3/R4 privileged action 안전장치 게이트 — application 정책 (PLAN_01 Phase 5 · PLAN_26).

R3/R4(외부 비가역 효과: 정부 제출·카카오 발송 등)는 dry-run·approval·audit·idempotency·
compensation을 모두 갖추지 않으면 실행 거부한다(fail-closed). R0~R2는 비특권이라 통과.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ActionRiskTier

_PRIVILEGED_TIERS = frozenset({ActionRiskTier.R3, ActionRiskTier.R4})


class PrivilegedActionDenied(PermissionDenied):
    """R3/R4 action이 필수 안전장치를 결여 — 실행 거부."""


@dataclass(frozen=True)
class PrivilegedActionRequest:
    tier: ActionRiskTier
    idempotency_key: str
    has_dry_run: bool
    approval_request_id: str | None
    audit_ref: str | None
    compensation_ref: str | None


def authorize_privileged_action(req: PrivilegedActionRequest) -> None:
    """R3/R4는 모든 안전장치를 요구. 누락 시 PrivilegedActionDenied(어떤 항목이 빠졌는지 명시)."""
    if req.tier not in _PRIVILEGED_TIERS:
        return
    missing: list[str] = []
    if not req.idempotency_key:
        missing.append("idempotency")
    if not req.has_dry_run:
        missing.append("dry_run")
    if not req.approval_request_id:
        missing.append("approval")
    if not req.audit_ref:
        missing.append("audit")
    if not req.compensation_ref:
        missing.append("compensation")
    if missing:
        raise PrivilegedActionDenied(
            f"{req.tier.value} action은 안전장치 필요 — 누락: {', '.join(missing)}"
        )
