from dataclasses import replace
from datetime import UTC, datetime, timedelta

from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.attention_policy import (
    AttentionCandidate,
    ImpactScope,
    evaluate_attention,
    rank_attention,
)
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import CaseSeverity, UserAttention

NOW = datetime(2026, 7, 14, 2, tzinfo=UTC)


def candidate(case_id: str, **changes: object) -> AttentionCandidate:
    base = AttentionCandidate(
        case_id=case_id,
        user_attention=UserAttention.DECISION,
        severity=CaseSeverity.ATTENTION,
        impact_scopes=(ImpactScope.OPERATION,),
        blocked_downstream_count=0,
        due_at=NOW + timedelta(hours=2),
        next_check_at=None,
        source_stale=False,
        root_cause_ref=f"root:{case_id}",
        required_action_ref="review",
    )
    return replace(base, **changes)


def test_attention_ranking_uses_impact_blockers_deadline_and_stable_id() -> None:
    ranked = rank_attention(
        (
            candidate("operation", due_at=NOW + timedelta(minutes=5)),
            candidate("later", due_at=NOW + timedelta(hours=3)),
            candidate(
                "safety",
                impact_scopes=(ImpactScope.SAFETY,),
                blocked_downstream_count=2,
                due_at=NOW + timedelta(hours=1),
            ),
            candidate(
                "blocked",
                blocked_downstream_count=3,
                due_at=NOW + timedelta(hours=1),
            ),
            candidate(
                "urgent",
                severity=CaseSeverity.URGENT,
                user_attention=UserAttention.IMMEDIATE,
            ),
        ),
        now=NOW,
    )

    assert [item.candidate.case_id for item in ranked] == [
        "urgent",
        "safety",
        "blocked",
        "operation",
        "later",
    ]


def test_redundant_root_action_and_reminder_cadence_are_suppressed() -> None:
    ranked = rank_attention(
        (
            candidate("best", root_cause_ref="same-root", blocked_downstream_count=2),
            candidate("duplicate", root_cause_ref="same-root"),
            candidate(
                "held",
                previous_reminder_count=1,
                remind_after=NOW + timedelta(hours=1),
            ),
        ),
        now=NOW,
    )

    assert [item.candidate.case_id for item in ranked] == ["best"]


def test_stale_a1_is_blocked_and_demoted_but_safety_and_r4_stay_visible() -> None:
    stale = candidate(
        "stale",
        source_stale=True,
        approval_contract=ApprovalContract.A1,
        action_risk_tier=ActionRiskTier.R3,
        action_expires_at=NOW + timedelta(hours=1),
    )
    ordinary = evaluate_attention(stale, now=NOW)
    safety = evaluate_attention(
        replace(stale, case_id="safety", impact_scopes=(ImpactScope.SAFETY,)),
        now=NOW,
    )
    r4 = evaluate_attention(
        replace(stale, case_id="r4", action_risk_tier=ActionRiskTier.R4),
        now=NOW,
    )

    assert ordinary.executable_action_allowed is False
    assert ordinary.data_refresh_required is True
    assert ordinary.effective_attention is UserAttention.DIGEST
    assert safety.effective_attention is UserAttention.DECISION
    assert r4.effective_attention is UserAttention.DECISION


def test_expired_a2_is_never_executable_even_with_fresh_source() -> None:
    decision = evaluate_attention(
        candidate(
            "expired",
            approval_contract=ApprovalContract.A2,
            action_risk_tier=ActionRiskTier.R4,
            action_expires_at=NOW,
        ),
        now=NOW,
    )

    assert decision.executable_action_allowed is False
    assert decision.data_refresh_required is True
