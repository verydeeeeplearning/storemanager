from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.customer_cases import (
    attest_manual_case_response,
    close_customer_case,
    intake_manual_inquiry,
    intake_review_issue,
    prepare_review_reply_draft,
    record_customer_response,
    request_customer_case_facts,
    respond_to_customer_case_fact_request,
    triage_customer_case,
)
from src.domain.entities.customer_case import (
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerInteraction,
    CustomerResolution,
    CustomerResolutionCode,
    InteractionDirection,
    ManualPublishAttestation,
    ManualResponseKind,
    ProviderPublishReceipt,
    ProviderReceiptState,
    ResponseDraftVersion,
    customer_case_completion_evidence,
    has_exact_case_correlation,
    open_customer_case,
    record_provider_publish_receipt,
    resolve_customer_case,
    save_response_draft,
    transition_customer_case,
)
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.phase2_growth import BrandVoice, Review
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity

TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "22222222-2222-4222-8222-222222222222"
STORE = "33333333-3333-4333-8333-333333333333"
OTHER_STORE = "44444444-4444-4444-8444-444444444444"
CASE_ID = "55555555-5555-4555-8555-555555555555"
OTHER_CASE_ID = "66666666-6666-4666-8666-666666666666"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
REVIEW = Review(TENANT, STORE, "google-review-1", "google", 2, "주문이 누락됐습니다")
VOICE = BrandVoice(TENANT, "따뜻하고 간결하게", "내 가게 드림")


def _manual_case(*, case_id: str = CASE_ID, connector_ref: str | None = None):
    return open_customer_case(
        case_id=case_id,
        tenant_id=TENANT,
        store_id=STORE,
        case_type=CustomerCaseType.REVIEW_ISSUE,
        customer_subject_ref="customer:masked-1",
        order_or_reservation_refs=("order:1",),
        source_refs=("review:google:google-review-1",),
        channel_refs=("review-platform:google",),
        severity=CaseSeverity.ATTENTION,
        sensitivity=CustomerCaseSensitivity.NORMAL,
        sla_due_at=NOW + timedelta(hours=24),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
        intake_interaction=CustomerInteraction(
            interaction_ref=f"interaction:{case_id}",
            direction=InteractionDirection.INBOUND,
            channel="google",
            occurred_at=NOW,
            redacted_body_ref="redacted:review-1",
            source_ref="review:google:google-review-1",
            external_message_id="google-review-1",
        ),
        opened_at=NOW,
        connector_ref=connector_ref,
    )


def _draft(case, *, minute: int = 2):
    triaged = transition_customer_case(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        target=CustomerCaseState.TRIAGED,
        occurred_at=NOW + timedelta(minutes=1),
    )
    return save_response_draft(
        triaged,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        draft=ResponseDraftVersion(
            draft_ref="draft:1",
            version=1,
            channel="google",
            brand_voice_version="brand:v1",
            body_ref="body:draft-1",
            factual_claim_refs=("fact:order-1",),
            policy_warnings=(),
            model_or_rule_version="rule:v1",
            created_by="service:gro01",
            created_at=NOW + timedelta(minutes=minute),
            preview_hash="a" * 64,
        ),
    )


def test_fact_request_is_a_scoped_internal_event_not_an_external_send():
    triaged = triage_customer_case(
        _manual_case(),
        tenant_id=TENANT,
        store_id=STORE,
        occurred_at=NOW + timedelta(minutes=1),
    )

    requested = request_customer_case_facts(
        triaged,
        tenant_id=TENANT,
        store_id=STORE,
        request_id="request-1",
        requested_from="staff",
        question_bundle_ref="redacted:fact-questions:1",
        purpose_ref="purpose:customer-response-grounding",
        requested_by="manager-1",
        occurred_at=NOW + timedelta(minutes=2),
    )

    event = requested.interactions[-1]
    assert requested.state is CustomerCaseState.FACTS_REQUESTED
    assert event.interaction_ref == "fact-request:request-1"
    assert event.channel == "internal_fact_request:staff"
    assert event.redacted_body_ref == "redacted:fact-questions:1"
    assert event.external_message_id is None


def test_fact_response_links_redacted_evidence_and_completes_request_lifecycle():
    requested = request_customer_case_facts(
        triage_customer_case(
            _manual_case(),
            tenant_id=TENANT,
            store_id=STORE,
            occurred_at=NOW + timedelta(minutes=1),
        ),
        tenant_id=TENANT,
        store_id=STORE,
        request_id="request-1",
        requested_from="staff",
        question_bundle_ref="redacted:fact-questions:1",
        purpose_ref="purpose:customer-response-grounding",
        requested_by="manager-1",
        occurred_at=NOW + timedelta(minutes=2),
    )

    responded = respond_to_customer_case_fact_request(
        requested,
        tenant_id=TENANT,
        store_id=STORE,
        fact_request_ref="fact-request:request-1",
        redacted_value_ref="redacted:fact-value:1",
        redacted_evidence_refs=("redacted:staff-attestation:1",),
        responded_by="staff-1",
        responded_as="staff",
        occurred_at=NOW + timedelta(minutes=3),
        idempotency_key="fact-response-1",
    )

    response, evidence = responded.interactions[-2:]
    assert responded.state is CustomerCaseState.TRIAGED
    assert response.interaction_ref.startswith("fact-response:")
    assert response.source_ref == "fact-request:request-1"
    assert response.channel == "internal_fact_response:staff"
    assert response.redacted_body_ref == "redacted:fact-value:1"
    assert response.manual_attestation_ref == "actor:staff-1"
    assert evidence.source_ref == response.interaction_ref
    assert evidence.redacted_body_ref == "redacted:staff-attestation:1"
    assert response.external_message_id is None

    with pytest.raises(InvalidValue, match="redacted"):
        respond_to_customer_case_fact_request(
            requested,
            tenant_id=TENANT,
            store_id=STORE,
            fact_request_ref="fact-request:request-1",
            redacted_value_ref="raw:secret",
            redacted_evidence_refs=("redacted:staff-attestation:1",),
            responded_by="staff-1",
            responded_as="staff",
            occurred_at=NOW + timedelta(minutes=3),
            idempotency_key="fact-response-2",
        )


def _manual_attested(case):
    return attest_manual_case_response(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        channel="google",
        actor_ref="actor:manager-1",
        occurred_at=NOW + timedelta(minutes=3),
        external_reference="https://example.invalid/reviews/1#reply",
        draft_version=1,
        action=ManualResponseKind.PUBLISH,
    )


def test_review_intake_reuses_gro01_source_and_draft_without_resolving_case():
    case = intake_review_issue(
        case_id=CASE_ID,
        tenant_id=TENANT,
        store_id=STORE,
        review=REVIEW,
        interaction_ref="interaction:review-1",
        redacted_body_ref="redacted:review-1",
        occurred_at=NOW,
        sla_due_at=NOW + timedelta(hours=24),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
    )
    case = triage_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        occurred_at=NOW + timedelta(minutes=1),
    )
    case, reply = prepare_review_reply_draft(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        review=REVIEW,
        brand_voice=VOICE,
        draft_ref="draft:1",
        body_ref="body:draft-1",
        brand_voice_version="brand:v1",
        model_or_rule_version="rule:v1",
        created_by="service:gro01",
        created_at=NOW + timedelta(minutes=2),
        factual_claim_refs=("fact:order-1",),
    )

    assert case.feature_id == "F08"
    assert case.capability_id == "gro01"
    assert case.connector_ref is None
    assert case.state is CustomerCaseState.DRAFT_READY
    assert case.resolutions == ()
    assert case.drafts[0].preview_hash
    assert "불편" in reply.draft

    with pytest.raises(IllegalTransition, match="typed evidence"):
        transition_customer_case(
            case,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
            target=CustomerCaseState.RESOLVED,
            occurred_at=NOW + timedelta(minutes=3),
        )


def test_manual_inquiry_is_distinct_from_internal_inquiry_and_stores_only_redacted_ref():
    case = intake_manual_inquiry(
        case_id=CASE_ID,
        tenant_id=TENANT,
        store_id=STORE,
        source_ref="signed-inquiry:token-digest",
        channel_ref="signed-web",
        interaction_ref="interaction:inquiry-1",
        redacted_body_ref="redacted:inquiry-1",
        occurred_at=NOW,
        sla_due_at=NOW + timedelta(hours=4),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
    )

    assert case.case_type is CustomerCaseType.INQUIRY
    assert case.source_refs == ("signed-inquiry:token-digest",)
    assert case.interactions[0].redacted_body_ref == "redacted:inquiry-1"
    assert not hasattr(case.interactions[0], "raw_body")
    with pytest.raises(FrozenInstanceError):
        case.state = CustomerCaseState.RESOLVED  # type: ignore[misc]


def test_manual_attestation_is_response_evidence_but_never_provider_receipt():
    case = _manual_attested(_draft(_manual_case()))
    resolution = CustomerResolution(
        code=CustomerResolutionCode.ANSWERED,
        human_attestation_ref="attestation:closure-1",
        resolved_by="actor:manager-1",
        resolved_at=NOW + timedelta(minutes=4),
    )
    evidence = customer_case_completion_evidence(case, resolution)

    assert case.state is CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED
    assert "manual_response_attested" in evidence.facts
    assert evidence.external_receipts == frozenset()

    with pytest.raises(IllegalTransition, match="external_receipt"):
        resolve_customer_case(
            case,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
            resolution=resolution,
            completion_contract=CompletionContract(
                required_external_receipts=frozenset({"receipt:provider-delivered"}),
                human_attestation_required=True,
            ),
        )


def test_manual_response_and_human_closure_satisfy_exact_completion_contract():
    case = _manual_attested(_draft(_manual_case()))
    contract = CompletionContract(
        required_facts=frozenset({"response_draft_saved", "manual_response_attested"}),
        human_attestation_required=True,
        reopen_signals=frozenset({"customer-response:2"}),
    )
    resolved = close_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        code=CustomerResolutionCode.ANSWERED,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure-1",
        occurred_at=NOW + timedelta(minutes=4),
        completion_contract=contract,
    )

    assert resolved.state is CustomerCaseState.RESOLVED
    assert resolved.resolutions[-1].code is CustomerResolutionCode.ANSWERED
    assert resolved.resolutions[-1].human_attestation_ref == "attestation:closure-1"


def test_provider_accepted_is_not_delivery_or_resolution_and_receipts_are_typed():
    case = _draft(_manual_case(connector_ref="connector:google-business-profile"))
    case = transition_customer_case(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        target=CustomerCaseState.AWAITING_RESPONSE_APPROVAL,
        occurred_at=NOW + timedelta(minutes=3),
    )
    accepted = record_provider_publish_receipt(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        receipt=ProviderPublishReceipt(
            receipt_ref="receipt:accepted",
            provider="google_business_profile",
            state=ProviderReceiptState.ACCEPTED,
            occurred_at=NOW + timedelta(minutes=4),
            draft_version=1,
        ),
    )

    assert accepted.state is CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED
    with pytest.raises(IllegalTransition):
        resolve_customer_case(
            accepted,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
            resolution=CustomerResolution(
                code=CustomerResolutionCode.ANSWERED,
                human_attestation_ref="attestation:closure-1",
                resolved_by="actor:manager-1",
                resolved_at=NOW + timedelta(minutes=5),
            ),
            completion_contract=CompletionContract(human_attestation_required=True),
        )

    manual = ManualPublishAttestation(
        channel="google",
        published_by="actor:manager-1",
        published_at=NOW + timedelta(minutes=5),
        external_reference="manual:1",
        draft_version=1,
        action=ManualResponseKind.PUBLISH,
    )
    with pytest.raises(InvalidValue, match="not a provider receipt"):
        record_provider_publish_receipt(
            case,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
            receipt=manual,  # type: ignore[arg-type]
        )


def test_provider_delivered_receipt_can_satisfy_exact_completion_contract():
    case = _draft(_manual_case(connector_ref="connector:google-business-profile"))
    case = transition_customer_case(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        target=CustomerCaseState.AWAITING_RESPONSE_APPROVAL,
        occurred_at=NOW + timedelta(minutes=3),
    )
    case = record_provider_publish_receipt(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        receipt=ProviderPublishReceipt(
            "receipt:accepted",
            "google_business_profile",
            ProviderReceiptState.ACCEPTED,
            NOW + timedelta(minutes=4),
            1,
        ),
    )
    case = record_provider_publish_receipt(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        receipt=ProviderPublishReceipt(
            "receipt:delivered",
            "google_business_profile",
            ProviderReceiptState.DELIVERED,
            NOW + timedelta(minutes=5),
            1,
        ),
    )
    resolved = close_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        code=CustomerResolutionCode.ANSWERED,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure-1",
        occurred_at=NOW + timedelta(minutes=6),
        completion_contract=CompletionContract(
            required_external_receipts=frozenset({"receipt:delivered"}),
            human_attestation_required=True,
        ),
    )
    assert resolved.state is CustomerCaseState.RESOLVED


def test_customer_response_reopens_resolved_case_and_preserves_prior_history():
    contract = CompletionContract(
        required_facts=frozenset({"manual_response_attested"}),
        human_attestation_required=True,
        reopen_signals=frozenset({"customer-response:2"}),
    )
    resolved = close_customer_case(
        _manual_attested(_draft(_manual_case())),
        tenant_id=TENANT,
        store_id=STORE,
        code=CustomerResolutionCode.ANSWERED,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure-1",
        occurred_at=NOW + timedelta(minutes=4),
        completion_contract=contract,
    )
    reopened = record_customer_response(
        resolved,
        tenant_id=TENANT,
        store_id=STORE,
        interaction_ref="interaction:customer-response-2",
        channel="google",
        redacted_body_ref="redacted:response-2",
        source_ref="review:google:google-review-1:response-2",
        occurred_at=NOW + timedelta(minutes=5),
        reopen_signal_ref="customer-response:2",
        completion_contract=contract,
        external_message_id="google-response-2",
    )

    assert reopened.state is CustomerCaseState.REOPENED
    assert reopened.resolutions == resolved.resolutions
    assert reopened.manual_publish_attestations == resolved.manual_publish_attestations
    assert reopened.reopen_signal_refs == ("customer-response:2",)
    assert len(reopened.interactions) == 2


def test_only_registered_reopen_signal_is_accepted():
    contract = CompletionContract(
        required_facts=frozenset({"manual_response_attested"}),
        human_attestation_required=True,
        reopen_signals=frozenset({"customer-response:2"}),
    )
    resolved = close_customer_case(
        _manual_attested(_draft(_manual_case())),
        tenant_id=TENANT,
        store_id=STORE,
        code=CustomerResolutionCode.ANSWERED,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure-1",
        occurred_at=NOW + timedelta(minutes=4),
        completion_contract=contract,
    )
    with pytest.raises(IllegalTransition, match="reopen signal"):
        record_customer_response(
            resolved,
            tenant_id=TENANT,
            store_id=STORE,
            interaction_ref="interaction:response-2",
            channel="google",
            redacted_body_ref="redacted:response-2",
            source_ref="review:response-2",
            occurred_at=NOW + timedelta(minutes=5),
            reopen_signal_ref="model-similarity-only",
            completion_contract=contract,
        )


def test_exact_refs_correlate_but_fuzzy_subject_does_not_merge_cases():
    left = _manual_case()
    same_order = open_customer_case(
        case_id=OTHER_CASE_ID,
        tenant_id=TENANT,
        store_id=STORE,
        case_type=CustomerCaseType.INQUIRY,
        customer_subject_ref=None,
        order_or_reservation_refs=("order:1",),
        source_refs=("inquiry:2",),
        channel_refs=("signed-web",),
        severity=CaseSeverity.NORMAL,
        sensitivity=CustomerCaseSensitivity.NORMAL,
        sla_due_at=NOW + timedelta(hours=2),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
        intake_interaction=CustomerInteraction(
            "interaction:2",
            InteractionDirection.INBOUND,
            "signed-web",
            NOW,
            "redacted:2",
            "inquiry:2",
        ),
        opened_at=NOW,
    )
    unrelated = open_customer_case(
        case_id="77777777-7777-4777-8777-777777777777",
        tenant_id=TENANT,
        store_id=STORE,
        case_type=CustomerCaseType.INQUIRY,
        customer_subject_ref=None,
        order_or_reservation_refs=(),
        source_refs=("inquiry:3",),
        channel_refs=("signed-web",),
        severity=CaseSeverity.NORMAL,
        sensitivity=CustomerCaseSensitivity.NORMAL,
        sla_due_at=NOW + timedelta(hours=2),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
        intake_interaction=CustomerInteraction(
            "interaction:3",
            InteractionDirection.INBOUND,
            "signed-web",
            NOW,
            "redacted:3",
            "inquiry:3",
        ),
        opened_at=NOW,
    )

    assert has_exact_case_correlation(
        left,
        same_order,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
    )
    assert not has_exact_case_correlation(
        left,
        unrelated,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
    )


@pytest.mark.parametrize(
    ("feature_id", "capability_id"),
    [("F07", "gro01"), ("F08", "mon02"), ("F08", "unknown")],
)
def test_customer_case_authority_is_only_gro01_f08(feature_id, capability_id):
    with pytest.raises(InvalidValue):
        open_customer_case(
            case_id=CASE_ID,
            tenant_id=TENANT,
            store_id=STORE,
            case_type=CustomerCaseType.INQUIRY,
            customer_subject_ref=None,
            order_or_reservation_refs=(),
            source_refs=("inquiry:1",),
            channel_refs=("signed-web",),
            severity=CaseSeverity.NORMAL,
            sensitivity=CustomerCaseSensitivity.NORMAL,
            sla_due_at=NOW + timedelta(hours=2),
            owner_kind=CaseOwnerKind.STORE_MANAGER,
            owner_ref="actor:manager-1",
            intake_interaction=CustomerInteraction(
                "interaction:1",
                InteractionDirection.INBOUND,
                "signed-web",
                NOW,
                "redacted:1",
                "inquiry:1",
            ),
            opened_at=NOW,
            feature_id=feature_id,
            capability_id=capability_id,
        )


def test_cross_tenant_and_store_transitions_fail_closed():
    case = _manual_case()
    with pytest.raises(CrossTenantAccess):
        transition_customer_case(
            case,
            expected_tenant_id=OTHER_TENANT,
            expected_store_id=STORE,
            target=CustomerCaseState.TRIAGED,
            occurred_at=NOW + timedelta(minutes=1),
        )
    with pytest.raises(CrossTenantAccess):
        transition_customer_case(
            case,
            expected_tenant_id=TENANT,
            expected_store_id=OTHER_STORE,
            target=CustomerCaseState.TRIAGED,
            occurred_at=NOW + timedelta(minutes=1),
        )
