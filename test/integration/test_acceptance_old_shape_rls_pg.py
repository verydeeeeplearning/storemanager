"""접수 표의 옛 모양 행은 `app` 역할의 정상 문맥에서도 RLS와 CHECK가 거부한다.

보안 검토 2026-10-12 결함 2의 시험이다. migration 0290이 접수 트리거 5개를 지웠으므로, 옛 모양
INSERT를 막는 방어선은 RLS 정책과 CHECK뿐이다. 이 시험은 `app` 역할(NOBYPASSRLS)로 접속해 테넌트,
행위자, 매장 멤버십 문맥을 정상으로 설정한 상태에서 옛 모양 행을 넣고, 거부 이유가 그 형태 때문임을
같은 문맥의 native 모양 통제로 보인다.

## 증거의 모양

문맥을 비운 채 거부되는 것만으로는 증거가 되지 않는다. 문맥이 없어서 거부된 것인지 형태 때문에
거부된 것인지 구별되지 않기 때문이다. 그래서 모든 거부 단언 옆에 같은 문맥에서 native 모양이
RLS를 통과하는 통제가 있다. 통제는 RLS 뒤의 다른 제약(외래 키)에서 실패할 수 있으며, 그때는 오류가
RLS 위반이 아님을 확인한다. PostgreSQL은 RLS WITH CHECK를 CHECK 제약과 외래 키보다 먼저 평가하므로
외래 키 위반은 RLS를 통과했다는 증거다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration

_RLS_MESSAGE = "row-level security"
_PRIVILEGE_MESSAGE = "permission denied"


@dataclass(frozen=True)
class Context:
    tenant: str
    store: str
    actor: str
    membership: str
    run: str


@pytest.fixture
def ctx(seed_tenants, pg_admin) -> Context:
    """주인 1명, 활성 멤버십, 그리고 native 모양이 가리킬 실행(graph_runs) 1행을 시드한다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    actor, membership, run = str(uuid4()), str(uuid4()), str(uuid4())
    pg_admin.execute("INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (actor, tenant))
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (membership, tenant, actor),
    )
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) VALUES (%s,%s,0,'created')",
        (run, tenant),
    )
    return Context(tenant, store, actor, membership, run)


def _bind_manager_context(conn: Any, ctx: Context) -> None:
    """운영 경로(`manager_repository_access.bind_in_transaction`)가 쓰는 사람 주체 문맥과 같다."""
    GucTenantScope(ctx.tenant, ctx.actor, "owner").apply(conn)
    for name, value in (
        ("app.manager_principal_kind", "human"),
        ("app.manager_membership_ref", ctx.membership),
    ):
        conn.execute("SELECT set_config(%s,%s,true)", (name, value))


@pytest.fixture
def app_tx(ctx, app_conn_factory: Callable[[], Any]) -> Iterator[Any]:
    """정상 문맥을 건 `app` 연결. 시험이 끝나면 모두 되돌린다."""
    conn = app_conn_factory()
    try:
        _bind_manager_context(conn, ctx)
        yield conn
    finally:
        conn.rollback()
        conn.close()


def test_the_context_is_really_a_working_manager_context(ctx, app_tx) -> None:
    """통제의 전제: 이 문맥은 `app` 역할이 정책 함수를 모두 통과하는 정상 문맥이다."""
    role = app_tx.execute(
        "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
    ).fetchone()
    assert role == ("app", False, False)
    allowed = app_tx.execute(
        "SELECT app.manager_repository_scope_allowed(%s,%s), "
        "app.manager_conversation_member(%s,%s), app.current_tenant_id()::text, "
        "app.current_actor_id()",
        (ctx.tenant, ctx.store, ctx.tenant, ctx.store),
    ).fetchone()
    assert allowed == (True, True, ctx.tenant, ctx.actor)


@contextmanager
def _attempt(conn: Any) -> Iterator[None]:
    """한 번의 INSERT 시도. 실패해도 문맥 GUC가 남도록 savepoint 안에서 실행한다."""
    with conn.transaction():
        yield


def _insert_command(conn: Any, ctx: Context, *, run: str | None) -> None:
    conn.execute(
        "INSERT INTO agent_intent_commands(tenant_id,command_receipt_id,actor_id,signing_store_id,"
        "idempotency_key,request_hash,response,created_at,producer_run_id) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,now(),%s)",
        (
            ctx.tenant,
            str(uuid4()),
            ctx.actor,
            ctx.store,
            f"key-{uuid4()}",
            "a" * 64,
            Jsonb({}),
            run,
        ),
    )


def _snapshot_params(
    ctx: Context, *, kind: str, decision: str | None, receipt: str, snapshot: str, case: str
) -> tuple[Any, ...]:
    """CHECK `agent_accepted_intent_snapshots_check1`을 만족하는 접수 스냅샷 한 행."""
    now = datetime.now(UTC)
    expires = now + timedelta(days=7)
    intent, tombstone = str(uuid4()), str(uuid4())
    payload = {
        "snapshot_id": snapshot,
        "scope": {"tenant_id": ctx.tenant, "store_id": ctx.store},
        "accepted_by": ctx.actor,
        "command_receipt_id": receipt,
        "intent_id": intent,
        "draft_version": 1,
        "item_index": 0,
        "source_message_tombstone_id": tombstone,
        "review_hash": "b" * 64,
        "initial_decision_id": decision,
        "producer_run_id": ctx.run,
        "producer_run_version": 1,
        "case_id": case,
        "accepted_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "retention_policy_ref": "retention:test",
        "reviewed_payload": {"kind": "task"},
    }
    return (
        ctx.tenant,
        snapshot,
        ctx.store,
        ctx.actor,
        receipt,
        intent,
        1,
        0,
        tombstone,
        "b" * 64,
        decision,
        ctx.run,
        1,
        case,
        Jsonb(payload),
        now,
        expires,
        "retention:test",
        kind,
    )


_SNAPSHOT_INSERT = (
    "INSERT INTO agent_accepted_intent_snapshots(tenant_id,snapshot_id,store_id,accepted_by,"
    "command_receipt_id,intent_id,draft_version,item_index,source_message_tombstone_id,"
    "review_hash,initial_decision_id,producer_run_id,producer_run_version,case_id,payload,"
    "accepted_at,expires_at,retention_policy_ref,producer_kind) "
    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
)


def _insert_snapshot(conn: Any, ctx: Context, *, kind: str, decision: str | None) -> None:
    conn.execute(
        _SNAPSHOT_INSERT,
        _snapshot_params(
            ctx,
            kind=kind,
            decision=decision,
            receipt=str(uuid4()),
            snapshot=str(uuid4()),
            case=str(uuid4()),
        ),
    )


def _is_rls_refusal(error: BaseException) -> bool:
    return isinstance(error, InsufficientPrivilege) and _RLS_MESSAGE in str(error)


# --- agent_intent_commands ----------------------------------------------------------------


def test_an_old_shaped_command_without_a_producer_run_is_refused_by_rls(ctx, app_tx) -> None:
    with pytest.raises(InsufficientPrivilege) as refused, _attempt(app_tx):
        _insert_command(app_tx, ctx, run=None)
    assert _is_rls_refusal(refused.value), refused.value
    assert "agent_intent_commands" in str(refused.value)


def test_control_the_same_context_accepts_a_native_command(ctx, app_tx) -> None:
    """통제: 같은 문맥에서 `producer_run_id`만 채운 행은 RLS를 통과해 실제로 들어간다."""
    with _attempt(app_tx):
        _insert_command(app_tx, ctx, run=ctx.run)
    inserted = app_tx.execute(
        "SELECT count(*) FROM agent_intent_commands WHERE tenant_id=%s AND producer_run_id=%s",
        (ctx.tenant, ctx.run),
    ).fetchone()
    assert inserted == (1,)


# --- agent_accepted_intent_snapshots ------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "with_decision"),
    [("legacy", True), ("agent", True)],
    ids=["legacy-shape", "agent-with-initial-decision"],
)
def test_an_old_shaped_snapshot_is_refused_by_rls(ctx, app_tx, kind, with_decision) -> None:
    decision = str(uuid4()) if with_decision else None
    with pytest.raises(InsufficientPrivilege) as refused, _attempt(app_tx):
        _insert_snapshot(app_tx, ctx, kind=kind, decision=decision)
    assert _is_rls_refusal(refused.value), refused.value
    assert "agent_accepted_intent_snapshots" in str(refused.value)


def test_control_the_same_context_gets_a_native_snapshot_past_rls(ctx, app_tx) -> None:
    """통제: `agent` 모양은 RLS를 통과한다. 이 시험에는 사례(case) 행이 없으므로 그 뒤의 외래 키에서
    멈추며, 그 오류는 RLS 위반이 아니다. RLS가 먼저 평가되므로 외래 키 위반은 RLS 통과의 증거다.
    """
    with pytest.raises(ForeignKeyViolation) as passed, _attempt(app_tx):
        _insert_snapshot(app_tx, ctx, kind="agent", decision=None)
    assert not _is_rls_refusal(passed.value)
    assert "agent_accepted_intent_snapshots" in str(passed.value)


# --- agent_accepted_intent_links ----------------------------------------------------------


@pytest.fixture
def visible_snapshot(ctx, admin_conn_factory) -> tuple[str, str]:
    """링크의 WITH CHECK(스냅샷이 보인다)를 통과시키려는 native 스냅샷.

    외래 키와 트리거는 건너뛴다.
    """
    receipt, snapshot, case = str(uuid4()), str(uuid4()), str(uuid4())
    conn = admin_conn_factory()
    try:
        with conn.transaction():
            conn.execute("SET LOCAL session_replication_role = replica")
            conn.execute(
                _SNAPSHOT_INSERT,
                _snapshot_params(
                    ctx, kind="agent", decision=None, receipt=receipt, snapshot=snapshot, case=case
                ),
            )
    finally:
        conn.close()
    return snapshot, case


def _insert_link(
    conn: Any, ctx: Context, snapshot: tuple[str, str], *, decision: str | None, run: str | None
) -> None:
    conn.execute(
        "INSERT INTO agent_accepted_intent_links(tenant_id,command_receipt_id,outcome_index,"
        "snapshot_id,case_id,decision_id,producer_run_id) VALUES (%s,%s,0,%s,%s,%s,%s)",
        (ctx.tenant, str(uuid4()), snapshot[0], snapshot[1], decision, run),
    )


def test_control_the_snapshot_is_visible_to_the_app_role(ctx, app_tx, visible_snapshot) -> None:
    """링크 시험의 전제: RLS가 요구하는 스냅샷이 이 문맥에서 실제로 보인다."""
    seen = app_tx.execute(
        "SELECT count(*) FROM agent_accepted_intent_snapshots WHERE snapshot_id=%s",
        (visible_snapshot[0],),
    ).fetchone()
    assert seen == (1,)


def test_an_old_shaped_link_with_a_decision_reference_is_refused(
    ctx, app_tx, visible_snapshot
) -> None:
    """RLS는 스냅샷이 보이면 통과하므로, 이 표의 옛 모양은 CHECK `native_link_only`가 막는다."""
    with pytest.raises(CheckViolation) as refused, _attempt(app_tx):
        _insert_link(app_tx, ctx, visible_snapshot, decision=str(uuid4()), run=None)
    assert "native_link_only" in str(refused.value)


@pytest.mark.parametrize(
    ("decision", "run", "check"),
    [(None, None, "autonomous_link_provenance"), ("both", "both", "autonomous_link_provenance")],
    ids=["neither", "both"],
)
def test_a_link_with_a_mixed_shape_is_refused(
    ctx, app_tx, visible_snapshot, decision, run, check
) -> None:
    with pytest.raises(CheckViolation) as refused, _attempt(app_tx):
        _insert_link(
            app_tx,
            ctx,
            visible_snapshot,
            decision=str(uuid4()) if decision else None,
            run=ctx.run if run else None,
        )
    assert check in str(refused.value)


def test_control_the_same_context_gets_a_native_link_past_rls_and_check(
    ctx, app_tx, visible_snapshot
) -> None:
    """통제: native 모양(결정 없음, 실행 있음)은 RLS와 두 CHECK를 모두 통과한다.

    사례(case) 행이 없으므로 그 뒤의 외래 키에서 멈추며, 그 오류는 RLS 위반도 CHECK 위반도 아니다.
    """
    with pytest.raises(ForeignKeyViolation) as passed, _attempt(app_tx):
        _insert_link(app_tx, ctx, visible_snapshot, decision=None, run=ctx.run)
    assert not _is_rls_refusal(passed.value)
    assert not isinstance(passed.value, CheckViolation)
    assert "agent_accepted_intent_links" in str(passed.value)


def test_the_app_role_cannot_rewrite_or_delete_an_accepted_row(ctx, app_tx) -> None:
    """접수 표들은 `app`에게 SELECT와 INSERT만 준다. 변경과 삭제는 권한 단계에서 거부된다."""
    for table in (
        "agent_intent_commands",
        "agent_accepted_intent_snapshots",
        "agent_accepted_intent_links",
    ):
        with pytest.raises(InsufficientPrivilege) as update, _attempt(app_tx):
            app_tx.execute(f"UPDATE {table} SET tenant_id=tenant_id")  # noqa: S608
        assert _PRIVILEGE_MESSAGE in str(update.value), table
        with pytest.raises(InsufficientPrivilege) as delete, _attempt(app_tx):
            app_tx.execute(f"DELETE FROM {table}")  # noqa: S608
        assert _PRIVILEGE_MESSAGE in str(delete.value), table


# --- agent_responsibilities (책임 부모 표) ------------------------------------------------
# 0293이 스냅샷 표를 가리키던 외래 키를 끊었으므로, `app` 역할이 스냅샷을 가리키는 부모 행을 새로
# 만들 수 없다는 사실은 RLS INSERT 정책과 CHECK가 맡는다 (보안 검토 2026-10-12 결함 3). 트리거는
# 세 겹 중 마지막 겹이고 `test_manager_writer_cleanup_pg.py`가 따로 확인한다.

_POLICY_ID = str(uuid4())


def _responsibility_payload(
    ctx: Context, responsibility: str, *, state: str, accepted: bool
) -> dict[str, Any]:
    now = datetime.now(UTC) - timedelta(seconds=1)
    base: dict[str, Any] = {
        "responsibility_id": responsibility,
        "scope": {"tenant_id": ctx.tenant, "store_id": ctx.store},
        "state": state,
        "version": 1,
        "stop_epoch": 0,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
        "control_ref": None,
        "completion_ref": None,
    }
    if accepted:
        base["policy"] = {
            "policy_ref": "delegation-policy:server-conservative-default",
            "version": 1,
            "content_hash": "c" * 64,
        }
        base["acceptance_ref"] = f"accepted-responsibility:{uuid4()}"
        base["wakeup_ref"] = f"wakeup:{uuid4()}"
        base["recurring"] = "true"
        base["starts_at"] = (now - timedelta(hours=1)).isoformat()
        base["ends_at"] = (now + timedelta(days=3)).isoformat()
    else:
        base["policy"] = {
            "policy_ref": f"delegation-policy:{_POLICY_ID}",
            "version": 1,
            "content_hash": "c" * 64,
        }
        base["acceptance_ref"] = None
        base["wakeup_ref"] = None
    return base


def _insert_responsibility(
    conn: Any, ctx: Context, *, state: str, acceptance_ref_on_proposed: bool = False
) -> None:
    """`accepted_snapshot_id`는 payload의 `acceptance_ref`에서 생성되는 컬럼이다."""
    responsibility = str(uuid4())
    accepted_shape = state != "PROPOSED"
    payload = _responsibility_payload(ctx, responsibility, state=state, accepted=accepted_shape)
    if acceptance_ref_on_proposed:
        payload["acceptance_ref"] = f"accepted-responsibility:{uuid4()}"
    created = datetime.fromisoformat(payload["created_at"])
    conn.execute(
        "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,version,"
        "stop_epoch,policy_id,policy_version,policy_hash,payload,created_at,updated_at,"
        "retention_policy_ref,expires_at) VALUES (%s,%s,%s,%s,1,0,%s,1,%s,%s,%s,%s,"
        "'retention:test',%s)",
        (
            ctx.tenant,
            ctx.store,
            responsibility,
            state,
            None if accepted_shape else _POLICY_ID,
            "c" * 64,
            Jsonb(payload),
            created,
            created,
            created + timedelta(days=30),
        ),
    )


def test_an_active_responsibility_row_is_refused_by_rls(ctx, app_tx) -> None:
    """ACTIVE 행은 `accepted_snapshot_id`가 필요하다. `app`의 INSERT 정책은 PROPOSED만 허용한다."""
    with pytest.raises(InsufficientPrivilege) as refused, _attempt(app_tx):
        _insert_responsibility(app_tx, ctx, state="ACTIVE")
    assert _is_rls_refusal(refused.value), refused.value
    assert "agent_responsibilities" in str(refused.value)


def test_a_proposed_row_naming_an_acceptance_is_refused_by_check(ctx, app_tx) -> None:
    """PROPOSED 행은 RLS를 통과하지만 `accepted_snapshot_id`가 생기면 CHECK가 거부한다."""
    with pytest.raises(CheckViolation) as refused, _attempt(app_tx):
        _insert_responsibility(app_tx, ctx, state="PROPOSED", acceptance_ref_on_proposed=True)
    message = str(refused.value)
    assert "responsibility_authority_binding" in message or "responsibility_owner_states" in message


def test_control_a_plain_proposed_row_gets_past_rls_and_checks(ctx, app_tx) -> None:
    """통제: 같은 문맥의 평범한 PROPOSED 행은 RLS와 CHECK를 통과한다.

    위임 정책 행이 없으므로 그 뒤의 외래 키에서 멈추며, 그 오류는 RLS 위반도 CHECK 위반도 아니다.
    """
    with pytest.raises(ForeignKeyViolation) as passed, _attempt(app_tx):
        _insert_responsibility(app_tx, ctx, state="PROPOSED")
    assert not _is_rls_refusal(passed.value)
    assert "agent_responsibilities" in str(passed.value)


# 책임 접수 표 2개(스냅샷 표와 링크 표)는 migration 0293이 지웠다. 지우기 전에는 이 파일이 두 표의
# 방어선도 확인했다(2026-10-12 실행 기록: `app`에게 스냅샷 표의 INSERT 권한이 없어 permission
# denied, 링크 표는 RLS 단계에서 거부, 관리자 연결로 RLS를 건너뛰면 CHECK
# `no_new_legacy_responsibility_links`가 거부). 지운 뒤의 단언은 별도 시험
# `test_manager_writer_cleanup_pg.py`가 맡는다.
