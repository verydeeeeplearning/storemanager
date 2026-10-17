"""Recovery may never replace the producer's original acting role with a stronger role."""

from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups


class Connection:
    def __init__(self, metadata):
        self.metadata = metadata

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return nullcontext()

    def cursor(self, **kwargs):
        return self

    def execute(self, *args):
        return self

    def fetchall(self):
        return [self.metadata]


@pytest.fixture
def recovery(monkeypatch):
    tenant_id, actor_id, store_id = (str(uuid4()) for _ in range(3))
    metadata = dict(
        snapshot_id=str(uuid4()),
        case_id=str(uuid4()),
        store_id=store_id,
        accepted_by=actor_id,
        role="store_manager",
    )
    actual = ConversationAccess(tenant_id, actor_id, frozenset({store_id}), "store_manager")
    requested, activated = [], []
    adapter = PostgresManagerAgentFollowups.__new__(PostgresManagerAgentFollowups)
    adapter._connect = lambda: Connection(metadata)

    def resolve(identity):
        requested.append(identity)
        return adapter.actual

    adapter.actual = actual
    adapter._sources = SimpleNamespace(_access=SimpleNamespace(resolve=resolve))
    adapter.activate_accepted_check_in_transaction = lambda cur, **args: (
        activated.append(args) or "actual-commitment"
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.GucTenantScope.apply",
        lambda *args: None,
    )
    return adapter, metadata, requested, activated


def test_original_producer_role_is_the_only_recovery_identity(recovery):
    adapter, metadata, requested, activated = recovery
    result = adapter.activate_pending_checks(adapter.actual.tenant_id)
    assert result == ((metadata["snapshot_id"], "registered"),)
    assert len(requested) == len(activated) == 1
    assert requested[0].role == activated[0]["access"].role == "store_manager"


@pytest.mark.parametrize("change", ["role", "actor", "tenant", "store"])
def test_stale_or_forged_lookup_access_cannot_activate_the_check(recovery, change):
    adapter, metadata, requested, activated = recovery
    tenant_id = adapter.actual.tenant_id
    replacements = {
        "role": {"role": "owner"},
        "actor": {"actor_id": str(uuid4())},
        "tenant": {"tenant_id": str(uuid4())},
        "store": {"authorized_store_ids": frozenset({str(uuid4())})},
    }
    adapter.actual = replace(adapter.actual, **replacements[change])
    assert adapter.activate_pending_checks(tenant_id) == ((metadata["snapshot_id"], "failed"),)
    assert len(requested) == 1 and activated == []


def test_revoked_original_role_is_not_retried_as_owner_or_hq(recovery):
    adapter, metadata, requested, activated = recovery

    def denied(identity):
        requested.append(identity)
        raise PermissionDenied("original role has been revoked")

    adapter._sources._access.resolve = denied
    assert adapter.activate_pending_checks(adapter.actual.tenant_id) == (
        (metadata["snapshot_id"], "failed"),
    )
    assert [identity.role for identity in requested] == ["store_manager"]
    assert activated == []
