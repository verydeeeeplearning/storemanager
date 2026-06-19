"""도메인 에러 — 외부 무의존(Clean Arch). PLAN_01 Phase 1 · SPEC §5.

페이크(test/fakes.py)와 동일한 의미의 canonical 도메인 예외.
실제 어댑터/유스케이스가 이 예외 계약에 의존한다.
"""
from __future__ import annotations


class DomainError(Exception):
    """모든 도메인 예외의 베이스."""


class InvalidValue(DomainError):
    """VO/엔티티 불변식 위반(잘못된 식별자·열거 값 등)."""


class IllegalTransition(DomainError):
    """write-path 불법 상태 전이 (SPEC §5.5)."""


class PermissionDenied(DomainError):
    """RBAC/role 위반 — 권한 없는 승인·커밋 시도 (SPEC §5.4)."""


class CrossTenantAccess(DomainError):
    """테넌트 격리 위반 (SPEC §7.2)."""


class SubagentPolicyError(PermissionDenied):
    """Subagent 격리 계약 위반 — leaf 권한 캡/write tool/allowlist 위반 (PLAN_01 P4)."""


class BudgetExhausted(DomainError):
    """run/subagent budget 소진 — 부모 한도를 넘는 child 사용량 등 (PLAN_01 P4)."""


class DriverError(DomainError):
    """외부 드라이버 장애 격리 — timeout/5xx/egress 위반/raw secret 등 (PLAN_02 · SPEC §14).

    capability는 이 예외를 catch해 graph를 멈추지 않고 degrade한다(stale 캐시 등).
    """


__all__ = [
    "DomainError",
    "InvalidValue",
    "IllegalTransition",
    "PermissionDenied",
    "CrossTenantAccess",
    "SubagentPolicyError",
    "BudgetExhausted",
    "DriverError",
]
