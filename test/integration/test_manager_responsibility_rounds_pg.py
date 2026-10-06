"""Actual default tick consumes a reviewed finite parent into genuine child work."""

import time
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.services.manager_responsibility_round import ResponsibilityRound, open_round_case
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
    decode_parent_snapshot,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerWakeupClaims
from src.infrastructure.persistence.manager_worker_heartbeat import record_manager_worker_heartbeat
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import _artifacts, _count
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recurring_acceptance_pg import accepted_parent
from test.integration.test_manager_recurring_acceptance_pg import declared_window as declared_window
from test.integration.test_manager_recurring_acceptance_pg import recurring_api as recurring_api

pytestmark = [pytest.mark.integration, pytest.mark.security]

ACTIVE_PARENT_WAKEUPS = (
    "SELECT * FROM agent_wakeup_commitments WHERE subject_kind='responsibility' AND status='active'"
)


def default_worker(value, admin_conn_factory):
    runner = build_tick_runtime(
        app_factory=value["env"]["app"],
        admin_factory=admin_conn_factory,
        model_gateway=value["gateway"],
        dispatcher=lambda ref: ref,
        artifact_resolver=_artifacts(),
        worker_id="synthetic-parent-round",
    )
    assert runner is not None
    return runner


def test_default_tick_creates_one_genuine_child_for_the_original_latest_reviewed_slot(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, snapshot = accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    report = runner()
    env = value["env"]
    children = env["admin"].execute("SELECT * FROM manager_cases").fetchall()
    assert len(children) == 1, report
    [child] = children
    assert child["source_type"] == "manager_responsibility"
    assert child["goal_ref"] == "accepted-responsibility:" + str(snapshot["snapshot_id"])
    assert child["lifecycle"] != "resolved"
    [round_value] = env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall()
    assert round_value["responsibility_id"] == parent["responsibility_id"]
    assert round_value["case_id"] == child["case_id"] and round_value["ordinal"] == 0
    assert round_value["stop_epoch"] == 0
    assert round_value["slot_at"] == datetime.fromisoformat(env["recurring_terms"]["starts_at"])
    [promise] = env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall()
    assert promise["commitment_id"] != first["commitment_id"]
    assert promise["due_at"] == round_value["slot_at"] + timedelta(seconds=86400)
    assert (
        env["admin"]
        .execute("SELECT payload->>'completion_ref' value FROM agent_responsibilities")
        .fetchone()["value"]
        is None
    )
    assert value["gateway"].stages == ["interpret", "plan"]
    before = env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall()
    runner()
    assert env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall() == before
    assert len(env["admin"].execute("SELECT * FROM manager_cases").fetchall()) == 1


@pytest.mark.parametrize("declared_window", [1], indirect=True)
def test_default_tick_preserves_a_real_future_reservation_without_early_child_or_model_call(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, _ = accepted_parent(value, "SCHEDULED")
    default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert env["admin"].execute("SELECT * FROM manager_cases").fetchall() == []
    [current] = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall()
    assert current == parent
    assert env["admin"].execute("SELECT * FROM agent_wakeup_commitments").fetchall() == [first]
    assert value["gateway"].stages == ["interpret", "plan"]


def test_lost_current_acceptor_cannot_read_sources_or_create_a_parent_round(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, _ = accepted_parent(value, "ACTIVE")
    env = value["env"]
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    report = default_worker(value, admin_conn_factory)()
    claims = (
        env["admin"]
        .execute(
            "SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s", (first["commitment_id"],)
        )
        .fetchall()
    )
    assert len(claims) == 1, report
    assert claims[0]["status"] == "attention" and claims[0]["error_code"] == "owner_access_lost"
    assert env["admin"].execute("SELECT * FROM manager_cases").fetchall() == []
    [current] = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall()
    assert current == parent and current["payload"]["completion_ref"] is None
    assert value["gateway"].stages == ["interpret", "plan"]


@pytest.mark.parametrize("declared_window", [-6], indirect=True)
def test_the_last_reviewed_slot_opens_its_child_and_closes_the_parent_wakeup(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    [round_value] = env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall()
    assert round_value["ordinal"] == 6 and round_value["next_commitment_id"] is None, report
    assert _count(env, "manager_cases") == 1
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == []
    closed = env["admin"].execute(
        "SELECT status FROM agent_wakeup_commitments WHERE commitment_id=%s",
        (first["commitment_id"],),
    )
    assert closed.fetchone()["status"] == "consumed"
    assert value["gateway"].stages == ["interpret", "plan"]


def _forged_round(env, snapshot_row):
    snapshot = decode_parent_snapshot(snapshot_row["payload"])
    starts = snapshot.reviewed_payload.schedule.starts_at
    forged = ResponsibilityRound(
        tenant_id=snapshot.scope.tenant_id,
        responsibility_id=snapshot.responsibility_id,
        snapshot_id=snapshot.snapshot_id,
        stop_epoch=0,
        ordinal=0,
        slot_at=starts,
        next_due_at=starts + timedelta(days=1),
    )
    now = env["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
    return forged, snapshot, now


def test_raw_app_cannot_open_a_round_child_without_its_recorded_round(recurring_api):
    value = recurring_api
    _, _, _, snapshot_row = accepted_parent(value, "ACTIVE")
    env = value["env"]
    forged, snapshot, now = _forged_round(env, snapshot_row)
    change = open_round_case(forged, snapshot, opened_at=now, actor_ref="forged")
    with pytest.raises(ForeignKeyViolation):
        PostgresManagerCaseRepository(env["app"]).create(
            change, GucTenantScope(snapshot.scope.tenant_id), store_id=snapshot.scope.store_id
        )
    assert _count(env, "manager_cases") == 0


def test_raw_app_cannot_record_a_round_or_register_the_next_parent_wakeup(recurring_api):
    value = recurring_api
    _, parent, first, snapshot_row = accepted_parent(value, "ACTIVE")
    env = value["env"]
    forged, snapshot, now = _forged_round(env, snapshot_row)
    tenant, store = snapshot.scope.tenant_id, snapshot.scope.store_id
    with pytest.raises(InsufficientPrivilege), env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        conn.execute(
            "INSERT INTO agent_responsibility_rounds(tenant_id,round_id,store_id,responsibility_id,"
            "snapshot_id,stop_epoch,ordinal,slot_at,case_id,commitment_id,next_commitment_id,"
            "run_id,recorded_by,recorded_at,expires_at) VALUES "
            "(%s,%s,%s,%s,%s,0,0,%s,gen_random_uuid(),%s,NULL,gen_random_uuid(),%s,%s,%s)",
            (
                tenant,
                forged.round_id,
                store,
                snapshot.responsibility_id,
                snapshot.snapshot_id,
                forged.slot_at,
                first["commitment_id"],
                snapshot.accepted_by,
                now,
                snapshot.expires_at,
            ),
        )
    with pytest.raises(InsufficientPrivilege), env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        conn.execute(
            "UPDATE agent_wakeup_commitments SET status='superseded',version=version+1,"
            "closed_at=clock_timestamp() WHERE commitment_id=%s",
            (first["commitment_id"],),
        )
        conn.execute(
            "INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,"
            "subject_id,store_id,purpose,due_at,recurrence_seconds,status,version,supersedes_id,"
            "source_ref,reason_code,created_by,created_at) VALUES (%s,gen_random_uuid(),"
            "'responsibility',%s,%s,'responsibility_round',%s,86400,'active',1,%s,%s,"
            "'responsibility_round_scheduled',%s,clock_timestamp())",
            (
                tenant,
                parent["responsibility_id"],
                store,
                forged.next_due_at,
                first["commitment_id"],
                forged.next_source_ref,
                snapshot.accepted_by,
            ),
        )
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


def test_the_round_owner_lookup_answers_only_the_tenant_wakeup_worker(recurring_api):
    value = recurring_api
    _, _, first, snapshot_row = accepted_parent(value, "ACTIVE")
    env = value["env"]
    snapshot = decode_parent_snapshot(snapshot_row["payload"])
    access = PostgresManagerRepositoryAccess(env["app"])
    scope = ManagerWorkScope(snapshot.scope.tenant_id, snapshot.scope.store_id)
    owner = value["owner"]
    actor = access.resolve_human(
        ProductIdentity(owner.tenant_id, owner.actor_id, owner.role, scope.store_id), scope=scope
    )
    with pytest.raises(InsufficientPrivilege), access.session(scope, actor) as cur:
        cur.execute(
            "SELECT * FROM app.manager_responsibility_round_owner(%s,%s)",
            (scope.tenant_id, first["commitment_id"]),
        )


def test_the_heartbeat_counts_a_due_parent_round_as_waiting_work(recurring_api):
    value = recurring_api
    accepted_parent(value, "ACTIVE")
    beat = record_manager_worker_heartbeat(value["env"]["maintenance"], success=True)
    assert beat.oldest_due_wait_seconds is not None


@pytest.mark.parametrize(
    "tamper",
    [
        pytest.param(lambda p: {"ordinal": p["ordinal"] + 1}, id="later-slot"),
        pytest.param(lambda p: {"next_commitment_id": None}, id="parent-closed-early"),
        pytest.param(lambda p: {"stop_epoch": 1}, id="other-stop-epoch"),
        pytest.param(lambda p: {"case_id": str(uuid4())}, id="absent-child"),
    ],
)
def test_the_signed_writer_recomputes_the_round_instead_of_trusting_its_body(
    recurring_api, admin_conn_factory, monkeypatch, tamper
):
    """A validly signed body still cannot choose its slot, epoch, successor or child."""
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    raised: list[Exception] = []
    signed = PostgresManagerDecisionRepository.record_responsibility_round_in_transaction

    def tampered(self, cur, body):
        payload = {**body["payload"], **tamper(body["payload"])}
        try:
            return signed(self, cur, {"payload": payload})
        except Exception as exc:
            raised.append(exc)
            raise

    monkeypatch.setattr(
        PostgresManagerDecisionRepository, "record_responsibility_round_in_transaction", tampered
    )
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert [type(exc) for exc in raised] == [InsufficientPrivilege], report
    assert _count(env, "agent_responsibility_rounds") == 0
    assert _count(env, "manager_cases") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


class WorkerDied(BaseException):
    """Stands for a killed process: the tick's `except Exception` guards do not catch it."""


def _die(*_args, **_kwargs):
    raise WorkerDied


def _round_runs(env):
    return (
        env["admin"]
        .execute(
            "SELECT * FROM graph_runs "
            "WHERE runtime_identity->'authority_context'->>'manager_stage'='round'"
        )
        .fetchall()
    )


def test_a_worker_that_died_after_creating_the_round_run_links_that_same_run(
    recurring_api, admin_conn_factory, monkeypatch
):
    value = recurring_api
    monkeypatch.setenv("MANAGER_WAKEUP_LEASE_SECONDS", "2")
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    env = value["env"]
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWakeupClaims, "link", _die)
        with pytest.raises(WorkerDied):
            runner()
    [orphan] = _round_runs(env)
    claim_sql = "SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s"
    [claim] = env["admin"].execute(claim_sql, (first["commitment_id"],)).fetchall()
    assert claim["run_id"] is None
    # The orphan run is due in the queue; driving it before the link must not fail it.
    runner()
    [waiting] = _round_runs(env)
    assert waiting["status"] not in {"failed", "completed"}, waiting["status"]
    assert _count(env, "manager_cases") == 0

    time.sleep(2.5)
    report = runner()

    [run] = _round_runs(env)
    assert run["run_id"] == orphan["run_id"] and run["status"] == "completed", report
    [claim] = env["admin"].execute(claim_sql, (first["commitment_id"],)).fetchall()
    assert (claim["status"], claim["run_id"], claim["claim_generation"]) == (
        "done",
        orphan["run_id"],
        2,
    )
    assert _count(env, "agent_responsibility_rounds") == 1
    assert _count(env, "manager_cases") == 1


def test_an_unlinked_round_run_ends_quietly_after_its_acceptor_lost_access(
    recurring_api, admin_conn_factory, monkeypatch
):
    """The reclaim hands the occurrence to a person; the leftover run then has nothing to do."""
    value = recurring_api
    monkeypatch.setenv("MANAGER_WAKEUP_LEASE_SECONDS", "2")
    _, parent, first, _ = accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    env = value["env"]
    with monkeypatch.context() as patch:
        patch.setattr(PostgresManagerWakeupClaims, "link", _die)
        with pytest.raises(WorkerDied):
            runner()
    [orphan] = _round_runs(env)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    time.sleep(2.5)
    report = runner()

    claim_sql = "SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s"
    [claim] = env["admin"].execute(claim_sql, (first["commitment_id"],)).fetchall()
    assert (claim["status"], claim["error_code"], claim["run_id"]) == (
        "attention",
        "owner_access_lost",
        None,
    ), report
    [run] = _round_runs(env)
    assert run["run_id"] == orphan["run_id"] and run["status"] == "completed", report
    assert _count(env, "manager_cases") == 0
    assert env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall() == [parent]
