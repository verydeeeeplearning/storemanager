"""F06 preparation-room lifecycle remains ref-only and manually submitted."""

from datetime import UTC, datetime

import pytest
from src.domain.entities.grant_dossier import (
    DossierArtifact,
    DossierCase,
    DossierDocumentCandidate,
    DossierQuestion,
    DossierState,
    SubmissionAttestation,
)
from src.domain.errors import IllegalTransition, InvalidValue

_NOW = datetime(2026, 7, 14, 3, tzinfo=UTC)


def _case() -> DossierCase:
    return DossierCase.create(
        case_id="71000000-0000-0000-0000-000000000001",
        tenant_id="11111111-1111-1111-1111-111111111111",
        store_id="aaaaaaaa-1111-1111-1111-111111111111",
        opportunity_id="61000000-0000-0000-0000-000000000001",
        opportunity_version="a" * 64,
        deadline=datetime(2026, 7, 31, 15, tzinfo=UTC),
        missing_facts=("employee_count",),
        questions=(
            DossierQuestion(
                "employee_count",
                "상시 근로자 수 요건 확인",
                "safe-fact-schema:employee-count.v1",
            ),
        ),
        document_candidates=(
            DossierDocumentCandidate(
                "document:approved:business-registration",
                "지원 자격 확인",
                _NOW,
            ),
        ),
        now=_NOW,
    )


def test_dossier_requires_all_facts_then_tracks_bounded_deep_job_and_artifact():
    case = _case()
    assert case.state is DossierState.FACTS_NEEDED

    case = case.answer_fact(
        field="employee_count",
        safe_fact_ref="safe-fact:employee-count:hash",
        actor_id="owner",
        now=_NOW,
    ).select_document(
        document_ref="document:approved:business-registration",
        actor_id="owner",
        now=_NOW,
    )
    assert case.state is DossierState.MATCHED_CANDIDATE
    case = case.start_research(
        deep_agent_job_ref="deep-agent-job:81000000-0000-0000-0000-000000000001",
        now=_NOW,
    )
    artifact = DossierArtifact(
        version=1,
        content_ref="artifact:dossier:1",
        schema_version="mon03-dossier.v1",
        field_evidence_map=(("employee_count", "safe-fact:employee-count:hash"),),
        citations=("https://official.example/grant",),
        unresolved_conflicts=(),
        policy_snapshot_ref="policy-snapshot:1",
    )
    case = case.attach_artifact(artifact, now=_NOW).mark_ready_for_user_submission(
        actor_id="owner", now=_NOW
    )

    assert case.state is DossierState.READY_FOR_USER_SUBMISSION
    assert case.external_effect_count == 0


def test_dossier_never_treats_draft_or_job_completion_as_submission():
    case = (
        _case()
        .answer_fact(
            field="employee_count",
            safe_fact_ref="safe-fact:employee-count:hash",
            actor_id="owner",
            now=_NOW,
        )
        .start_research(
            deep_agent_job_ref="deep-agent-job:81000000-0000-0000-0000-000000000001",
            now=_NOW,
        )
    )
    case = case.attach_artifact(
        DossierArtifact(
            1,
            "artifact:dossier:1",
            "mon03-dossier.v1",
            (("employee_count", "safe-fact:employee-count:hash"),),
            ("https://official.example/grant",),
            (),
            "policy-snapshot:1",
        ),
        now=_NOW,
    )

    assert case.state is DossierState.DRAFT_READY
    assert case.submission_attestation is None
    with pytest.raises(IllegalTransition):
        case.record_manual_submission(
            SubmissionAttestation("owner", _NOW, "bizinfo", "receipt-1", (), True),
            now=_NOW,
        )


def test_dossier_draft_versions_are_append_only_and_sequential():
    case = (
        _case()
        .answer_fact(
            field="employee_count",
            safe_fact_ref="safe-fact:employee-count:hash",
            actor_id="owner",
            now=_NOW,
        )
        .start_research(
            deep_agent_job_ref="deep-agent-job:81000000-0000-0000-0000-000000000001",
            now=_NOW,
        )
    )
    first = DossierArtifact(
        1,
        "artifact:dossier:1",
        "mon03-dossier.v1",
        (("employee_count", "safe-fact:employee-count:hash"),),
        ("https://official.example/grant",),
        (),
        "policy-snapshot:1",
    )
    second = DossierArtifact(
        2,
        "artifact:dossier:2",
        "mon03-dossier.v1",
        (("employee_count", "safe-fact:employee-count:hash"),),
        ("https://official.example/grant",),
        (),
        "policy-snapshot:1",
    )

    case = case.attach_artifact(first, now=_NOW).attach_artifact(second, now=_NOW)
    assert tuple(item.version for item in case.artifacts) == (1, 2)
    with pytest.raises(InvalidValue):
        case.attach_artifact(second, now=_NOW)


def test_manual_submission_is_attestation_not_provider_receipt_and_can_reopen():
    case = (
        _case()
        .answer_fact(
            field="employee_count",
            safe_fact_ref="safe-fact:employee-count:hash",
            actor_id="owner",
            now=_NOW,
        )
        .start_research(
            deep_agent_job_ref="deep-agent-job:81000000-0000-0000-0000-000000000001",
            now=_NOW,
        )
    )
    case = case.attach_artifact(
        DossierArtifact(
            1,
            "artifact:dossier:1",
            "mon03-dossier.v1",
            (("employee_count", "safe-fact:employee-count:hash"),),
            ("https://official.example/grant",),
            (),
            "policy-snapshot:1",
        ),
        now=_NOW,
    ).mark_ready_for_user_submission(actor_id="owner", now=_NOW)
    case = case.record_manual_submission(
        SubmissionAttestation("owner", _NOW, "bizinfo", "receipt-1", (), True),
        now=_NOW,
    )

    assert case.state is DossierState.SUBMITTED_MANUALLY
    assert case.provider_receipt_confirmed is False
    case = case.record_supplement_request(request_ref="manual-supplement:1", now=_NOW)
    assert case.state is DossierState.SUPPLEMENT_REQUESTED


def test_dossier_rejects_raw_or_unapproved_refs():
    with pytest.raises(InvalidValue):
        _case().answer_fact(
            field="employee_count",
            safe_fact_ref="raw:ssn:secret",
            actor_id="owner",
            now=_NOW,
        )
    with pytest.raises(InvalidValue):
        _case().select_document(
            document_ref="document:unreviewed:secret", actor_id="owner", now=_NOW
        )


def test_dossier_accepts_one_ref_only_answer_bundle_as_one_cas_transition():
    case = _case().answer_facts(
        facts=(("employee_count", "safe-fact:employee-count:hash"),),
        actor_id="owner",
        now=_NOW,
    )

    assert case.version == 2
    assert case.state is DossierState.MATCHED_CANDIDATE
    with pytest.raises(InvalidValue):
        _case().answer_facts(
            facts=(
                ("employee_count", "safe-fact:a"),
                ("employee_count", "safe-fact:b"),
            ),
            actor_id="owner",
            now=_NOW,
        )


def test_manual_supplement_can_add_ref_only_questions_and_record_result():
    case = (
        _case()
        .answer_fact(
            field="employee_count",
            safe_fact_ref="safe-fact:employee-count:hash",
            actor_id="owner",
            now=_NOW,
        )
        .start_research(
            deep_agent_job_ref="deep-agent-job:81000000-0000-0000-0000-000000000001",
            now=_NOW,
        )
    )
    case = case.attach_artifact(
        DossierArtifact(
            1,
            "artifact:dossier:1",
            "mon03-dossier.v1",
            (("employee_count", "safe-fact:employee-count:hash"),),
            ("https://official.example/grant",),
            (),
            "policy-snapshot:1",
        ),
        now=_NOW,
    ).mark_ready_for_user_submission(actor_id="owner", now=_NOW)
    case = case.record_manual_submission(
        SubmissionAttestation("owner", _NOW, "bizinfo", "receipt-1", (), True),
        now=_NOW,
    ).record_supplement_request(
        request_ref="manual-supplement:1",
        questions=(
            DossierQuestion(
                "annual_revenue_krw",
                "reason:grant-eligibility:annual_revenue_krw",
                "safe-fact-schema:annual_revenue_krw.v1",
            ),
        ),
        now=_NOW,
    )

    assert case.state is DossierState.SUPPLEMENT_REQUESTED
    assert case.missing_facts == ("annual_revenue_krw",)
    assert (
        case.record_result(result_ref="grant-result:manual:1", now=_NOW).state
        is DossierState.RESULT_RECORDED
    )
