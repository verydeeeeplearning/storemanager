from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.customer_cases import intake_review_issue
from src.domain.entities.customer_case import (
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerInteraction,
    InteractionDirection,
    has_exact_case_correlation,
    open_customer_case,
    transition_customer_case,
)
from src.domain.entities.phase2_growth import Review
from src.domain.errors import CrossTenantAccess
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity

TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "22222222-2222-4222-8222-222222222222"
STORE = "33333333-3333-4333-8333-333333333333"
OTHER_STORE = "44444444-4444-4444-8444-444444444444"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _case(case_id: str, tenant_id: str = TENANT, store_id: str = STORE):
    return open_customer_case(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=CustomerCaseType.INQUIRY,
        customer_subject_ref="customer:masked-1",
        order_or_reservation_refs=("order:shared",),
        source_refs=(f"inquiry:{case_id}",),
        channel_refs=("signed-web",),
        severity=CaseSeverity.NORMAL,
        sensitivity=CustomerCaseSensitivity.NORMAL,
        sla_due_at=NOW + timedelta(hours=4),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
        intake_interaction=CustomerInteraction(
            f"interaction:{case_id}",
            InteractionDirection.INBOUND,
            "signed-web",
            NOW,
            f"redacted:{case_id}",
            f"inquiry:{case_id}",
        ),
        opened_at=NOW,
    )


@pytest.mark.security
def test_review_intake_rejects_authenticated_scope_mismatch():
    review = Review(OTHER_TENANT, OTHER_STORE, "review-1", "google", 1, "민감 원문")
    with pytest.raises(CrossTenantAccess):
        intake_review_issue(
            case_id="55555555-5555-4555-8555-555555555555",
            tenant_id=TENANT,
            store_id=STORE,
            review=review,
            interaction_ref="interaction:review-1",
            redacted_body_ref="redacted:review-1",
            occurred_at=NOW,
            sla_due_at=NOW + timedelta(hours=4),
            owner_kind=CaseOwnerKind.STORE_MANAGER,
            owner_ref="actor:manager-1",
        )


@pytest.mark.security
def test_case_transition_rejects_cross_store_even_with_correct_tenant():
    with pytest.raises(CrossTenantAccess):
        transition_customer_case(
            _case("55555555-5555-4555-8555-555555555555"),
            expected_tenant_id=TENANT,
            expected_store_id=OTHER_STORE,
            target=CustomerCaseState.TRIAGED,
            occurred_at=NOW + timedelta(minutes=1),
        )


@pytest.mark.security
def test_exact_correlation_cannot_compare_cross_tenant_customer_data():
    left = _case("55555555-5555-4555-8555-555555555555")
    right = _case(
        "66666666-6666-4666-8666-666666666666",
        tenant_id=OTHER_TENANT,
        store_id=OTHER_STORE,
    )
    with pytest.raises(CrossTenantAccess):
        has_exact_case_correlation(
            left,
            right,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
        )


@pytest.mark.security
def test_customer_case_safe_projection_does_not_retain_raw_review_text():
    raw_text = "카드번호 4111111111111111"
    review = Review(TENANT, STORE, "review-1", "google", 1, raw_text)
    case = intake_review_issue(
        case_id="55555555-5555-4555-8555-555555555555",
        tenant_id=TENANT,
        store_id=STORE,
        review=review,
        interaction_ref="interaction:review-1",
        redacted_body_ref="redacted:review-1",
        occurred_at=NOW,
        sla_due_at=NOW + timedelta(hours=4),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
    )
    assert raw_text not in repr(case)
    assert case.interactions[0].redacted_body_ref == "redacted:review-1"
