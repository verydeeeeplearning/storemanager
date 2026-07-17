from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.grant_dossier import DossierState
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationItemResult,
    OperationItemStatus,
    OperationKind,
    OperationSession,
    OperationTemplate,
)
from src.domain.services.attendance_correction import (
    AttendanceCorrectionEvent,
    AttendanceCorrectionState,
)
from src.domain.services.manager_case_projection import project_feature_case
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import EffectCapability, UserAttention
from src.infrastructure.api.grants import (
    DossierQuestionDTO,
    GrantDossierDTO,
    _grant_dossier_case_projection,
)
from src.infrastructure.api.internal_operations import _order_proposal_case_projection
from src.infrastructure.api.operation_sessions import _operation_session_case_projection
from src.infrastructure.api.operations import (
    AttendanceCorrectionDTO,
    AttendanceCorrectionEventDTO,
    _attendance_correction_case_projection,
)
from src.infrastructure.api.schedules import _vacancy_case_projection

TENANT_ID = "00000000-0000-0000-0000-000000000001"
STORE_ID = "00000000-0000-0000-0000-000000000002"
ACTOR_ID = "owner-1"
NOW = datetime(2026, 7, 14, 1, tzinfo=UTC)


def _identity() -> ProductIdentity:
    return ProductIdentity(TENANT_ID, ACTOR_ID, "owner", STORE_ID)


def _operation_projection():
    template = OperationTemplate(
        template_id="00000000-0000-0000-0000-000000000003",
        tenant_id=TENANT_ID,
        store_id=STORE_ID,
        operation_kind=OperationKind.CLOSE,
        version=1,
        effective_from=NOW,
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(
            OperationItemDefinition(
                item_id="safe-close",
                label="안전 마감",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="critical",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.CHECK,),
                    minimum_count=0,
                ),
                privacy_class="internal",
            ),
        ),
        created_by=ACTOR_ID,
    )
    session = OperationSession.schedule(
        session_id="00000000-0000-0000-0000-000000000004",
        template=template,
        business_date=date(2026, 7, 14),
        due_at=NOW + timedelta(hours=2),
        now=NOW,
        assignments=(("safe-close", "staff-1"),),
    ).open(now=NOW + timedelta(minutes=1))
    session = session.record_result(
        result=OperationItemResult(
            item_id="safe-close",
            assignee_id="staff-1",
            status=OperationItemStatus.UNCERTAIN,
            evidence=(),
            deterministic_check_refs=(),
            vision_judgment_ref=None,
            vision_confidence=None,
            override_ref=None,
            submitted_at=NOW + timedelta(minutes=2),
        ),
        now=NOW + timedelta(minutes=2),
    )
    return _operation_session_case_projection(session)


def _correction_projection():
    event_id = UUID("00000000-0000-0000-0000-000000000007")
    correction = AttendanceCorrectionDTO(
        id=UUID("00000000-0000-0000-0000-000000000005"),
        store_id=UUID(STORE_ID),
        staff_id="staff-1",
        original_attendance_id=UUID("00000000-0000-0000-0000-000000000006"),
        proposed_change={"actual_in": NOW.isoformat()},
        reason="record correction",
        evidence_refs=("evidence:attendance:1",),
        payroll_impact=True,
        approval_contract=ApprovalContract.A2,
        preview_hash="a" * 64,
        requested_by="staff-1",
        requested_role="staff",
        requested_at=NOW,
        state=AttendanceCorrectionState.PENDING,
        version=1,
        events=(
            AttendanceCorrectionEventDTO(
                id=event_id,
                sequence=1,
                event_type=AttendanceCorrectionEvent.REQUESTED,
                resulting_state=AttendanceCorrectionState.PENDING,
                actor_id="staff-1",
                actor_role="staff",
                reason="record correction",
                evidence_refs=("evidence:attendance:1",),
                decision_ref=None,
                supersedes_event_id=None,
                created_at=NOW,
            ),
        ),
    )
    return _attendance_correction_case_projection(_identity(), correction)


def _dossier_projection():
    dossier = GrantDossierDTO(
        case_id="00000000-0000-0000-0000-000000000008",
        store_id=STORE_ID,
        opportunity_id="00000000-0000-0000-0000-000000000009",
        source_ref="https://example.go.kr/grant/1",
        source_version="b" * 64,
        current_source_version="b" * 64,
        source_changed=False,
        goal_ref="goal:grant-application",
        purpose="grant_application_preparation",
        consent_ref="consent:grant:1",
        retention_until=NOW + timedelta(days=30),
        retention_expired=False,
        deadline=NOW + timedelta(days=14),
        deadline_passed=False,
        state=DossierState.FACTS_NEEDED,
        questions=(
            DossierQuestionDTO(
                field="employee_count",
                reason_ref="reason:employee-count",
                expected_schema_ref="safe-fact-schema:employee_count.v1",
                answer_ref=None,
                answered=False,
            ),
        ),
        document_candidates=(),
        deep_agent_job_ref=None,
        deep_agent_job_status=None,
        artifacts=(),
        manual_submission=None,
        supplements=(),
        result=None,
        version=1,
        created_at=NOW,
        updated_at=NOW,
    )
    return _grant_dossier_case_projection(_identity(), dossier)


def test_feature_writes_project_stable_manager_cases_without_execution_refs() -> None:
    vacancy = {
        "id": "00000000-0000-0000-0000-000000000010",
        "store_id": STORE_ID,
        "affected_shift_id": "00000000-0000-0000-0000-000000000011",
        "attendance_record_id": "00000000-0000-0000-0000-000000000012",
        "absence_evidence_ref": "state:attendance_records:12",
        "shift_start_at": NOW + timedelta(hours=1),
        "shift_end_at": NOW + timedelta(hours=9),
        "payload_hash": "c" * 64,
        "detected_at": NOW,
    }
    projections = (
        _operation_projection(),
        _vacancy_case_projection(_identity(), vacancy),
        _correction_projection(),
        _dossier_projection(),
        _order_proposal_case_projection(
            _identity(),
            store_id=STORE_ID,
            proposal_id="00000000-0000-0000-0000-000000000013",
            version={
                "version": 1,
                "payload_hash": "d" * 64,
                "data_source_mode": "USER_INPUT",
                "inventory_watermark": "inventory:manual:1",
                "demand_watermark": "demand:manual:1",
                "warnings": [],
            },
            observed_at=NOW,
        ),
    )

    assert {item.feature_id for item in projections} == {"F02", "F03", "F04", "F06", "F07"}
    for projection in projections:
        assert projection.effect_capability is not EffectCapability.EXTERNAL_EFFECT
        first = project_feature_case(
            projection,
            actor_type="product_user",
            actor_ref=ACTOR_ID,
        ).case
        replay = project_feature_case(
            projection,
            actor_type="product_user",
            actor_ref=ACTOR_ID,
        ).case
        assert first.case_id == replay.case_id
        assert first.approval_refs == first.outbox_refs == first.receipt_refs == ()

    assert projections[0].user_attention is UserAttention.DECISION
    assert projections[0].kind is ManagerCaseKind.EXCEPTION
    assert projections[2].contributing_capability_refs[0].startswith("lab01:")
    correction_action = project_feature_case(
        projections[2], actor_type="product_user", actor_ref=ACTOR_ID
    ).case.next_user_action
    assert correction_action is not None
    assert correction_action.approval_contract is ApprovalContract.A2
    assert correction_action.risk_tier.value == "R4"
    assert correction_action.preview_hash == "a" * 64
    assert (
        _vacancy_case_projection(
            _identity(),
            vacancy,
            transition_ref="vacancy-artifact:1",
        ).source_watermark
        != projections[1].source_watermark
    )
