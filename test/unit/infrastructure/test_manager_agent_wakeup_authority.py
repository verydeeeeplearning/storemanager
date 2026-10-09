"""The source callback rejects a forged service, submitter, scope or frozen input."""

from copy import deepcopy
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups


@pytest.fixture
def frozen():
    now = datetime.now(UTC)
    value = ManagerAgentWakeup(
        tenant_id=str(uuid4()),
        kind=ManagerAgentWakeupKind.MESSAGE,
        source_id=str(uuid4()),
        acting_for_actor_id=str(uuid4()),
        acting_for_role="owner",
        store_id=str(uuid4()),
        conversation_id=str(uuid4()),
        source_sha256="a" * 64,
        prepared_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    principal = SimpleNamespace(
        principal_id=str(uuid4()), credential_version="v1", revocation_epoch=1
    )
    row = {
        "runtime_identity": {
            "tenant_id": value.tenant_id,
            "store_id": value.store_id,
            "run_id": value.run_id,
            "actor_id": principal.principal_id,
            "actor_role": "platform_service_account",
            "auth_type": "platform_service_account",
            "caller_actor_id": value.acting_for_actor_id,
            "authority_context": PostgresManagerAgentWakeups._authority(value, principal),
        }
    }
    return value, principal, row


def test_exact_frozen_source_and_server_principal_are_allowed(frozen):
    value, principal, row = frozen
    assert PostgresManagerAgentWakeups._require_identity(row, value, principal) is None
    assert value.source_sha256 == asdict(value)["source_sha256"]


@pytest.mark.security
@pytest.mark.parametrize(
    "field",
    ["tenant_id", "store_id", "run_id", "actor_id", "actor_role", "auth_type", "caller_actor_id"],
)
def test_each_authority_axis_is_required(frozen, field):
    value, principal, row = frozen
    changed = deepcopy(row)
    changed["runtime_identity"][field] = "forged"
    with pytest.raises(PermissionDenied):
        PostgresManagerAgentWakeups._require_identity(changed, value, principal)


@pytest.mark.security
@pytest.mark.parametrize(
    "field",
    [
        "acting_for_role",
        "manager_message_id",
        "manager_input_sha256",
        "service_credential_version",
        "service_revocation_epoch",
    ],
)
def test_source_and_service_context_cannot_be_changed_or_deleted(frozen, field):
    value, principal, row = frozen
    changed = deepcopy(row)
    del changed["runtime_identity"]["authority_context"][field]
    with pytest.raises(PermissionDenied):
        PostgresManagerAgentWakeups._require_identity(changed, value, principal)


def test_missing_graph_run_cannot_restore_a_source(frozen):
    value, principal, _ = frozen
    with pytest.raises(PermissionDenied):
        PostgresManagerAgentWakeups._require_identity(None, value, principal)
