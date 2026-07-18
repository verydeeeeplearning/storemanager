"""케이스 소유자 귀속 ↔ 역할 가드 어휘 패리티 센서 (진단 #21).

api가 케이스를 만들 때 `owner_kind`를 행위자 역할에서 파생하는데, 그 매핑은 관리자
역할 3종만 안다. 가드가 그보다 넓은 역할을 통과시키면 매핑이 터지거나(KeyError → 500)
조용히 잘못 귀속된다.

**이 센서가 없던 동안 실제 결함이 있었다**: `growth.campaign_opportunity`는
`_READ_ROLES`(auditor 포함)로 가드되는데 `_MANAGER_OWNER_KIND[identity.role]`은
auditor를 모른다 — 감사자가 캠페인 추천 분기에 닿으면 500이었다.

따라서 규칙은 "가드가 통과시키는 모든 역할은 소유자 판정이 가능해야 한다"이다.
"""

from __future__ import annotations

from typing import get_args

import pytest
from src.application.use_cases.product_actions import ProductRole
from src.domain.services.case_ownership import resolve_case_ownership
from src.domain.value_objects.manager import CaseOwnerKind

ALL_PRODUCT_ROLES = get_args(ProductRole)


class TestEveryProductRoleResolves:
    @pytest.mark.parametrize("role", ALL_PRODUCT_ROLES)
    def test_no_product_role_can_break_case_ownership(self, role: str) -> None:
        """제품 역할 어휘 전체가 판정 가능해야 한다 — 가드가 넓어져도 500이 나지 않는다."""
        ownership = resolve_case_ownership(role, actor_id="actor-1")
        assert isinstance(ownership.kind, CaseOwnerKind)
        assert ownership.ref

    def test_the_role_vocabulary_is_wider_than_the_managerial_mapping(self) -> None:
        """이 센서가 지키려는 간극이 실재함을 명시한다(staff·auditor)."""
        assert set(ALL_PRODUCT_ROLES) > {"owner", "hq_admin", "store_manager"}


class TestGuardVocabularyIsCovered:
    """각 api 모듈의 가드 어휘가 소유자 판정 범위 안에 있는지 직접 대조한다."""

    def test_growth_read_roles_are_all_resolvable(self) -> None:
        """회귀 고정: auditor가 캠페인 추천 분기에서 500을 내던 경로."""
        from src.infrastructure.api.growth import _READ_ROLES

        for role in _READ_ROLES:
            assert resolve_case_ownership(role, actor_id="actor-1").ref

    def test_auditor_never_becomes_the_owner_of_an_operational_case(self) -> None:
        """감사자는 읽기 전용 감독이다 — 운영 케이스의 주인이 되어선 안 된다."""
        ownership = resolve_case_ownership("auditor", actor_id="auditor-1")
        assert ownership.kind is CaseOwnerKind.STORE_MANAGER
        assert ownership.ref != "auditor-1"

    def test_staff_never_becomes_the_owner_of_an_operational_case(self) -> None:
        """직원 self 경로(결원 철회 등)가 만든 케이스도 주인은 점장이다."""
        ownership = resolve_case_ownership("staff", actor_id="staff-1")
        assert ownership.kind is CaseOwnerKind.STORE_MANAGER
        assert ownership.ref != "staff-1"
