from __future__ import annotations

import hashlib
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace

import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.domain.interfaces.ports import (
    AgentDecision,
    ModelDecision,
    ModelResult,
    TokenBudget,
)
from src.infrastructure.agents.model_replay import (
    ModelReplayConflict,
    ModelReplayPending,
    PostgresInnerModelReplayStore,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.replay_gateway import ReplayModelGateway
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_model_request, make_model_usage, make_policy
from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "inner-replay-test"
_BINDING = "a" * 64


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )


def _run(app_conn_factory, scope_a):
    identity = make_identity(tenant_id=DB_TENANT_A, run_id=str(uuid.uuid4()))
    policy = make_policy(tenant_id=DB_TENANT_A)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope_a)
    with app_conn_factory() as conn:
        scope_a.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, "
            "lease_expires_at=now()+interval '5 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (_OWNER, identity.tenant_id, identity.run_id),
        )
    request = replace(
        make_model_request(request_id="inner:pg:1", identity=identity),
        lease_owner=_OWNER,
        run_version=0,
    )
    return request, policy


def _result(request_id: str) -> ModelResult:
    return ModelResult(
        request_id=request_id,
        decision=ModelDecision.EXECUTE,
        output_ref='{"raw":"provider text must not persist"}',
        structured_output=AgentDecision(
            "NO_ACTION", None, {}, ("fact:1",), "bounded decision"
        ),
        usage=make_model_usage(model_name="claude"),
    )


def _worker_scope(tenant_id: str = DB_TENANT_A) -> GucTenantScope:
    return GucTenantScope(
        tenant_id,
        actor_id=_OWNER,
        actor_role="platform_service_account",
    )


def test_pg_result_replays_across_store_instances_without_persisting_bearer_token(
    _seed, app_conn_factory, scope_a, pg_admin
) -> None:
    request, policy = _run(app_conn_factory, scope_a)
    store = PostgresInnerModelReplayStore(app_conn_factory)
    claim = store.claim(request, policy, _BINDING)
    assert claim.owner_token is not None
    saved = store.complete(
        request,
        policy,
        _BINDING,
        claim.owner_token,
        _result(request.request_id),
    )

    replayed = PostgresInnerModelReplayStore(app_conn_factory).claim(
        request, policy, _BINDING
    ).result

    assert replayed == saved
    with pytest.raises(ModelReplayConflict):
        store.claim(request, policy, "b" * 64)
    row = pg_admin.execute(
        "SELECT owner_token_digest,result_payload,result_digest "
        "FROM inner_model_results WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
        (request.identity.tenant_id, request.identity.run_id, request.request_id),
    ).fetchone()
    assert row is not None
    assert row["owner_token_digest"] == hashlib.sha256(
        claim.owner_token.encode("ascii")
    ).hexdigest()
    assert claim.owner_token not in json.dumps(dict(row), sort_keys=True)
    assert "provider text must not persist" not in json.dumps(
        row["result_payload"], sort_keys=True
    )
    assert len(row["result_digest"]) == 64


def test_outer_gateway_replays_completed_result_under_a_new_live_run_claim(
    _seed, app_conn_factory, scope_a
) -> None:
    request, policy = _run(app_conn_factory, scope_a)
    budget = TokenBudget(
        max_input_tokens=10_000,
        max_output_tokens=2_000,
        max_cost_krw=10_000,
    )

    class BaseGateway:
        calls = 0

        def complete(self, current_request, _policy, _budget):
            self.calls += 1
            return _result(current_request.request_id)

    first_base = BaseGateway()
    first_gateway = ReplayModelGateway(
        gateway=first_base,  # type: ignore[arg-type]
        replay_store=PostgresInnerModelReplayStore(app_conn_factory),
    )
    first = first_gateway.complete(request, policy, budget)

    replacement_owner = "outer-replay-worker-2"
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s,run_version=run_version+1,"
            "lease_expires_at=now()+interval '5 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (replacement_owner, request.identity.tenant_id, request.identity.run_id),
        )
    replay_request = replace(
        request,
        lease_owner=replacement_owner,
        run_version=request.run_version + 1,
    )

    class ForbiddenGateway(BaseGateway):
        def complete(self, *_args, **_kwargs):
            raise AssertionError("completed outer model result must not call the provider")

    replayed = ReplayModelGateway(
        gateway=ForbiddenGateway(),  # type: ignore[arg-type]
        replay_store=PostgresInnerModelReplayStore(app_conn_factory),
    ).complete(replay_request, policy, budget)

    assert replayed == first
    assert first_base.calls == 1


@pytest.mark.parametrize(
    "statement,params",
    [
        (
            "SELECT owner_token_digest FROM inner_model_results "
            "WHERE tenant_id=%s AND run_id=%s",
            lambda request: (request.identity.tenant_id, request.identity.run_id),
        ),
        (
            "INSERT INTO inner_model_results("
            "tenant_id,run_id,request_id,binding_digest,owner_token_digest,status"
            ") VALUES (%s,%s,'forged',%s,%s,'pending')",
            lambda request: (
                request.identity.tenant_id,
                request.identity.run_id,
                "c" * 64,
                "d" * 64,
            ),
        ),
        (
            "UPDATE inner_model_results SET owner_token_digest=%s "
            "WHERE tenant_id=%s AND run_id=%s",
            lambda request: (
                "e" * 64,
                request.identity.tenant_id,
                request.identity.run_id,
            ),
        ),
    ],
)
def test_app_role_cannot_read_owner_digest_or_use_direct_table_dml(
    _seed, app_conn_factory, scope_a, statement, params
) -> None:
    request, policy = _run(app_conn_factory, scope_a)
    PostgresInnerModelReplayStore(app_conn_factory).claim(request, policy, _BINDING)

    with app_conn_factory() as conn, pytest.raises(InsufficientPrivilege):
        _worker_scope().apply(conn)
        conn.execute(statement, params(request))


def test_app_role_has_zero_direct_replay_table_privileges(_seed, pg_admin) -> None:
    rows = pg_admin.execute(
        "SELECT privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee='app' AND table_schema='public' "
        "AND table_name='inner_model_results'"
    ).fetchall()

    assert rows == []


def test_security_definer_claim_rejects_cross_tenant_worker_scope(
    _seed, app_conn_factory, scope_a
) -> None:
    request, policy = _run(app_conn_factory, scope_a)

    with app_conn_factory() as conn, pytest.raises(InsufficientPrivilege):
        _worker_scope(DB_TENANT_B).apply(conn)
        conn.execute(
            "SELECT * FROM app.claim_inner_model_result("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                request.identity.tenant_id,
                request.identity.run_id,
                request.request_id,
                _BINDING,
                "f" * 64,
                Jsonb(asdict(request.identity)),
                Jsonb(asdict(policy)),
                _OWNER,
                request.run_version,
            ),
        )


def test_stale_worker_cannot_complete_after_run_claim_changes(
    _seed, app_conn_factory, scope_a, pg_admin
) -> None:
    request, policy = _run(app_conn_factory, scope_a)
    store = PostgresInnerModelReplayStore(app_conn_factory)
    claim = store.claim(request, policy, _BINDING)
    assert claim.owner_token is not None
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner='replacement-worker',run_version=run_version+1 "
        "WHERE tenant_id=%s AND run_id=%s",
        (request.identity.tenant_id, request.identity.run_id),
    )

    with pytest.raises(ModelReplayConflict, match="completion was rejected"):
        store.complete(
            request,
            policy,
            _BINDING,
            claim.owner_token,
            _result(request.request_id),
        )

    row = pg_admin.execute(
        "SELECT status,result_payload FROM inner_model_results "
        "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
        (request.identity.tenant_id, request.identity.run_id, request.request_id),
    ).fetchone()
    assert row == {"status": "pending", "result_payload": None}


def test_pg_concurrent_claim_has_exactly_one_provider_owner(
    _seed, app_conn_factory, scope_a
) -> None:
    request, policy = _run(app_conn_factory, scope_a)
    store = PostgresInnerModelReplayStore(app_conn_factory)

    def claim() -> str:
        try:
            value = store.claim(request, policy, "c" * 64)
        except ModelReplayPending:
            return "pending"
        return "owner" if value.owner_token else "replay"

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(lambda _: claim(), range(6)))

    assert outcomes.count("owner") == 1
    assert outcomes.count("pending") == 5
