from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.infrastructure.api.manager import PostgresManagerService, create_manager_router
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from test.manager_case_support import make_case_change
from test.unit.application.test_manager_instruction_conflicts import head, proposal
from test.unit.domain.test_manager_instruction_conflicts import TENANT, authority


class Repository:
    def record(self, identity, command):
        self.seen = (identity, command)
        return head((proposal(20, authority(10)),))

    def head(self, identity, case_id):
        return head((proposal(20, authority(10)),))


def client(repository):
    def no_database():
        pytest.fail("closed request routes must use the injected repository")

    service = PostgresManagerService(no_database, instruction_conflicts=repository)
    app = FastAPI()
    app.include_router(
        create_manager_router(
            identity_resolver=lambda _: ProductIdentity(TENANT, str(UUID(int=10)), "owner"),
            service=service,
        )
    )
    return TestClient(app, headers={"Authorization": "Bearer synthetic"})


def body(**changes):
    return dict(
        expected_case_version=7,
        expected_head_version=0,
        assignee_ref=str(UUID(int=30)),
        idempotency_key="reassign:synthetic",
        **changes,
    )


def test_authenticated_route_derives_closed_command_and_exposes_no_resolution_authority():
    repository = Repository()
    response = client(repository).post(
        f"/v1/manager/cases/{UUID(int=4)}/reassign-requests", json=body()
    )
    assert response.status_code == 200
    identity, command = repository.seen
    assert identity.actor_id == str(UUID(int=10))
    assert command.assignee_ref == str(UUID(int=30))
    assert response.json()["affected_action"] == "reassign_case"
    assert response.json()["resolution_available"] is False
    assert response.json()["request_refs"] == [f"command:{UUID(int=20)}:v1"]


@pytest.mark.parametrize(
    "extra",
    [
        {"owner_kind": "owner"},
        {"desired_hash": "a" * 64},
        {"policy": {"allow": True}},
        {"reason": "private employee reason"},
    ],
)
def test_caller_cannot_supply_authority_policy_hash_or_private_reason(extra):
    response = client(Repository()).post(
        f"/v1/manager/cases/{UUID(int=4)}/reassign-requests", json=body(**extra)
    )
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["get", "post"])
def test_unconfigured_repository_fails_closed_without_database_access(method):
    configured = client(None)
    call = getattr(configured, method)
    kwargs = {"json": body()} if method == "post" else {}
    response = call(f"/v1/manager/cases/{UUID(int=4)}/reassign-requests", **kwargs)
    assert response.status_code == 503
    assert response.json()["detail"] == "manager_instruction_conflicts_not_configured"


def test_head_cas_conflict_returns_409_without_replacing_original():
    class Stale(Repository):
        def record(self, identity, command):
            raise ManagerContractConflict("stale head")

    response = client(Stale()).post(
        f"/v1/manager/cases/{UUID(int=4)}/reassign-requests", json=body()
    )
    assert response.status_code == 409


class MemoryTransaction:
    def __init__(self, database):
        self.database = database

    def __enter__(self):
        self.original = self.database.case
        return self

    def __exit__(self, kind, value, trace):
        if kind is not None:
            self.database.case = self.original


class MemoryConnection:
    def __init__(self, case):
        self.case = case
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def transaction(self):
        return MemoryTransaction(self)

    def cursor(self, **kwargs):
        return self


class CaseRepository(PostgresManagerCaseRepository):
    def __init__(self, database):
        super().__init__(lambda: database)
        self.database = database

    def lock_in_transaction(self, cur, case_id, scope, *, store_id):
        self.database.calls.append("lock_current")
        return self.database.case

    def compare_and_set_in_transaction(self, cur, change, expected, scope, *, store_id):
        self.database.calls.append("case_cas")
        if self.database.case.version == expected:
            self.database.case = change.case
        return self.database.case


def case_boundary():
    change = make_case_change(TENANT, str(UUID(int=2)))
    db = MemoryConnection(change.case)
    next_change = replace(change, case=replace(change.case, version=2))
    return db, CaseRepository(db), next_change, SimpleNamespace(apply=lambda _: None)


def test_live_hold_precedes_case_cas_and_preserves_snapshot():
    database, repo, change, scope = case_boundary()

    def held(cur, current):
        database.calls.append("hold")
        assert current.version == 1
        raise ManagerContractConflict("action held")

    with pytest.raises(ManagerContractConflict):
        repo.compare_and_set(change, 1, scope, store_id=change.case.store_id, before=held)
    assert database.calls == ["lock_current", "hold"]
    assert database.case.version == 1


def test_receipt_failure_rolls_back_case_update_in_same_wrapper_transaction():
    database, repo, change, scope = case_boundary()

    def fail_receipt(cur, updated):
        assert cur is database and updated.version == 2
        raise ManagerContractConflict("receipt CAS failed")

    with pytest.raises(ManagerContractConflict):
        repo.compare_and_set(
            change,
            1,
            scope,
            store_id=change.case.store_id,
            before=lambda cur, current: database.calls.append("authorize_live"),
            then=fail_receipt,
        )
    assert database.calls == ["lock_current", "authorize_live", "case_cas"]
    assert database.case.version == 1


def test_old_version_historical_replay_skips_only_new_live_hold_hook():
    database, repo, change, scope = case_boundary()
    database.case = replace(database.case, version=3)
    result = repo.compare_and_set(
        change,
        1,
        scope,
        store_id=change.case.store_id,
        before=lambda *_: pytest.fail("historical replay evaluated live proposal"),
    )
    assert result.version == 3 and database.calls == ["lock_current", "case_cas"]
