from __future__ import annotations

import pytest
from src.application.use_cases.product_actions import (
    ProductAction,
    ProductIdentity,
    stage_product_action,
)
from src.domain.errors import PermissionDenied


def test_owner_action_is_staged_as_proposal_without_external_effect():
    rows: list[dict] = []
    result = stage_product_action(
        identity=ProductIdentity("tenant", "owner", "owner"),
        action=ProductAction("orders", "발주 승인", "order:1"),
        persist=lambda row: rows.append(row) or row,
    )
    assert result.status == "proposal_pending"
    assert result.risk_tier == "R3"
    assert rows[0]["tenant_id"] == "tenant"


def test_staff_cannot_open_owner_surface():
    with pytest.raises(PermissionDenied):
        stage_product_action(
            identity=ProductIdentity("tenant", "staff", "staff"),
            action=ProductAction("orders", "발주 승인", "order:1"),
            persist=lambda row: row,
        )


def test_auditor_is_read_only_and_cannot_stage_product_actions():
    with pytest.raises(PermissionDenied):
        stage_product_action(
            identity=ProductIdentity("tenant", "auditor", "auditor"),
            action=ProductAction("ops", "Rollback", "ops:1"),
            persist=lambda row: row,
        )


@pytest.mark.parametrize("action", ["지원금 제출", "세금 신고", "계약 체결", "자동 제출"])
def test_irreversible_legal_actions_are_never_available(action: str):
    with pytest.raises(PermissionDenied):
        stage_product_action(
            identity=ProductIdentity("tenant", "owner", "owner"),
            action=ProductAction("grants", action, "forbidden:1"),
            persist=lambda row: row,
        )
