"""Private runtime metadata keeps a published answer separate from run completion."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_message_run_read import PostgresManagerMessageRunRead


@pytest.fixture
def stored(monkeypatch):
    now = datetime.now(UTC)
    value = ManagerAgentWakeup(
        tenant_id=str(uuid4()),
        source_id=str(uuid4()),
        kind=ManagerAgentWakeupKind.MESSAGE,
        acting_for_actor_id=str(uuid4()),
        acting_for_role="owner",
        store_id=str(uuid4()),
        source_sha256="a" * 64,
        prepared_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(minutes=4),
        conversation_id=str(uuid4()),
    )
    principal = SimpleNamespace(
        principal_id=str(uuid4()), credential_version="v1", revocation_epoch=1
    )
    row = asdict(value)
    row.update(
        message_id=value.source_id,
        run_id=value.run_id,
        run_status="running",
        capability="mgr01",
        execution_mode="live",
        receipt_status="completed",
        message_hash=value.source_sha256,
        source_hash=value.source_sha256,
        source_created_at=now - timedelta(seconds=2),
        source_expires_at=now + timedelta(hours=1),
        selected_store_id=None,
        runtime_identity={
            "tenant_id": value.tenant_id,
            "store_id": value.store_id,
            "run_id": value.run_id,
            "actor_id": principal.principal_id,
            "actor_role": "platform_service_account",
            "auth_type": "platform_service_account",
            "caller_actor_id": value.acting_for_actor_id,
            "authority_context": PostgresManagerAgentWakeups._authority(value, principal),
        },
    )
    access = ConversationAccess(
        value.tenant_id, value.acting_for_actor_id, frozenset({value.store_id}), "owner"
    )
    statements = []

    class Cursor:
        def execute(self, sql, params):
            statements.append((sql, params))

        def fetchall(self):
            return repository.rows

    class Repository:
        rows = [row]

        @contextmanager
        def _session(self, caller):
            assert caller is access
            yield Cursor()

        def _load(self, cur, conversation_id, caller, *, now):
            if not caller.authorized_store_ids:
                raise PermissionDenied("private scope is unavailable")
            assert conversation_id == value.conversation_id
            return SimpleNamespace(
                status="active",
                store_ids=(value.store_id,),
                expires_at=now + timedelta(hours=1),
            )

    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_message_run_read.db_now", lambda cur: now
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_message_run_read.resolve_platform_service_principal_from_cursor",
        lambda cur, tenant: principal,
    )
    repository = Repository()
    reader = PostgresManagerMessageRunRead(repository, input_ttl_seconds=300)
    return reader, row, value, access, now, statements


def read(stored):
    reader, _, value, access, now, _ = stored
    return reader.running_message_ids(
        value.conversation_id, access, message_ids=(value.source_id,), now=now
    )


def test_completed_receipt_with_live_bound_run_is_still_running_without_body_reads(stored):
    _, row, value, _, _, statements = stored
    before = deepcopy(row)
    assert read(stored) == frozenset({value.source_id})
    assert row == before and row["receipt_status"] == "completed"
    assert statements
    assert all("c.body" not in sql and "c.*" not in sql for sql, _ in statements)


@pytest.mark.parametrize("status", sorted(TERMINAL_STATES))
def test_terminal_run_does_not_keep_polling(stored, status):
    stored[1]["run_status"] = status
    assert read(stored) == frozenset()


@pytest.mark.parametrize("field", ["expires_at", "source_expires_at", "source_created_at"])
def test_current_source_expiry_does_not_keep_polling(stored, field):
    row, now = stored[1], stored[4]
    row[field] = now - (
        timedelta(seconds=301) if field == "source_created_at" else timedelta(milliseconds=1)
    )
    assert read(stored) == frozenset()


@pytest.mark.parametrize(
    "field", ["acting_for_actor_id", "store_id", "message_hash", "source_hash"]
)
def test_current_binding_cannot_acquire_another_private_scope(stored, field):
    stored[1][field] = str(uuid4()) if field.endswith("id") else "b" * 64
    with pytest.raises(PermissionDenied):
        read(stored)


def test_rotated_service_credential_cannot_report_a_live_run(stored):
    stored[1]["runtime_identity"]["authority_context"]["service_credential_version"] = "old"
    with pytest.raises(PermissionDenied):
        read(stored)


def test_missing_legacy_source_or_binding_is_false(stored):
    stored[0]._conversations.rows = []
    assert read(stored) == frozenset()


def test_scope_is_required_even_for_an_empty_message_page(stored):
    reader, _, value, access, now, _ = stored

    # The fake session only asserts object identity; replace its scope in place
    # by rebinding the repository's guard to the empty current access.
    @contextmanager
    def session(caller):
        yield None

    reader._conversations._session = session
    with pytest.raises(PermissionDenied):
        reader.running_message_ids(
            value.conversation_id,
            replace(access, authorized_store_ids=frozenset()),
            message_ids=(),
            now=now,
        )


def test_unbounded_page_or_naive_clock_is_refused_before_reading(stored):
    reader, _, value, access, now, _ = stored
    with pytest.raises(InvalidValue):
        reader.running_message_ids(
            value.conversation_id, access, message_ids=(value.source_id,) * 101, now=now
        )
    with pytest.raises(InvalidValue):
        reader.running_message_ids(
            value.conversation_id, access, message_ids=(), now=now.replace(tzinfo=None)
        )
