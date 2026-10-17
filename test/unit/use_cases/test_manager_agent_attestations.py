from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.manager_agent_attestations import (
    ManagerCompletionConfirmationService,
)
from src.domain.errors import InvalidValue, PermissionDenied


class Repository:
    def __init__(self):
        self.calls = []

    def review(self, identity, **values):
        self.calls.append((identity, values))
        return "review"

    def confirm(self, identity, **values):
        self.calls.append((identity, values))
        return "saved"


def setup(role="owner"):
    repository = Repository()
    identity = SimpleNamespace(tenant_id=str(uuid4()), actor_id=str(uuid4()), role=role)
    values = dict(
        store_id=str(uuid4()),
        case_id=str(uuid4()),
        accepted_snapshot_id=str(uuid4()),
        contract_hash="a" * 64,
        expected_case_version=3,
        confirmed=True,
        idempotency_key="human-confirmation-1",
    )
    return repository, identity, values, ManagerCompletionConfirmationService(repository)


@pytest.mark.security
@pytest.mark.parametrize("role", ["staff", "platform_service_account"])
def test_a_model_or_unapproved_human_cannot_write_a_confirmation(role):
    repository, identity, values, service = setup(role)
    with pytest.raises(PermissionDenied):
        service.confirm(identity, **values)
    assert repository.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"confirmed": 1},
        {"expected_case_version": True},
        {"expected_case_version": 0},
        {"contract_hash": "claim"},
        {"accepted_snapshot_id": "forged"},
        {"idempotency_key": ""},
    ],
)
def test_unbound_confirmation_does_not_reach_the_repository(change):
    repository, identity, values, service = setup()
    values.update(change)
    with pytest.raises(InvalidValue):
        service.confirm(identity, **values)
    assert repository.calls == []


def test_explicit_negative_confirmation_keeps_the_same_review_binding():
    repository, identity, values, service = setup()
    values["confirmed"] = False
    assert service.confirm(identity, **values) == "saved"
    assert repository.calls == [(identity, values)]


def test_original_store_manager_can_send_an_explicit_scoped_confirmation():
    repository, identity, values, service = setup("store_manager")
    assert service.confirm(identity, **values) == "saved"
    assert repository.calls == [(identity, values)]
