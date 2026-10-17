"""PLAN_40 local feature loops that perform no provider or database effects."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from src.application.use_cases.customer_cases import (
    attest_manual_case_response,
    await_customer_response,
    close_customer_case,
    intake_manual_customer_case,
    record_customer_response,
    triage_customer_case,
)
from src.application.use_cases.incidents import intake_manual_incident
from src.application.use_cases.phase2_operations import recommend_order_with_policy
from src.domain.entities.customer_case import (
    CUSTOMER_REPLY_SIGNAL,
    CustomerCaseState,
    CustomerCaseType,
    CustomerResolutionCode,
    ManualResponseKind,
    ResponseDraftVersion,
    save_response_draft,
)
from src.domain.entities.grant_dossier import (
    DossierArtifact,
    DossierCase,
    DossierDocumentCandidate,
    DossierQuestion,
    DossierState,
)
from src.domain.entities.incident import (
    IncidentClosureAttestation,
    IncidentFact,
    IncidentFactStatus,
    IncidentResolutionCode,
    IncidentState,
    IncidentType,
    acknowledge_incident,
    close_incident,
    take_over_incident,
)
from src.domain.entities.manager_case import (
    CompletionContract,
    ManagerCaseKind,
    transition_manager_case,
)
from src.domain.entities.margin import LossZone
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidence,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationItemResult,
    OperationItemStatus,
    OperationKind,
    OperationSession,
    OperationSessionState,
    OperationTemplate,
)
from src.domain.entities.phase2_operations import InventoryPolicy, InventorySnapshotLine
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.attendance_correction import (
    AttendanceCorrectionEvent,
    AttendanceCorrectionState,
    transition_attendance_correction,
)
from src.domain.services.campaign_opportunity import (
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)
from src.domain.services.incident_contact import (
    IncidentContactChannel,
    IncidentContactTarget,
    prepare_incident_contact_preview,
)
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
)
from src.domain.services.margin_calc import compute_margin_report, compute_menu_margin
from src.domain.services.vacancy_candidates import (
    VacancyCandidateInput,
    rank_vacancy_candidates,
)
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    ExecutionStatus,
    NextActionKind,
    StatusBasis,
    UserAttention,
)
from src.infrastructure.api.growth import (
    CampaignObservationDTO,
    CampaignObservationListDTO,
    ManualCampaignResultBody,
    ManualCampaignResultDTO,
)
from src.infrastructure.api.internal_operations import (
    ManualOrderAttestationBody,
    OrderArrivalEventBody,
    _order_export_content,
)
from src.infrastructure.api.manager import _case_briefing_item
from src.infrastructure.api.operations import _payroll_close_envelope
from src.infrastructure.api.schedules import _preparation_from_row

from test.support.recipe_inputs import Ingredient, Recipe

pytestmark = [pytest.mark.e2e_loop]

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _event_id(number: int) -> str:
    return str(UUID(int=number))


def test_f01_approval_outbox_state_projects_to_briefing_without_delivery_claim() -> None:
    projection = FeatureCaseProjection(
        tenant_id=TENANT,
        store_id=STORE,
        feature_id="F01",
        primary_capability_id="int01",
        source_type="daily_decision",
        source_ref="decision:opening-briefing:2026-07-14",
        goal_ref="goal:daily-store-operations",
        title="Review today's bounded action",
        kind=ManagerCaseKind.DECISION,
        severity=CaseSeverity.ATTENTION,
        user_attention=UserAttention.DECISION,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
        observed_at=NOW,
        stale_after=NOW + timedelta(hours=2),
        source_watermark="daily-decision-v1",
        confidence=1.0,
        confidence_basis="deterministic_rule",
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
        canonical_refs=("decision:opening-briefing:2026-07-14",),
        evidence_refs=("evidence:opening-state:2026-07-14",),
        next_check_at=NOW + timedelta(minutes=15),
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="Review bounded action",
    )
    case = project_feature_case(
        projection,
        actor_type="platform_service_account",
        actor_ref="automation:manager",
    ).case

    transitions = (
        (CaseLifecycle.ASSESSING, {}, 1),
        (CaseLifecycle.PLANNED, {}, 2),
        (
            CaseLifecycle.AWAITING_APPROVAL,
            {"approval_ref": "approval:f01:exact-preview-v1"},
            3,
        ),
        (
            CaseLifecycle.EXECUTING,
            {"outbox_refs": ("outbox:f01:aggregate-v1",)},
            4,
        ),
        (CaseLifecycle.MONITORING, {}, 5),
    )
    for target, refs, minute in transitions:
        case = transition_manager_case(
            case=case,
            expected_tenant_id=TENANT,
            expected_store_id=STORE,
            target=target,
            event_id=_event_id(100 + minute),
            idempotency_key=f"f01-transition-{minute}",
            actor_type="platform_service_account",
            actor_ref="runtime:int01",
            occurred_at=NOW + timedelta(minutes=minute),
            **refs,
        ).case

    briefing = _case_briefing_item(
        case,
        NOW + timedelta(minutes=6),
        store_names={STORE: "Store A"},
    )

    assert briefing.feature_id == "F01"
    assert briefing.execution_status is ExecutionStatus.DISPATCHED_UNCONFIRMED
    assert briefing.status_basis is StatusBasis.OUTBOX
    assert case.approval_refs == ("approval:f01:exact-preview-v1",)
    assert case.outbox_refs == ("outbox:f01:aggregate-v1",)
    assert case.receipt_refs == ()


def _operation_evidence(kind: EvidenceKind, suffix: str, staff: str) -> OperationEvidence:
    return OperationEvidence(
        evidence_ref=f"evidence:{suffix}",
        kind=kind,
        submitted_by=staff,
        observed_at=NOW + timedelta(minutes=2),
        received_at=NOW + timedelta(minutes=3),
        content_sha256="a" * 64,
    )


def test_f02_scheduled_session_exception_is_reassigned_resolved_and_closed() -> None:
    template = OperationTemplate(
        template_id="33333333-3333-4333-8333-333333333333",
        tenant_id=TENANT,
        store_id=STORE,
        operation_kind=OperationKind.OPEN,
        version=1,
        effective_from=NOW,
        timezone="Asia/Seoul",
        calendar_rule="business-day",
        items=(
            OperationItemDefinition(
                item_id="fridge-check",
                label="Fridge check",
                required_role="staff",
                due_offset_minutes=30,
                severity_on_miss="critical",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO, EvidenceKind.ACKNOWLEDGMENT),
                    minimum_count=2,
                    acknowledgment_required=True,
                ),
                privacy_class="internal",
            ),
        ),
        created_by="owner:1",
    )
    session = OperationSession.schedule(
        session_id="44444444-4444-4444-8444-444444444444",
        template=template,
        business_date=date(2026, 7, 14),
        due_at=NOW + timedelta(hours=1),
        now=NOW,
        assignments=(("fridge-check", "staff:1"),),
    ).open(now=NOW + timedelta(minutes=1))
    session = session.record_result(
        result=OperationItemResult(
            item_id="fridge-check",
            assignee_id="staff:1",
            status=OperationItemStatus.UNCERTAIN,
            evidence=(_operation_evidence(EvidenceKind.PHOTO, "uncertain", "staff:1"),),
            deterministic_check_refs=("check:temperature-unreadable",),
            vision_judgment_ref="vision:judgment:uncertain",
            vision_confidence=0.4,
            override_ref=None,
            submitted_at=NOW + timedelta(minutes=3),
        ),
        now=NOW + timedelta(minutes=3),
    )
    assert session.lifecycle is OperationSessionState.EXCEPTION
    assert session.exception_item_ids == ("fridge-check",)

    session = session.reassign(
        item_id="fridge-check",
        assignee_id="staff:2",
        manager_audit_ref="audit:f02:reassignment:1",
        now=NOW + timedelta(minutes=4),
    )
    session = session.record_result(
        result=OperationItemResult(
            item_id="fridge-check",
            assignee_id="staff:2",
            status=OperationItemStatus.DONE,
            evidence=(
                _operation_evidence(EvidenceKind.PHOTO, "resolved", "staff:2"),
                _operation_evidence(EvidenceKind.ACKNOWLEDGMENT, "ack", "staff:2"),
            ),
            deterministic_check_refs=("check:temperature-in-range",),
            vision_judgment_ref="vision:judgment:resolved",
            vision_confidence=0.95,
            override_ref=None,
            submitted_at=NOW + timedelta(minutes=5),
        ),
        now=NOW + timedelta(minutes=5),
    ).close(now=NOW + timedelta(minutes=6))

    assert session.lifecycle is OperationSessionState.CLOSED
    assert session.exception_item_ids == ()
    assert session.external_effect_count == 0


def test_f03_vacancy_ranking_builds_only_staleness_aware_approval_preparation() -> None:
    ranked = rank_vacancy_candidates(
        (
            VacancyCandidateInput("staff-b", True, False, (), 360),
            VacancyCandidateInput("staff-a", True, False, (), 60),
            VacancyCandidateInput("staff-overlap", True, True, (), 0),
        )
    )
    eligible = tuple(item.staff_id for item in ranked if item.eligible)
    assert eligible == ("staff-a", "staff-b")
    assert ranked[-1].staff_id == "staff-overlap"
    assert any(item.outcome == "fail" for item in ranked[-1].hard_evidence)

    row = {
        "id": "55555555-5555-4555-8555-555555555555",
        "store_id": STORE,
        "cycle_id": "66666666-6666-4666-8666-666666666666",
        "draft_id": "77777777-7777-4777-8777-777777777777",
        "draft_version": 3,
        "draft_payload_hash": "b" * 64,
        "input_watermark": "schedule-input:v3",
        "recipient_ids": eligible,
        "channel": "app",
        "expected_cost_krw": 0,
        "execute_before": NOW + timedelta(hours=1),
        "step_payloads": ({"kind": "confirm_schedule", "draft_version": 3},),
        "aggregate_steps": ({"step": 1, "kind": "confirm_schedule"},),
        "aggregate_payload_hash": "c" * 64,
        "risk_tier": "R3",
        "approval_contract": "A1",
        "runtime_linkage_status": "unavailable",
        "runtime_linkage_reason": "no durable graph run owns this preparation",
        "effect_capability": "PROPOSAL_ONLY",
        "created_at": NOW,
    }
    current = _preparation_from_row(
        row,
        current_watermark="schedule-input:v3",
        current_draft_version=3,
    )
    stale = _preparation_from_row(
        row,
        current_watermark="schedule-input:v4",
        current_draft_version=4,
    )

    assert current.usable is True
    assert stale.usable is False
    assert current.approval_executable is False
    assert current.approval_request_id is current.outbox_id is None
    assert current.external_effect_count == 0


def test_f04_correction_review_keeps_month_close_blocked_without_signed_gate() -> None:
    state = transition_attendance_correction(None, AttendanceCorrectionEvent.REQUESTED)
    state = transition_attendance_correction(state, AttendanceCorrectionEvent.APPROVED)
    assert state is AttendanceCorrectionState.APPROVED

    reviewed_at = datetime(2026, 1, 2, tzinfo=UTC)
    rule = {
        "id": "rate-1",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "reviewed_at": reviewed_at,
        "approval_file_sha256": "d" * 64,
        "review_target_sha256": "e" * 64,
        "reviewer_key_id": "labor-reviewer",
        "reviewed_by": "independent-labor-expert",
    }
    envelope = _payroll_close_envelope(
        store_id=STORE,
        month="2026-07",
        attendance=[],
        corrections=[
            {
                "id": "88888888-8888-4888-8888-888888888888",
                "staff_id": "staff:1",
                "correction_version": 2,
                "correction_state": state.value,
                "correction_observed_at": NOW,
            }
        ],
        payslips=[
            {
                "id": "99999999-9999-4999-8999-999999999999",
                "staff_id": "staff:1",
                "month": "2026-07",
                "items": '{"base":80000}',
                "deductions": "{}",
                "gross": 80000,
                "net": 80000,
                "rule_ref": "rule:lab01",
            }
        ],
        rate_row=rule,
        holiday_rows=[rule],
        signed_requirements={
            "lab01_calc_accuracy": False,
            "lab01_eligibility_exposure": False,
        },
        as_of=NOW,
    )

    assert envelope.effect_capability is EffectCapability.BLOCKED
    assert envelope.data["state"] == "blocked_pending_independent_review"
    assert envelope.data["payment_or_filing_performed"] is False
    assert "gross" not in envelope.data["drafts"][0]
    assert "independent_lab01_ed25519_review_missing_or_invalid" in envelope.data["blockers"]


def test_f05_recipe_sales_report_exposes_direct_cost_scope_and_loss_exception() -> None:
    recipes = (
        Recipe(
            menu_id="coffee",
            name="Coffee",
            sell_price_krw=5_000,
            ingredients=(Ingredient("beans", 1_000), Ingredient("milk", 500)),
        ),
        Recipe(
            menu_id="promo",
            name="Promo",
            sell_price_krw=2_000,
            ingredients=(Ingredient("base", 2_500),),
        ),
    )
    lines = tuple(
        compute_menu_margin(
            menu_id=recipe.menu_id,
            name=recipe.name,
            unit_cost_krw=recipe.material_cost_krw,
            sell_price_krw=recipe.sell_price_krw,
            units_sold=10,
        )
        for recipe in recipes
    )
    report = compute_margin_report(
        lines,
        tenant_id=TENANT,
        generated_at=NOW.isoformat(),
        quality_score=1.0,
    )

    assert report.has_loss is True
    assert tuple(line.menu_id for line in report.loss_lines) == ("promo",)
    assert report.loss_lines[0].zone is LossZone.LOSS
    assert report.metric_scope == "sales_minus_direct_ingredient_cost"
    assert report.total_direct_cost_margin_krw == 30_000


def test_f06_dossier_answers_safe_facts_and_stops_at_manual_submission_boundary() -> None:
    case = DossierCase.create(
        case_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        tenant_id=TENANT,
        store_id=STORE,
        opportunity_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        opportunity_version="f" * 64,
        deadline=NOW + timedelta(days=10),
        missing_facts=("employee_count",),
        questions=(
            DossierQuestion(
                field="employee_count",
                reason="Eligibility requires an exact current count",
                expected_schema_ref="safe-fact-schema:employee-count:v1",
            ),
        ),
        document_candidates=(
            DossierDocumentCandidate(
                document_ref="document:approved:business-registration:v1",
                purpose="eligibility evidence",
                observed_at=NOW,
            ),
        ),
        now=NOW,
    )
    case = case.answer_fact(
        field="employee_count",
        safe_fact_ref="safe-fact:employee-count:sha256",
        actor_id="owner:1",
        now=NOW + timedelta(minutes=1),
    )
    case = case.select_document(
        document_ref="document:approved:business-registration:v1",
        actor_id="owner:1",
        now=NOW + timedelta(minutes=2),
    )
    case = case.start_research(
        deep_agent_job_ref="deep-agent-job:cccccccc-cccc-4ccc-8ccc-cccccccccccc",
        now=NOW + timedelta(minutes=3),
    )
    case = case.attach_artifact(
        DossierArtifact(
            version=1,
            content_ref="artifact:dossier:sha256-v1",
            schema_version="mon03-dossier.v1",
            field_evidence_map=(("employee_count", "safe-fact:employee-count:sha256"),),
            citations=("https://official.example.invalid/grants/2026-1",),
            unresolved_conflicts=(),
            policy_snapshot_ref="policy-snapshot:mon03:v1",
        ),
        now=NOW + timedelta(minutes=4),
    ).mark_ready_for_user_submission(
        actor_id="owner:1",
        now=NOW + timedelta(minutes=5),
    )

    assert case.state is DossierState.READY_FOR_USER_SUBMISSION
    assert case.submission_attestation is None
    assert case.provider_receipt_confirmed is False
    assert case.external_effect_count == 0


def test_f07_inventory_proposal_exports_and_tracks_manual_order_inputs_only() -> None:
    projection = recommend_order_with_policy(
        tenant_id=TENANT,
        inventory=InventorySnapshotLine(
            tenant_id=TENANT,
            item_id="beans",
            quantity=4,
            unit="kg",
            daily_usage_units=2,
            unit_cost_krw=1_000,
            confidence=0.9,
        ),
        policy=InventoryPolicy(
            tenant_id=TENANT,
            store_id=STORE,
            item_id="beans",
            unit="kg",
            target_cover_days=3,
            safety_stock_units=1,
            lead_time_days=2,
            pack_size=4,
            min_order_qty=6,
            supplier_id="supplier:1",
            version=1,
        ),
        as_of=date(2026, 7, 14),
    )
    line = {
        "sku": projection.item_id,
        "unit": projection.unit,
        "quantity": projection.recommended_quantity,
        "unit_cost_krw": 1_000,
        "total_krw": projection.expected_cost_krw,
    }
    export = _order_export_content([line], "csv")
    attestation = ManualOrderAttestationBody.model_validate(
        {
            "proposalVersion": 1,
            "orderedAt": (NOW + timedelta(minutes=1)).isoformat(),
            "reference": "manual:supplier-order:1",
            "editedLines": [
                {
                    "sku": "beans",
                    "unit": "kg",
                    "quantity": projection.recommended_quantity,
                    "unitCostKrw": 1_000,
                }
            ],
            "expectedArrival": (NOW + timedelta(days=2)).isoformat(),
            "idempotencyKey": "f07-manual-order-1",
        }
    )
    arrival = OrderArrivalEventBody.model_validate(
        {
            "proposalVersion": attestation.proposal_version,
            "arrivedAt": (NOW + timedelta(days=2)).isoformat(),
            "eventType": "discrepancy",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 7}],
            "evidenceRef": "manual:goods-receipt:1",
            "idempotencyKey": "f07-arrival-1",
        }
    )

    assert projection.recommended_quantity == 8
    assert "beans,kg,8,1000,8000" in export
    assert attestation.reference == "manual:supplier-order:1"
    assert arrival.event_type == "discrepancy"
    assert not hasattr(attestation, "provider_receipt")


def test_f08_manual_customer_case_draft_attestation_close_and_reopen() -> None:
    case = intake_manual_customer_case(
        case_id="dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        tenant_id=TENANT,
        store_id=STORE,
        case_type=CustomerCaseType.INQUIRY,
        source_ref="signed-inquiry:token-digest",
        channel_ref="signed-web",
        interaction_ref="interaction:inquiry-1",
        redacted_body_ref="redacted:inquiry-1",
        occurred_at=NOW,
        sla_due_at=NOW + timedelta(hours=4),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
    )
    case = triage_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        occurred_at=NOW + timedelta(minutes=1),
    )
    case = save_response_draft(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        draft=ResponseDraftVersion(
            draft_ref="draft:f08:1",
            version=1,
            channel="signed-web",
            brand_voice_version="brand:v1",
            body_ref="body:redacted:draft-1",
            factual_claim_refs=("fact:order-status:1",),
            policy_warnings=(),
            model_or_rule_version="rule:f08:v1",
            created_by="service:gro01",
            created_at=NOW + timedelta(minutes=2),
            preview_hash="1" * 64,
        ),
    )
    case = attest_manual_case_response(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        channel="signed-web",
        actor_ref="actor:manager-1",
        occurred_at=NOW + timedelta(minutes=3),
        external_reference="manual:customer-response:1",
        draft_version=1,
        action=ManualResponseKind.PUBLISH,
    )
    contract = CompletionContract(
        required_facts=frozenset({"response_draft_saved", "manual_response_attested"}),
        human_attestation_required=True,
        reopen_signals=frozenset({CUSTOMER_REPLY_SIGNAL}),
    )
    case = await_customer_response(
        case, tenant_id=TENANT, store_id=STORE, occurred_at=NOW + timedelta(minutes=3)
    )
    case = close_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        code=CustomerResolutionCode.NO_RESPONSE,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure:1",
        occurred_at=NOW + timedelta(minutes=4),
        completion_contract=contract,
    )
    case = record_customer_response(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        interaction_ref="interaction:customer-response-2",
        channel="signed-web",
        redacted_body_ref="redacted:customer-response-2",
        source_ref="signed-inquiry:response-2",
        occurred_at=NOW + timedelta(minutes=5),
        completion_contract=contract,
        external_message_id="manual-message-2",
    )

    assert case.state is CustomerCaseState.REOPENED
    assert len(case.resolutions) == 1
    assert len(case.manual_publish_attestations) == 1
    assert case.provider_receipts == ()


def test_f09_manual_incident_takeover_close_and_exact_contact_preview_no_send() -> None:
    incident = intake_manual_incident(
        incident_id="eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        tenant_id=TENANT,
        store_id=STORE,
        incident_type=IncidentType.PAYMENT_SYSTEM_OUTAGE,
        current_danger=None,
        major_operational_impact=True,
        declared_by="staff:reporter",
        source_ref="report:incident-1",
        redacted_summary_ref="redacted:incident-summary-1",
        started_at=NOW,
        next_check_at=NOW + timedelta(minutes=15),
        facts=(
            IncidentFact(
                fact_ref="fact:payment-state",
                fact_code="payment_state",
                value_ref="observation:unavailable",
                source_ref="source:staff-report",
                observed_at=NOW,
                status=IncidentFactStatus.REPORTED,
                confidence=0.5,
            ),
        ),
        reported_event_ref="event:reported",
        runbook=None,
    )
    preview = prepare_incident_contact_preview(
        incident,
        channel=IncidentContactChannel.KAKAO,
        targets=(
            IncidentContactTarget(
                role="store_manager",
                subject_ref="subject:manager-1",
                consent_or_contract_ref="consent:service-notice-1",
                last_confirmed_at=NOW - timedelta(days=1),
            ),
        ),
        immutable_summary_ref="redacted:incident-summary-1",
        execute_before=NOW + timedelta(minutes=10),
        now=NOW,
    )
    incident = acknowledge_incident(
        incident,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        commander_role="owner",
        occurred_at=NOW + timedelta(minutes=1),
        next_check_at=NOW + timedelta(minutes=20),
        event_ref="event:ack",
    )
    incident = take_over_incident(
        incident,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        commander_role="owner",
        reason_ref="reason:human-control",
        occurred_at=NOW + timedelta(minutes=2),
        next_check_at=NOW + timedelta(minutes=25),
        event_ref="event:takeover",
    )
    incident = close_incident(
        incident,
        tenant_id=TENANT,
        store_id=STORE,
        attestation=IncidentClosureAttestation(
            attestation_ref="attestation:closure-1",
            resolution_code=IncidentResolutionCode.HUMAN_HANDOFF,
            actor_ref="owner:1",
            occurred_at=NOW + timedelta(minutes=3),
            evidence_refs=("evidence:owner-handoff",),
            residual_risk_ref="risk:follow-up-required",
        ),
        event_ref="event:resolved",
    )

    assert preview.approval_contract is ApprovalContract.A1
    assert preview.risk_tier is ActionRiskTier.R3
    assert preview.execution_status == "approval_required"
    assert preview.external_effect_performed is False
    assert incident.state is IncidentState.RESOLVED
    assert incident.version == len(incident.events) == 4


def test_f10_opportunity_and_manual_observation_never_claim_causal_delivery() -> None:
    decision = compose_campaign_opportunity(
        CampaignOpportunityInputs(
            forecast_quality=0.9,
            forecast_is_stale=False,
            expected_demand_units=20,
            capacity_units=50,
            inventory_available=True,
            direct_cost_margin_floor_met=True,
            consented_audience_count=12,
            quiet_hours_blocked=False,
            budget_available=True,
            recent_complaint_rate=0.01,
            recent_opt_out_rate=0.01,
        )
    )
    body = ManualCampaignResultBody.model_validate(
        {
            "plan_version_id": "ffffffff-ffff-4fff-8fff-ffffffffffff",
            "performed_at": (NOW + timedelta(hours=9)).isoformat(),
            "observation_start": "2026-07-14",
            "observation_end": "2026-07-14",
            "sends": 10,
            "deliveries": 9,
            "opt_outs": 1,
            "complaints": 0,
            "observed_sales_krw": 250_000,
            "evidence_refs": ["manual:pos-closing:2026-07-14"],
            "limitations": ["no_control_group"],
            "idempotency_key": "f10-manual-result-1",
        }
    )
    result = ManualCampaignResultDTO(
        id="result:f10:1",
        campaign_id="campaign:f10:1",
        plan_version_id=str(body.plan_version_id),
        performed_at=body.performed_at,
        observation_start=body.observation_start,
        observation_end=body.observation_end,
        sends=body.sends,
        deliveries=body.deliveries,
        opt_outs=body.opt_outs,
        complaints=body.complaints,
        redemptions=body.redemptions,
        observed_sales_krw=body.observed_sales_krw,
        measurement_design=body.measurement_design,
        evidence_refs=body.evidence_refs,
        limitations=body.limitations,
        created_by="owner:1",
        created_at=NOW + timedelta(hours=9),
    )
    observations = CampaignObservationListDTO(
        campaign_id=result.campaign_id,
        items=(
            CampaignObservationDTO(
                id="observation:f10:1",
                campaign_id=result.campaign_id,
                plan_version_id=result.plan_version_id,
                attestation_id=result.id,
                observation_start=result.observation_start,
                observation_end=result.observation_end,
                sends=result.sends,
                deliveries=result.deliveries,
                opt_outs=result.opt_outs,
                complaints=result.complaints,
                redemptions=result.redemptions,
                observed_sales_krw=result.observed_sales_krw,
                measurement_design=result.measurement_design,
                evidence_refs=result.evidence_refs,
                limitations=result.limitations,
                created_at=result.created_at,
            ),
        ),
    )

    assert decision.outcome == "recommend_campaign"
    assert decision.external_effect_count == 0
    assert result.provider_receipt is False
    assert result.causal_claim_allowed is False
    assert observations.causal_claim_allowed is False
    assert observations.items[0].observed_sales_krw == 250_000
