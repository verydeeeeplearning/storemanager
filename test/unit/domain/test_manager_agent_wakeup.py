"""PLAN_70 P1/P6: server scope and one run per durable wake source."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_wakeup import (
    ManagerAgentWakeup,
    ManagerAgentWakeupKind,
    select_manager_wakeup_store,
)
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied


def wakeup(**changes):
    now = datetime.now(UTC)
    values = dict(
        tenant_id=str(uuid4()),
        kind=ManagerAgentWakeupKind.MESSAGE,
        source_id=str(uuid4()),
        acting_for_actor_id=str(uuid4()),
        acting_for_role="owner",
        store_id=str(uuid4()),
        conversation_id=str(uuid4()),
        source_sha256="a" * 64,
        prepared_at=now,
        expires_at=now + timedelta(hours=1),
    )
    values.update(changes)
    return ManagerAgentWakeup(**values)


def test_message_identity_is_source_bound_and_has_no_worker_generation():
    value = wakeup()
    assert value.idempotency_key == f"manager-agent:message:{value.source_id}"
    assert (
        value.run_id == replace(value, prepared_at=value.prepared_at + timedelta(seconds=1)).run_id
    )
    assert value.run_id != replace(value, tenant_id=str(uuid4())).run_id


@pytest.mark.parametrize(
    "kind", [ManagerAgentWakeupKind.SCHEDULED, ManagerAgentWakeupKind.RESPONSIBILITY_ROUND]
)
def test_different_occurrences_are_different_runs(kind):
    value = wakeup(
        kind=kind,
        conversation_id=None,
        subject_id=str(uuid4()),
        occurrence_key="2026-10-09T09:00:00+09:00",
    )
    assert value.run_id != replace(value, occurrence_key="2026-10-10T09:00:00+09:00").run_id
    with pytest.raises(InvalidValue):
        replace(value, occurrence_key=None)


def test_one_receipt_can_wake_distinct_cases_once_each():
    value = wakeup(
        kind=ManagerAgentWakeupKind.SOURCE_RECEIPT, conversation_id=None, subject_id=str(uuid4())
    )
    assert value.run_id != replace(value, subject_id=str(uuid4())).run_id


@pytest.mark.parametrize(
    "changes",
    [
        {"store_id": None},
        {"source_sha256": "invalid"},
        {"acting_for_role": "staff"},
        {"conversation_id": None},
        {"expires_at": datetime(2026, 1, 1)},
    ],
)
def test_invalid_or_unscoped_input_is_rejected(changes):
    with pytest.raises(InvalidValue):
        wakeup(**changes)


def test_single_store_is_selected_and_multi_store_requires_server_verified_choice():
    value = wakeup()
    other_store = str(uuid4())
    access = ConversationAccess(
        value.tenant_id,
        value.acting_for_actor_id,
        frozenset({value.store_id, other_store}),
        "owner",
    )
    assert select_manager_wakeup_store((value.store_id,), access) == value.store_id
    assert select_manager_wakeup_store((value.store_id, other_store), access) is None
    assert (
        select_manager_wakeup_store(
            (value.store_id, other_store), access, selected_store_id=other_store
        )
        == other_store
    )
    with pytest.raises(PermissionDenied):
        select_manager_wakeup_store((value.store_id,), access, selected_store_id=other_store)
    with pytest.raises(PermissionDenied):
        select_manager_wakeup_store(
            (value.store_id,), replace(access, authorized_store_ids=frozenset())
        )
