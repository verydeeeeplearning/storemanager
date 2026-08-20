"""자동 종결 판별식 — *"사람 판단 없이 시스템이 끝낸 일"* (PLAN_53 Phase 2).

## 왜 도메인에 두나

이 정의는 `/today` 하단 "자동 종결" 구획이 말하는 숫자의 의미 그 자체다
(`41_기능별_화면_매핑_F01-F10.md:86` — *"L4 제한적 자동 · 자동 종결 로그를 브리핑 하단에
투명하게 노출"*). SQL `WHERE` 절이나 집계 루프에 조건을 흩뿌리면 정의가 어디 있는지 알 수
없고, 바뀔 때 무엇을 고쳐야 하는지도 알 수 없다.

## 확정된 정의 (2026-08-20 사용자 결정)

- **상태**: `resolved` **만**.
  화면 문구가 *"시스템이 **끝낸** 일"* 이다 — 취소는 "끝낸 것"보다 "안 한 것"에 가깝다.
- **사람 관여**: 승인 요청·주목 요구·행동 요구가 **모두 없음**.
  하나라도 있었다면 사람이 개입할 기회가 있었다.

🔒 **틀린 숫자를 자신 있게 보여 주는 것은 값이 없는 것보다 나쁘다.** L4 투명 노출의 목적이
신뢰인데, 잘못 센 숫자는 그 신뢰를 깎는다. 그래서 경계 하나하나를 여기서 못박는다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import (
    CaseFreshness,
    CaseLifecycle,
    CaseSeverity,
    ManagerCase,
    ManagerCaseKind,
    NextUserAction,
    is_auto_closed,
    open_manager_case,
)
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)

TENANT_ID = "11111111-1111-4111-8111-111111111111"
STORE_ID = "33333333-3333-4333-8333-333333333333"
CASE_ID = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 8, 20, 9, tzinfo=UTC)


def _case(**overrides: object) -> ManagerCase:
    values: dict[str, object] = {
        "case_id": CASE_ID,
        "tenant_id": TENANT_ID,
        "store_id": STORE_ID,
        "kind": ManagerCaseKind.TASK,
        "feature_id": "F02",
        "primary_capability_id": "exe01",
        "contributing_capability_refs": (),
        "source_type": "domain_event",
        "source_ref": "event:opening-check-1",
        "source_fingerprint": "a" * 64,
        "goal_ref": "policy:opening/v1",
        "title": "오픈 체크리스트 확인",
        "severity": CaseSeverity.NORMAL,
        "user_attention": UserAttention.NONE,
        "next_user_action": None,
        "owner_kind": CaseOwnerKind.AGENT,
        "owner_ref": "service:manager-case",
        "due_at": NOW + timedelta(hours=1),
        "next_check_at": NOW + timedelta(minutes=15),
        "confidence": 0.9,
        "confidence_basis": "opening checklist sensor",
        "freshness": CaseFreshness(
            observed_at=NOW,
            source_watermark="watermark:opening-1",
            stale_after=NOW + timedelta(minutes=30),
        ),
        "delivery_evidence_level": DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        "data_source_mode": DataSourceMode.LIVE,
        "effect_capability": EffectCapability.INTERNAL_WRITE,
        "canonical_refs": ("manual-session:session-1",),
        "run_refs": (),
        "approval_refs": (),
        "outbox_refs": (),
        "receipt_refs": (),
        "evidence_refs": ("evidence:photo-1",),
        "opened_at": NOW,
        "event_id": "66666666-6666-4666-8666-666666666666",
        "idempotency_key": "case-open:event-1",
        "actor_type": "agent",
        "actor_ref": "service:manager-case",
    }
    values.update(overrides)
    return open_manager_case(**values).case


def _resolved(**overrides: object) -> ManagerCase:
    """엔티티 불변식을 지키며 종결 상태로 만든다 (`resolved` 는 `resolved_at` 을 요구한다)."""
    return replace(
        _case(**overrides),
        lifecycle=CaseLifecycle.RESOLVED,
        resolved_at=NOW + timedelta(minutes=30),
    )


def test_nobody_was_asked_so_it_is_auto_closed() -> None:
    """승인도·주목도·행동도 요구하지 않고 끝났다 → 자동 종결."""
    assert is_auto_closed(_resolved()) is True


def test_an_approval_was_requested_so_it_is_not_auto_closed() -> None:
    """🔒 승인을 물었다면 사람이 개입할 기회가 있었다 — 자동이 아니다.

    승인 뒤 종결된 건까지 "사람 판단 없이 끝났다" 로 세면 그 숫자는 **거짓**이 된다.
    """
    assert is_auto_closed(_resolved(approval_refs=("approval:done-1",))) is False


@pytest.mark.parametrize(
    "attention",
    [UserAttention.DIGEST, UserAttention.DECISION, UserAttention.IMMEDIATE],
)
def test_attention_was_requested_so_it_is_not_auto_closed(attention: UserAttention) -> None:
    """주목을 요구했다면 점주가 볼 기회가 있었다 — `none` 만 자동이다."""
    assert (
        is_auto_closed(_resolved(user_attention=attention, severity=CaseSeverity.ATTENTION))
        is False
    )


def test_a_user_action_was_requested_so_it_is_not_auto_closed() -> None:
    """행동을 요구했다면 자동이 아니다."""
    case = _resolved(
        user_attention=UserAttention.DECISION,
        severity=CaseSeverity.ATTENTION,
        next_user_action=NextUserAction(
            kind=NextActionKind.REVIEW,
            label="확인",
            choices=(),
            required_role="owner",
            risk_tier=ActionRiskTier.R1,
            approval_contract=ApprovalContract.A0,
            preview_hash=None,
            expires_at=None,
            inaction_behavior="만료되면 그대로 종결된다",
        ),
    )
    assert is_auto_closed(case) is False


@pytest.mark.parametrize(
    "lifecycle",
    [
        CaseLifecycle.DETECTED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
        CaseLifecycle.CANCELLED,
        CaseLifecycle.FAILED,
    ],
)
def test_only_resolved_counts(lifecycle: CaseLifecycle) -> None:
    """🔒 `cancelled` 는 **제외**한다 (2026-08-20 결정).

    화면은 *"시스템이 **끝낸** 일"* 이라고 말한다. 취소를 섞으면 점주가 *"뭔가 처리됐구나"*
    로 읽는데, 취소는 처리한 것이 아니다.
    """
    assert is_auto_closed(replace(_case(), lifecycle=lifecycle)) is False


def test_the_predicate_does_not_look_at_severity() -> None:
    """심각도는 판별 기준이 아니다 — *사람에게 물었는가* 만 본다.

    심각한 사건이 조용히 자동 종결됐다면 그것이야말로 **가장 드러나야 할 일**이다.
    심각도로 거르면 정확히 그 경우가 숫자에서 사라진다.
    """
    assert is_auto_closed(_resolved(severity=CaseSeverity.URGENT)) is True
