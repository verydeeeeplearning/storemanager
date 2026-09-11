"""IAM-03: keep the approved organization and invitation scope partition explicit.

These are cheap contract sensors.  The PostgreSQL/API behavior is exercised by
the IAM integration tests; this file catches a role or request-schema drift at
collection time before it can be hidden by a fixture that happens to use only
one store.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import get_args

import pytest
from pydantic import ValidationError
from src.application.use_cases.product_actions import ProductRole
from src.domain.entities.staff_invitation import INVITABLE_ROLES
from src.infrastructure.api.authz import TENANT_WIDE_ROLES_DEFAULT, is_tenant_wide
from src.infrastructure.api.control_plane import ChangeMemberRoleBody

pytestmark = pytest.mark.security


@dataclass(frozen=True)
class _Identity:
    tenant_id: str = "tenant-a"
    actor_id: str = "actor-a"
    role: str = "owner"


def test_the_product_role_partition_has_no_implicit_group_or_transfer_role() -> None:
    """D66-01: Group/brand transfer requires a separately approved contract."""

    assert set(get_args(ProductRole)) == {
        "owner",
        "hq_admin",
        "store_manager",
        "staff",
        "auditor",
    }
    assert TENANT_WIDE_ROLES_DEFAULT == frozenset({"owner", "hq_admin"})
    assert INVITABLE_ROLES == frozenset({"staff", "store_manager"})
    assert not TENANT_WIDE_ROLES_DEFAULT & {"group_admin", "brand_admin", "store_owner"}


@pytest.mark.parametrize(
    ("role", "tenant_wide"),
    [
        ("owner", True),
        ("hq_admin", True),
        ("store_manager", False),
        ("staff", False),
        ("auditor", False),
    ],
)
def test_each_product_role_has_one_fixed_scope_partition(role: str, tenant_wide: bool) -> None:
    assert is_tenant_wide(_Identity(role=role)) is tenant_wide


@pytest.mark.parametrize(
    "payload",
    [
        {"expectedRole": "staff", "role": "group_admin", "reason": "scope test"},
        {"expectedRole": "staff", "role": "brand_admin", "reason": "scope test"},
        {
            "expectedRole": "staff",
            "role": "staff",
            "reason": "scope test",
            "brandId": "brand-transfer",
        },
        {
            "expectedRole": "staff",
            "role": "staff",
            "reason": "scope test",
            "groupId": "group-transfer",
        },
        {
            "expectedRole": "staff",
            "role": "staff",
            "reason": "scope test",
            "transferToTenantId": "tenant-b",
        },
    ],
)
def test_role_change_cannot_smuggle_a_group_brand_or_tenant_transfer(payload) -> None:
    with pytest.raises(ValidationError):
        ChangeMemberRoleBody.model_validate(payload)
