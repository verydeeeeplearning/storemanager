"""도메인 Value Objects — PLAN_01 Phase 1 · SPEC §2·§5."""

from __future__ import annotations

from .enums import (
    AutonomyLevel,
    MutabilityTier,
    Role,
    coerce_autonomy_level,
    coerce_role,
)
from .identifiers import StoreId, TenantId
from .write_path import (
    WRITE_PATH_TRANSITIONS,
    WriteState,
    can_transition,
    transition,
)

__all__ = [
    "TenantId",
    "StoreId",
    "Role",
    "MutabilityTier",
    "AutonomyLevel",
    "coerce_role",
    "coerce_autonomy_level",
    "WriteState",
    "WRITE_PATH_TRANSITIONS",
    "can_transition",
    "transition",
]
