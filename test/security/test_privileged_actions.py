"""R3/R4 privileged action 안전장치 — dry-run·approval·audit·idempotency·compensation.

PLAN: PLAN_01 P5 · PLAN_26 Tool 레지스트리 보강
GREEN: `authorize_privileged_action`이 안전장치 결여 시 fail-closed로 거부한다.
"""

from dataclasses import replace

import pytest
from src.application.privileged import (
    PrivilegedActionDenied,
    PrivilegedActionRequest,
    authorize_privileged_action,
)
from src.domain.interfaces.ports import ActionRiskTier

pytestmark = [pytest.mark.security]


def _ok(tier: ActionRiskTier = ActionRiskTier.R3) -> PrivilegedActionRequest:
    return PrivilegedActionRequest(
        tier=tier,
        idempotency_key="k",
        has_dry_run=True,
        approval_request_id="a",
        audit_ref="au",
        compensation_ref="c",
    )


def test_r3_r4_action_requires_dry_run_approval_audit_and_compensation():
    # 안전장치를 모두 갖춘 R3/R4 → 통과.
    authorize_privileged_action(_ok(ActionRiskTier.R3))
    authorize_privileged_action(_ok(ActionRiskTier.R4))

    # 각 안전장치를 하나씩 제거하면 거부.
    with pytest.raises(PrivilegedActionDenied):
        authorize_privileged_action(replace(_ok(), has_dry_run=False))
    with pytest.raises(PrivilegedActionDenied):
        authorize_privileged_action(replace(_ok(), approval_request_id=None))
    with pytest.raises(PrivilegedActionDenied):
        authorize_privileged_action(replace(_ok(), audit_ref=None))
    with pytest.raises(PrivilegedActionDenied):
        authorize_privileged_action(replace(_ok(), compensation_ref=None))

    # R1(비특권)은 안전장치 없이도 통과.
    authorize_privileged_action(
        PrivilegedActionRequest(
            tier=ActionRiskTier.R1,
            idempotency_key="",
            has_dry_run=False,
            approval_request_id=None,
            audit_ref=None,
            compensation_ref=None,
        )
    )


def test_privileged_action_without_idempotency_is_denied():
    with pytest.raises(PrivilegedActionDenied):
        authorize_privileged_action(replace(_ok(ActionRiskTier.R4), idempotency_key=""))
