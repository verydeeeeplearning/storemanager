from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.postgres_dispatch import PostgresDispatchQueue


def test_candidates_and_poll_markers_use_current_scope_and_keep_local_claim_race_closed():
    tenant, actor, run = (str(uuid4()) for _ in range(3))
    seen = []

    class Cursor:
        def execute(self, sql, params):
            seen.append((sql, params))

        def fetchall(self):
            return [{"run_id": run}]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Connection:
        def cursor(self, **kwargs):
            return Cursor()

        def execute(self, sql, params):
            seen.append((sql, params))

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def connect():
        yield Connection()

    scope = SimpleNamespace(tenant_id=tenant, apply=lambda conn: seen.append(("scope", tenant)))
    queue = PostgresDispatchQueue(
        connect=connect,
        scope=scope,
        identity_for=lambda row: ProductIdentity(tenant, actor, "owner"),
    )
    item = queue.pending(7)[0]
    queue.observed(item)
    assert [entry[0] for entry in seen if entry[0] == "scope"] == ["scope", "scope"]
    query = seen[1][0]
    assert "execution_backend='langsmith'" in query
    assert "status='created'" in query and "lease_owner IS NULL" in query
    assert "last_polled_at" in query and "ORDER BY" in query
    assert seen[-1][1] == (tenant, run)


def test_queue_cannot_return_a_different_tenant():
    # The canonical identity resolver is validated before a candidate is returned.
    from src.infrastructure.agent_execution.dispatch import AgentWork

    item = AgentWork(ProductIdentity(str(uuid4()), str(uuid4()), "owner"), str(uuid4()))
    queue = PostgresDispatchQueue(
        connect=lambda: None,
        scope=SimpleNamespace(tenant_id=str(uuid4())),
        identity_for=lambda row: item.identity,
    )
    with pytest.raises(PermissionDenied):
        queue.observed(item)
