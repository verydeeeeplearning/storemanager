"""Manual order is authored data, not an incidental lexicographic UUID order."""

from datetime import UTC, datetime

from src.domain.entities.operation_session import EvidenceKind, OperationEvidenceRule
from src.domain.entities.work_plan_draft import (
    ManualItemDraft,
    ManualWorkPlanBody,
    WorkPlanDraft,
    WorkPlanReview,
)


def _draft():
    return WorkPlanDraft(
        tenant_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        draft_id="dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        template_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        store_id=None,
        base_version=0,
        revision=1,
        created_by="hq-author",
        body=ManualWorkPlanBody(
            operation_kind="open",
            timezone="Asia/Seoul",
            calendar_rule="daily",
            items=tuple(
                ManualItemDraft(
                    item_id=item_id,
                    label=label,
                    required_role="staff",
                    due_offset_minutes=30,
                    severity_on_miss="warning",
                    privacy_class="internal",
                    evidence_rule=OperationEvidenceRule(
                        allowed_kinds=(EvidenceKind.ACKNOWLEDGMENT,),
                        minimum_count=1,
                        acknowledgment_required=True,
                    ),
                )
                for item_id, label in [("z-first", "First"), ("a-second", "Second")]
            ),
        ),
    )


def test_manual_candidate_keeps_the_persisted_body_order():
    draft = _draft()
    plan = draft.candidate(effective_from=datetime(2026, 9, 9, tzinfo=UTC))
    assert [item.item_id for item in plan.items] == ["z-first", "a-second"]
    assert [item.item_id for item in draft.body.items] == ["z-first", "a-second"]


def test_new_review_marks_authored_order_in_its_immutable_digest():
    draft = _draft()
    plan = draft.candidate(effective_from=datetime(2026, 9, 9, tzinfo=UTC))
    review = WorkPlanReview(
        draft=draft,
        plan=plan,
        notification_store_ids=("aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa",),
        reviewed_by="hq-author",
    )
    assert review.payload()["item_order"] == "authored"
