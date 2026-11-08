from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_interaction import MessageTaskInteractionResult, TaskInteraction
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue


def interaction() -> TaskInteraction:
    now = datetime.now(UTC)
    return TaskInteraction(
        tenant_id=str(uuid4()),
        store_id=str(uuid4()),
        case_id=str(uuid4()),
        owner_actor_id=str(uuid4()),
        mode="autonomous",
        source="task",
        version=1,
        updated_at=now,
        expires_at=now + timedelta(days=1),
    )


def test_message_receipt_cannot_report_another_tasks_or_older_current_choice():
    saved = interaction()
    current = saved.change("collaborative", expected_version=1, now=saved.updated_at)
    assert MessageTaskInteractionResult(saved, current, True).current == current
    with pytest.raises(InvalidValue):
        MessageTaskInteractionResult(saved, replace(current, case_id=str(uuid4())), True)
    with pytest.raises(InvalidValue):
        MessageTaskInteractionResult(current, saved, True)


def test_change_preserves_task_scope_and_requires_current_version():
    original = interaction()
    changed = original.change("collaborative", expected_version=1, now=original.updated_at)
    assert changed == replace(original, mode="collaborative", version=2)
    assert original.mode == "autonomous"
    with pytest.raises(ManagerContractConflict):
        changed.change("autonomous", expected_version=1, now=original.updated_at)


def test_expired_or_invalid_choice_cannot_change_execution():
    original = interaction()
    with pytest.raises(ManagerContractConflict):
        original.change("collaborative", expected_version=1, now=original.expires_at)
    with pytest.raises(InvalidValue):
        replace(original, mode="approval")
    with pytest.raises(InvalidValue):
        replace(original, version=True)


def test_feedback_wait_binds_artifact_and_mode_revision():
    original = interaction().change("collaborative", expected_version=1, now=datetime.now(UTC))
    waiting = original.request_feedback(
        "artifact:1",
        note_id=str(uuid4()),
        case_version=5,
        expected_version=original.version,
        now=original.updated_at,
    )
    assert waiting.feedback_artifact_ref == "artifact:1"
    assert (
        waiting.change("collaborative", expected_version=waiting.version, now=waiting.updated_at)
        is waiting
    )
    with pytest.raises(ManagerContractConflict):
        waiting.answer_feedback(
            "artifact:2", expected_version=waiting.version, now=waiting.updated_at
        )
    resumed = waiting.answer_feedback(
        "artifact:1", expected_version=waiting.version, now=waiting.updated_at
    )
    assert resumed.feedback_artifact_ref is None
    auto = waiting.change("autonomous", expected_version=waiting.version, now=waiting.updated_at)
    assert auto.feedback_artifact_ref is None
    with pytest.raises(ManagerContractConflict):
        auto.answer_feedback("artifact:1", expected_version=waiting.version, now=auto.updated_at)


def test_autonomous_does_not_wait_for_optional_feedback():
    original = interaction()
    with pytest.raises(ManagerContractConflict):
        original.request_feedback(
            "artifact:1",
            note_id=str(uuid4()),
            case_version=5,
            expected_version=original.version,
            now=original.updated_at,
        )


def test_child_inherits_the_current_choice_without_copying_its_parents_feedback_wait():
    original = interaction().change("collaborative", expected_version=1, now=datetime.now(UTC))
    waiting = original.request_feedback(
        "artifact:parent",
        note_id=str(uuid4()),
        case_version=5,
        expected_version=original.version,
        now=original.updated_at,
    )
    child_id = str(uuid4())
    expiry = waiting.updated_at + timedelta(minutes=10)
    child = waiting.for_child(child_id, now=waiting.updated_at, expires_at=expiry)
    assert child.case_id == child_id and child.mode == "collaborative"
    assert child.source == "inherited" and child.version == 1 and child.expires_at == expiry
    assert child.inherited_from_case_id == waiting.case_id
    assert child.inherited_from_version == waiting.version
    assert (
        child.feedback_artifact_ref is child.feedback_note_id is child.feedback_case_version is None
    )
    assert waiting.feedback_artifact_ref == "artifact:parent"
    assert (child.tenant_id, child.store_id, child.owner_actor_id) == (
        waiting.tenant_id,
        waiting.store_id,
        waiting.owner_actor_id,
    )


def test_existing_child_choice_stays_independent_when_parent_or_child_changes():
    original = interaction().change("collaborative", expected_version=1, now=datetime.now(UTC))
    child = original.for_child(
        str(uuid4()), now=original.updated_at, expires_at=original.expires_at
    )
    parent_changed = original.change(
        "autonomous", expected_version=original.version, now=original.updated_at
    )
    assert child.mode == "collaborative" and parent_changed.mode == "autonomous"
    changed = child.change("autonomous", expected_version=1, now=child.updated_at)
    assert changed.source == "task" and changed.version == 2
    assert changed.inherited_from_case_id is changed.inherited_from_version is None
    assert original.mode == "collaborative"


def test_inheritance_cannot_borrow_its_own_case_or_extend_retention():
    original = interaction()
    with pytest.raises(InvalidValue):
        original.for_child(
            original.case_id, now=original.updated_at, expires_at=original.expires_at
        )
    with pytest.raises(InvalidValue):
        original.for_child(str(uuid4()), now=original.updated_at, expires_at=original.updated_at)
    child = original.for_child(
        str(uuid4()),
        now=original.updated_at,
        expires_at=original.expires_at + timedelta(days=1),
    )
    assert child.expires_at == original.expires_at
    with pytest.raises(InvalidValue):
        replace(child, inherited_from_case_id=None)
