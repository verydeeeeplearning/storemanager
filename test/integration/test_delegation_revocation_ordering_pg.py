"""말로 한 철회와 위임 효과의 시작은 한 줄로 서야 한다 (PLAN71 R1, SEC-01 / REV-07).

## 무엇을 확인하나

위임 정책을 읽고 그 근거로 효과를 만드는 경로는 읽은 뒤 쓰기 전에 철회가 끼어들 수 있다. 끼어들면
철회가 확정된 뒤에 효과가 생기고, 점주는 "맡기지 않겠다"고 말했는데 그 뒤에 일이 처리된다.
이 파일은 세 순서를 실제 DB의 두 연결로 확인한다.

- 철회가 먼저 확정되면 효과를 만들지 않는다.
- 효과가 먼저 시작하면 그 효과는 그대로 남고 철회는 그 뒤에 확정된다.
  이미 시작한 효과를 거두지 않는다.
- 철회가 확정되는 중이면 효과 쪽이 기다렸다가 철회된 상태를 읽는다.

## 통제 실험

잠금을 걷은 효과 경로에서는 철회가 효과의 한가운데서 확정된다. 같은 시험이 이 경우를
잡아내지 못하면 순서 시험이 아니라 시간 우연을 재는 것이므로, 통제 실험이 잠금 부재를
실제로 발화시키는지 함께 확인한다.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID
from src.infrastructure.api import operations as operations_module
from src.infrastructure.api.operations import PostgresOperationsService
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

OWNER = "rv-owner-a"
STAFF = "rv-staff-a"
DUE = datetime(2026, 8, 25, 9, 0, tzinfo=UTC)
BUSINESS_DATE = "2026-08-25"
WAIT = 10.0
#: 철회가 끝나지 않고 기다리는지 확인하는 시간이다. 이 안에 끝나면 잠금이 없는 것이다.
BLOCKED_FOR = 1.5


@pytest.fixture
def world(seed_tenants, pg_admin, app_conn_factory):
    for user, role in ((OWNER, "owner"), (STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, user, DB_STORE_A, role),
        )
    pg_admin.execute(
        "INSERT INTO work_sessions(id,tenant_id,store_id,session_id,staff_id,work_date,"
        "planned_start,planned_end,source) VALUES (%s,%s,%s,'session-rv',%s,%s,"
        "'2026-08-25T06:00:00Z','2026-08-25T12:00:00Z','schedule')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, STAFF, BUSINESS_DATE),
    )
    repo = PostgresDelegationPolicyRepository(app_conn_factory)
    write(repo, version=1, allowed=(AUTO_ASSIGN_ACTION,), forbidden=())
    return {
        "admin": pg_admin,
        "factory": app_conn_factory,
        "repo": repo,
        "service": PostgresOperationsService(app_conn_factory),
        "identity": ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
    }


def policy(version, allowed, forbidden):
    return create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            DB_TENANT_A, DelegationScope.STORE_FEATURE, DB_STORE_A, AUTO_ASSIGN_FEATURE_ID
        ),
        tenant_id=DB_TENANT_A,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=DB_STORE_A,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        version=version,
        goal="순서 시험",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=allowed,
        a1_bundle_limits={},
        forbidden_actions=forbidden,
        retention_days=None,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=None,
        created_by=OWNER,
        approved_by=OWNER,
        supersedes_version=version - 1 or None,
    )


def write(repo, *, version, allowed, forbidden):
    return repo.create_version(
        policy(version, allowed, forbidden),
        expected_version=version - 1,
        idempotency_key=f"order-{uuid4()}",
        request_hash="d" * 64,
        scope=GucTenantScope(DB_TENANT_A),
    )


def revoke_in_open_transaction(factory, *, started, release, done, failure):
    """철회 판을 쓰고 확정하기 전에 멈춘다. 확정은 `release`가 풀어 준다."""

    def run():
        try:
            with factory() as conn, conn.transaction():
                GucTenantScope(DB_TENANT_A).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    PostgresDelegationPolicyRepository.create_version_in_cursor(
                        cur,
                        policy(2, (), (AUTO_ASSIGN_ACTION,)),
                        expected_version=1,
                        idempotency_key=f"revoke-{uuid4()}",
                        request_hash="e" * 64,
                    )
                    started.set()
                    release.wait(WAIT)
        except Exception as exc:  # noqa: BLE001 - 시험이 결과를 표로 읽는다
            failure.append(exc)
        finally:
            done.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def run_assign(world, outcome):
    def run():
        try:
            outcome["row"] = world["service"].auto_assign_staff_task(
                world["identity"], store_id=DB_STORE_A, title="마감 점검", due_at=DUE
            )
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def task_count(world):
    return world["admin"].execute("SELECT count(*) n FROM staff_tasks").fetchone()["n"]


def hold_assignment_inside_the_effect(monkeypatch):
    """배정 판단 직후, 일감을 쓰기 전에 멈춘다. 철회가 끼어들 수 있는 가장 불리한 자리다."""
    inside, proceed = threading.Event(), threading.Event()
    original = operations_module.propose_task_assignee

    def paused(**kwargs):
        decision = original(**kwargs)
        inside.set()
        proceed.wait(WAIT)
        return decision

    monkeypatch.setattr(operations_module, "propose_task_assignee", paused)
    return inside, proceed


# ── 철회가 먼저 확정된 경우 ──────────────────────────────────────────────────────────


def test_a_revocation_committed_first_means_no_assignment(world):
    write(world["repo"], version=2, allowed=(), forbidden=(AUTO_ASSIGN_ACTION,))
    result = world["service"].auto_assign_staff_task(
        world["identity"], store_id=DB_STORE_A, title="마감 점검", due_at=DUE
    )
    assert result["status"] == "refused" and result["refusal"] == "policy_forbids"
    assert task_count(world) == 0


# ── 효과가 먼저 시작된 경우 ──────────────────────────────────────────────────────────


def test_an_effect_already_started_stands_and_the_revocation_waits_for_it(world, monkeypatch):
    inside, proceed = hold_assignment_inside_the_effect(monkeypatch)
    outcome: dict[str, Any] = {}
    assigner = run_assign(world, outcome)
    assert inside.wait(WAIT), "배정이 판단에 도달하지 못했다"

    started, release, done, failure = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
        [],
    )
    revoker = revoke_in_open_transaction(
        world["factory"], started=started, release=release, done=done, failure=failure
    )
    # 철회는 효과가 끝날 때까지 정책 판을 쓰지 못한다.
    assert not started.wait(BLOCKED_FOR), "효과가 진행 중인데 철회가 판을 쓰기 시작했다"

    proceed.set()
    assigner.join(WAIT)
    assert outcome.get("error") is None and outcome["row"]["status"] == "assigned"
    assert started.wait(WAIT), "효과가 끝났는데도 철회가 시작하지 못했다"
    release.set()
    revoker.join(WAIT)
    assert failure == []
    assert task_count(world) == 1
    latest = PostgresDelegationPolicyRepository.latest_version_in_cursor
    with world["factory"]() as conn, conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(DB_TENANT_A).apply(conn)
        current = latest(
            cur,
            tenant_id=DB_TENANT_A,
            scope_kind=DelegationScope.STORE_FEATURE,
            store_id=DB_STORE_A,
            feature_id=AUTO_ASSIGN_FEATURE_ID,
        )
    assert current is not None and AUTO_ASSIGN_ACTION in current.forbidden_actions


# ── 철회가 확정되는 중인 경우 ────────────────────────────────────────────────────────


def test_an_effect_that_arrives_during_a_revocation_waits_and_reads_the_revoked_state(world):
    started, release, done, failure = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
        [],
    )
    revoker = revoke_in_open_transaction(
        world["factory"], started=started, release=release, done=done, failure=failure
    )
    assert started.wait(WAIT), "철회가 판을 쓰지 못했다"

    outcome: dict[str, Any] = {}
    assigner = run_assign(world, outcome)
    assigner.join(BLOCKED_FOR)
    assert assigner.is_alive(), "철회가 확정되기 전에 효과가 정책을 읽고 끝났다"

    release.set()
    revoker.join(WAIT)
    assigner.join(WAIT)
    assert failure == [] and outcome.get("error") is None
    assert outcome["row"]["status"] == "refused" and outcome["row"]["refusal"] == "policy_forbids"
    assert task_count(world) == 0


# ── 통제 실험: 잠금이 없으면 이 시험이 발화한다 ────────────────────────────────────


def test_control_without_the_lock_the_revocation_commits_inside_the_effect(world, monkeypatch):
    """효과 경로가 잠금 없는 읽기를 쓰면 철회가 효과 한가운데서 확정된다. 시험이 잡아야 한다."""
    monkeypatch.setattr(
        PostgresDelegationPolicyRepository,
        "compile_for_effect_from_cursor",
        PostgresDelegationPolicyRepository.compile_from_cursor,
    )
    inside, proceed = hold_assignment_inside_the_effect(monkeypatch)
    outcome: dict[str, Any] = {}
    assigner = run_assign(world, outcome)
    assert inside.wait(WAIT)

    started, release, done, failure = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
        [],
    )
    revoker = revoke_in_open_transaction(
        world["factory"], started=started, release=release, done=done, failure=failure
    )
    revoked_inside_the_effect = started.wait(BLOCKED_FOR)
    release.set()
    proceed.set()
    assigner.join(WAIT)
    revoker.join(WAIT)
    assert revoked_inside_the_effect, "잠금이 없는데도 철회가 막혔다. 시험이 순서를 재지 못한다"
