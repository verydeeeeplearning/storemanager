"""공통 타입 별칭 — 포트 계약이 공유하는 자리표시자·injection policy 어휘.

PLAN_38 F-K · PLAN_28 §7.
"""

from __future__ import annotations

from typing import Any, Literal

# 도메인 타입 자리표시자 — 실제 엔티티/VO가 아직 없는 것만 Any(PLAN_38 F-K로 3종 실타입화).
Row = dict[str, Any]
Diff = dict[str, Any]
PendingWriteId = str
ApprovalRequestId = str
CommitResult = Any
OKFRef = Any
OKFConcept = Any
UserRef = Any
Payload = Any

# PLAN_28 §7: injection policy는 port 경계에서 typed enum이어야 한다.
# "Prompt text cannot change policy; only typed context admission can." (PLAN_31 T0-1)
InjectionPolicy = Literal["allow", "sanitize", "quarantine", "block"]
