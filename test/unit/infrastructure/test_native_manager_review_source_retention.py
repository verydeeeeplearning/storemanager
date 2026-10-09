"""Private metadata uses the locked current source expiry, not a copied draft TTL."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.autonomous_manager_intents import (
    _require_private_review_source,
)
from test.unit.domain.test_manager_intent_contracts import draft


@pytest.mark.parametrize("expiry", [None, "past", "equal", "future"])
def test_current_source_missing_or_expired_is_rejected_after_the_lock(expiry):
    now = datetime.now(UTC)
    value = draft()
    source_expiry = (
        now - timedelta(seconds=1)
        if expiry == "past"
        else now
        if expiry == "equal"
        else now + timedelta(seconds=1)
    )

    class Cursor:
        def __init__(self):
            self.rows = [None if expiry is None else {"expires_at": source_expiry}, {"now": now}]
            self.statements = []

        def execute(self, sql, args=()):
            self.statements.append((sql, args))

        def fetchone(self):
            return self.rows.pop(0)

    cur = Cursor()
    access = SimpleNamespace(tenant_id=value.payload.scope.tenant_id, actor_id=value.owner_actor_id)
    if expiry == "future":
        _require_private_review_source(cur, value, access)
    else:
        with pytest.raises(PermissionDenied):
            _require_private_review_source(cur, value, access)
    assert "FOR SHARE OF m,c" not in cur.statements[0][0]
    assert cur.statements[0][1] == (
        value.payload.scope.tenant_id,
        value.conversation_id,
        value.source_message_id,
        value.owner_actor_id,
    )


@pytest.mark.parametrize("expired_conversation", [False, True])
def test_native_metadata_locks_canonical_mutable_conversation_and_rechecks_its_db_expiry(
    monkeypatch, expired_conversation
):
    from src.infrastructure.persistence import autonomous_manager_intents as module

    now = datetime.now(UTC)
    value = draft(producer_run_id="11111111-1111-4111-8111-111111111111", producer_run_version=1)
    value = replace(
        value,
        payload=replace(
            value.payload,
            tool_arguments={
                "autonomous_declaration": {"completion_conditions": []},
            },
        ),
    )

    class Cursor:
        def __init__(self):
            self.rows = [{"expires_at": now + timedelta(hours=1)}, None, {"goal_title": None}]

        def execute(self, sql, args=()):
            pass

        def fetchone(self):
            return self.rows.pop(0)

    cur = Cursor()
    checked = []

    class Processing:
        @contextmanager
        def _session(self, access):
            yield cur

        def _load(self, cursor, conversation_id, access, **kwargs):
            checked.append(kwargs)
            return SimpleNamespace(
                expires_at=now if expired_conversation else now + timedelta(hours=1)
            )

    repo = module.PostgresAutonomousManagerIntents.__new__(module.PostgresAutonomousManagerIntents)
    repo._processing = Processing()
    monkeypatch.setattr(module, "_current", lambda *_: value)
    monkeypatch.setattr(module, "db_now", lambda *_: now)
    monkeypatch.setattr(repo, "_actor", lambda *_: None)
    access = SimpleNamespace(tenant_id=value.payload.scope.tenant_id, actor_id=value.owner_actor_id)
    if expired_conversation:
        with pytest.raises(PermissionDenied):
            repo.review_details((value,), access, now=now)
    else:
        assert (
            repo.review_details((value,), access, now=now)[
                value.intent_id
            ].declared_completion_conditions
            == ()
        )
    assert checked[0]["lock"] is True
