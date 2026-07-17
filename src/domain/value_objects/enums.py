"""열거 VO — Role / MutabilityTier / AutonomyLevel. PLAN_01 Phase 1 · SPEC §5.

용어 분리(SPEC §5.3): MutabilityTier(T0~T3)·AutonomyLevel(L0~L4)·ActionRiskTier(R0~R4)는
서로 다른 축이다. ActionRiskTier는 런타임 계약이라 ports 패키지에 산다.
"""

from __future__ import annotations

from enum import StrEnum

from ..errors import InvalidValue


class Role(StrEnum):
    """RBAC 주체 (SPEC §5.4). agent는 staging까지만(△)."""

    PLATFORM = "platform"
    TENANT = "tenant"
    STORE_MGR = "store_mgr"
    STAFF = "staff"
    AGENT = "agent"


class MutabilityTier(StrEnum):
    """변경 가능성 등급 (SPEC §5.3). T0=룰엔진/결제/RBAC(에이전트 불가)."""

    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"


class AutonomyLevel(StrEnum):
    """자율성 사다리 L0(관찰)~L4(오토파일럿) (SPEC §5.3·기획서 §8)."""

    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


def coerce_role(value: Role | str) -> Role:
    try:
        return Role(value)
    except ValueError as exc:
        raise InvalidValue(f"알 수 없는 Role: {value!r}") from exc


def coerce_autonomy_level(value: AutonomyLevel | str) -> AutonomyLevel:
    try:
        return AutonomyLevel(value)
    except ValueError as exc:
        raise InvalidValue(f"알 수 없는 AutonomyLevel: {value!r}") from exc
