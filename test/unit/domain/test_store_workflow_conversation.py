"""Workflow context cannot become a Task choice or a caller-supplied run identity."""

from uuid import uuid4

import pytest
from pydantic import ValidationError
from src.domain.entities.manager_conversation_draft import PendingConversationSend
from src.domain.errors import InvalidValue
from src.infrastructure.api.manager_conversations import ManagerConversationMessageBody


def context():
    return {
        "selected_store_id": str(uuid4()),
        "selected_workflow_id": str(uuid4()),
        "expected_workflow_revision": 1,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"selected_workflow_id": None},
        {"expected_workflow_revision": None},
        {"expected_workflow_revision": True},
        {"selected_store_id": None},
        {"target_case_id": str(uuid4())},
        {"interaction_mode": "autonomous"},
        {"interaction_choice_required": True},
    ],
)
def test_store_workflow_context_is_paired_and_exclusive(change):
    with pytest.raises(InvalidValue):
        PendingConversationSend(
            str(uuid4()), "send-one", "이 업무를 수정해 주세요", 1, **{**context(), **change}
        )


def test_store_workflow_message_api_forbids_caller_run_id():
    body = {
        "client_message_id": str(uuid4()),
        "message": "업무를 수정해 주세요",
        "expected_version": 1,
        **context(),
    }
    assert ManagerConversationMessageBody.model_validate(body).expected_workflow_revision == 1
    with pytest.raises(ValidationError):
        ManagerConversationMessageBody.model_validate({**body, "workflow_run_id": str(uuid4())})
