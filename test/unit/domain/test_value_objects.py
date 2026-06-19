"""TenantId/StoreId/Role/MutabilityTier/AutonomyLevel VO 유효성·불변성

PLAN: PLAN_01 Phase 1 · SPEC §2.2
수용 기준:
  - TenantId/StoreId는 UUID 형식 검증, 잘못된 값은 InvalidValue
  - Role/MutabilityTier/AutonomyLevel 열거 멤버십
  - VO는 frozen(불변) + 값 동등성
"""
import dataclasses

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects import (
    AutonomyLevel,
    MutabilityTier,
    Role,
    StoreId,
    TenantId,
)

_VALID_UUID = "11111111-1111-1111-1111-111111111111"
_VALID_UUID_2 = "22222222-2222-2222-2222-222222222222"


# ─────────────── 식별자 VO ───────────────
def test_tenant_id_valid_uuid_and_value_equality():
    a = TenantId(_VALID_UUID)
    b = TenantId(_VALID_UUID)
    assert a == b                       # 값 동등성
    assert a.value == _VALID_UUID
    assert TenantId(_VALID_UUID) != TenantId(_VALID_UUID_2)


def test_store_id_valid_uuid():
    assert StoreId(_VALID_UUID).value == _VALID_UUID


@pytest.mark.parametrize("bad", ["", "not-a-uuid", "123", "11111111-1111-1111-1111"])
def test_identifiers_reject_non_uuid(bad):
    with pytest.raises(InvalidValue):
        TenantId(bad)
    with pytest.raises(InvalidValue):
        StoreId(bad)


def test_identifiers_are_frozen():
    tid = TenantId(_VALID_UUID)
    with pytest.raises(dataclasses.FrozenInstanceError):
        tid.value = _VALID_UUID_2  # type: ignore[misc]


# ─────────────── 열거 VO ───────────────
def test_role_enum_members():
    assert {r.value for r in Role} == {"platform", "tenant", "store_mgr", "staff", "agent"}
    assert Role("staff") is Role.STAFF
    assert Role.PLATFORM == "platform"   # StrEnum 동치


def test_unknown_role_value_raises():
    with pytest.raises(ValueError):
        Role("superadmin")


def test_mutability_tier_members():
    assert {t.value for t in MutabilityTier} == {"T0", "T1", "T2", "T3"}


def test_autonomy_level_members_ordered():
    assert [lvl.value for lvl in AutonomyLevel] == ["L0", "L1", "L2", "L3", "L4"]
